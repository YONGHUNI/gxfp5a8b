"""Run the C identification path against Python-generated SPI transcripts."""

import ctypes as c
import errno
from pathlib import Path
import subprocess

import pytest

from tools import initialize_sensor as sensor
from tools.goodix_protocol import encode_frame
from tools.goodix_spi import read_address, receive_frame

Xfer = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p, c.c_size_t, c.c_void_p, c.c_size_t)
Clock = c.CFUNCTYPE(c.c_uint64, c.c_void_p)
Edge = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_uint64, c.POINTER(c.c_uint64))
Delay = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_uint)


class IO(c.Structure):
    _fields_ = [("ctx", c.c_void_p), ("xfer", Xfer), ("now_ns", Clock),
                ("edge", Edge), ("delay_ms", Delay)]


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    so = tmp_path_factory.mktemp("c-transport") / "gx.so"
    source = Path(__file__).resolve().parents[1] / "driver/gx-transport.c"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-shared", "-fPIC", str(source), "-o", str(so)], check=True)
    dll = c.CDLL(str(so))
    for fn in (dll.gx_check_firmware, dll.gx_check_chip, dll.gx_check_otp_metadata):
        fn.argtypes = [c.POINTER(IO)]
        fn.restype = c.c_int
    return dll


class Transcript:
    def __init__(self, status=3):
        self.status = status
        self.steps = [(b"\xe5", b"")]
        self.events = []
        self.deadlines = []
        self.delays = []
        self.now = 100
        self.pos = 0
        self.io = IO(None, Xfer(self.transfer), Clock(lambda _: self.now),
                     Edge(self.edge), Delay(self.delay))

    # Record the Python transport's address selection and F1 read grouping.
    def duplex(self, data):
        self.steps.append((data, b""))

    def xfer(self, segments):
        data = next(self.responses)
        assert segments == [(b"\xf1", 0, 0, 0), (None, len(data), 0, 0)]
        self.steps.append((b"\xf1", data))
        return [b"", data]

    def frame(self, command, payload):
        frame = encode_frame(command, payload)
        self.responses = iter([frame[:4], frame[4:] + b"\xff" * (len(frame) % 2)])
        assert receive_frame(self).payload == payload

    def exchange(self, request, cmd, response):
        self.duplex(request)
        self.frame(0xB0, bytes([cmd, self.status]))
        self.frame(cmd, response)

    # Replay the same transcript through the C ABI. Report mismatches via
    # errno because ctypes callbacks cannot propagate Python exceptions.
    def transfer(self, _, tx, n, rx, size):
        if self.pos >= len(self.steps):
            return -errno.EIO
        expected, data = self.steps[self.pos]
        if c.string_at(tx, n) != expected or len(data) != size:
            return -errno.EIO
        self.pos += 1
        if size:
            c.memmove(rx, data, size)
        return 0

    def edge(self, _, deadline, stamp):
        self.deadlines.append(deadline)
        if not self.events:
            return -errno.ETIMEDOUT
        stamp[0] = self.events.pop(0)
        self.now = max(self.now + 1, stamp[0])
        return 0

    def delay(self, _, ms):
        self.delays.append(ms)
        return 0


@pytest.fixture
def bus(request):
    t = Transcript(getattr(request, "param", 3))
    t.exchange(sensor.FIRMWARE_REQUEST, 0xA8, sensor.EXPECTED_FIRMWARE.encode() + b"\0")
    t.events = [101, 102]
    return t


def queue_chip(bus):
    bus.responses = iter([b"\x00\xa1"])
    read_address(bus, 0x00A8, 2)
    bus.exchange(sensor.RESET_REQUEST, 0xA2, bytes.fromhex("01 00 04"))
    bus.exchange(sensor.CHIP_ID_REQUEST, 0x82, bytes.fromhex("0c a1 00 22"))
    bus.events.extend([103, 104, 105, 106])


def test_chip_matches_python(lib, bus):
    queue_chip(bus)
    assert lib.gx_check_chip(bus.io) == 0
    assert bus.pos == len(bus.steps) == 30
    assert sum(len(a) + len(b) for a, b in bus.steps) == 192
    assert sum(1 + bool(b) for _, b in bus.steps) == 43
    assert not bus.events and bus.delays == [75]


def test_firmware_skips_old_and_duplicate_edges(lib, bus):
    bus.events = [99, 101, 101, 105]
    assert lib.gx_check_firmware(bus.io) == 0
    assert bus.deadlines == [1000000100] * 2 + [2000000102] * 2
    assert bus.pos == len(bus.steps) == 10
    assert sum(len(a) + len(b) for a, b in bus.steps) == 76


@pytest.mark.parametrize("events,pos", [([], 2), ([101], 6), ([1000000100], 2)])
def test_irq_timeout_stops_spi(lib, bus, events, pos):
    bus.events = events
    assert lib.gx_check_chip(bus.io) == -errno.ETIMEDOUT
    assert bus.pos == pos


@pytest.mark.parametrize("index", [3, 5, 7, 9])
def test_corrupt_header_or_body_stops_spi(lib, bus, index):
    tx, data = bus.steps[index]
    bus.steps[index] = tx, data[:-1] + bytes([data[-1] ^ 1])
    assert lib.gx_check_chip(bus.io) == -errno.EPROTO
    assert bus.pos == index + 1


@pytest.mark.parametrize("status", [0, 2])
def test_rejected_ack(lib, bus, status):
    bus.steps[5] = b"\xf1", encode_frame(0xB0, bytes([0xa8, status]))[4:]
    assert lib.gx_check_chip(bus.io) == -errno.EPROTO
    assert bus.pos == 6


def test_wrong_cpu_prevents_reset(lib, bus):
    bus.responses = iter([bytes(2)])
    read_address(bus, 0x00A8, 2)
    assert lib.gx_check_chip(bus.io) == -errno.ENODEV
    assert bus.pos == 12


@pytest.mark.parametrize("failure,expected,pos", [
    ("reset-irq", errno.ETIMEDOUT, 13),
    ("reset-ack", errno.EPROTO, 17),
    ("reset-reply", errno.EPROTO, 21),
    ("reset-checksum", errno.EPROTO, 21),
    ("chip-id", errno.ENODEV, 30),
])
def test_reset_sequence_stops_once(lib, bus, failure, expected, pos):
    bus.responses = iter([b"\x00\xa1"])
    read_address(bus, 0x00A8, 2)
    reset = bytes(3) if failure == "reset-reply" else bytes.fromhex("01 00 04")
    bus.exchange(sensor.RESET_REQUEST, 0xA2, reset)
    if failure == "reset-ack":
        bus.steps[16] = b"\xf1", encode_frame(0xB0, b"\xa2\x00")[4:]
    if failure == "reset-checksum":
        tx, data = bus.steps[20]
        bus.steps[20] = tx, data[:-2] + bytes([data[-2] ^ 1, data[-1]])
    bus.exchange(sensor.CHIP_ID_REQUEST, 0x82, bytes(4))
    if failure != "reset-irq":
        bus.events.extend([103, 104, 105, 106])
    assert lib.gx_check_chip(bus.io) == -expected
    assert bus.pos == pos
    issued = [tx for tx, _ in bus.steps[:bus.pos]]
    assert issued.count(sensor.RESET_REQUEST) == 1
    assert (sensor.CHIP_ID_REQUEST in issued) == (failure == "chip-id")


def queue_otp(bus):
    queue_chip(bus)
    bus.duplex(b"\xe5")
    bus.exchange(sensor.OTP_REQUEST, 0xA6, bytes(range(32)))
    bus.events.extend([107, 108])


@pytest.mark.parametrize("bus", [1, 3], indirect=True)
def test_otp_metadata_only(lib, bus, capfd):
    queue_otp(bus)
    assert lib.gx_check_otp_metadata(bus.io) == 0
    assert bus.pos == len(bus.steps) == 40
    assert bus.delays == [75, 75] and not bus.events
    assert sum(len(a) + len(b) for a, b in bus.steps) == 274
    assert sum(1 + bool(b) for _, b in bus.steps) == 57
    assert capfd.readouterr() == ("", "")


@pytest.mark.parametrize("size", [31, 33, 64])
def test_otp_wrong_size_stops_before_body(lib, bus, size):
    queue_otp(bus)
    bus.steps[37] = b"\xf1", encode_frame(0xA6, bytes(size))[:4]
    assert lib.gx_check_otp_metadata(bus.io) == -errno.EPROTO
    assert bus.pos == 38


@pytest.mark.parametrize("failure,err,pos", [
    ("ack-timeout", errno.ETIMEDOUT, 32),
    ("rejected", errno.EPROTO, 36),
    ("reply-timeout", errno.ETIMEDOUT, 36),
    ("wrong-command", errno.EPROTO, 40),
    ("checksum", errno.EPROTO, 40),
])
def test_otp_stops_without_retry(lib, bus, failure, err, pos, capfd):
    queue_otp(bus)
    if failure == "ack-timeout":
        bus.events = bus.events[:-2]
    elif failure == "reply-timeout":
        bus.events.pop()
    elif failure == "rejected":
        bus.steps[35] = b"\xf1", encode_frame(0xB0, b"\xa6\x00")[4:]
    elif failure == "wrong-command":
        bus.steps[39] = b"\xf1", encode_frame(0xA8, bytes(32))[4:]
    else:
        tx, data = bus.steps[39]
        bus.steps[39] = tx, data[:-1] + bytes([data[-1] ^ 1])
    assert lib.gx_check_otp_metadata(bus.io) == -err
    assert bus.pos == pos
    assert capfd.readouterr() == ("", "")
