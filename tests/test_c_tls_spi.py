"""Offline C TLS engine + C SPI framing against an in-memory Python MCU."""
import ctypes as c
import errno
import ssl

import pytest

from tests.test_c_transport import IO, Xfer
from tests.test_goodix_client_hello import hello, packet, record
from tests.test_goodix_tls_engine import make_client, TEST_PSK
from tools.goodix_spi_write import encode_spi_write
from tools.goodix_tls_records import TLSRecordStream, encode_tls_spi_batch


class Bus:
    def __init__(self):
        self.io = IO()
        self.io.xfer = Xfer(self.transfer)
        self.pending = []
        self.writes = []
        self.calls = 0
        self.fail_at = None
        self.mismatch = False

    def queue(self, frame):
        addr = b"\xf0\x40\x62" if frame[0] == 0xb2 else b"\xf0\x3b\x04"
        body = frame[4:] + b"\xff" * (len(frame) % 2)
        self.pending.extend([(b"\xf0\x3b\x00", b""), (b"\xf1", frame[:4]),
                             (addr, b""), (b"\xf1", body)])

    def transfer(self, _, tx, n, rx, size):
        self.calls += 1
        if self.calls == self.fail_at:
            return -errno.EIO
        data = c.string_at(tx, n)
        if not self.pending and not size:
            self.writes.append(data)
            return 0
        if not self.pending:
            self.mismatch = True
            return -errno.EPROTO
        request, reply = self.pending.pop(0)
        if data != request or size != len(reply):
            self.mismatch = True
            return -errno.EPROTO
        if size:
            c.memmove(rx, reply, size)
        return 0


@pytest.fixture
def session(tls_lib):
    lib = tls_lib
    lib.gx_tls_receive.argtypes = [c.c_void_p, c.POINTER(IO)]
    lib.gx_tls_flush.argtypes = [c.c_void_p, c.POINTER(IO), c.c_bool]
    ptr = lib.gx_tls_new(TEST_PSK, len(TEST_PSK))
    assert ptr
    bus = Bus()
    try:
        yield lib, ptr, bus
    finally:
        lib.gx_tls_free(ptr)
        assert not bus.mismatch


@pytest.mark.parametrize("batch", [True, False])
@pytest.mark.parametrize("split", [True, False])
def test_handshake(session, batch, split):
    lib, ptr, bus = session
    client, incoming, outgoing = make_client()
    done = False
    writes = 0
    for _ in range(12):
        if not done:
            try:
                client.do_handshake()
                done = True
            except ssl.SSLWantReadError:
                pass
        data = outgoing.read()
        if data:
            frames = ([packet(data[:3]), packet(data[3:], 0xb2)]
                      if split else [packet(data)])
            for frame in frames:
                bus.queue(frame)
                assert lib.gx_tls_receive(ptr, bus.io) == 0
                assert not bus.pending
        state = lib.gx_tls_advance(ptr)
        assert state in (0, 1)
        assert lib.gx_tls_flush(ptr, bus.io, batch) == 0
        if bus.writes:
            if batch:
                assert len(bus.writes) == 1
            for tx in bus.writes:
                length = int.from_bytes(tx[6:8], "little")
                data = tx[9:9+length]
                stream = TLSRecordStream()
                records = stream.feed(data)
                assert not stream.pending_bytes
                if not batch:
                    assert len(records) == 1
                assert tx == encode_spi_write(encode_tls_spi_batch(records))
                incoming.write(data)
                writes += 1
            bus.writes.clear()
        if state and done:
            break
    assert done and state == 1
    assert writes == 2 if batch else writes >= 4
    assert client.version() == "TLSv1.2"
    assert lib.gx_tls_cipher(ptr) == b"PSK-AES128-CBC-SHA256"


def check_stopped(lib, ptr, bus):
    calls = bus.calls
    assert lib.gx_tls_advance(ptr) == -errno.ECANCELED
    assert lib.gx_tls_receive(ptr, bus.io) == -errno.ECANCELED
    assert lib.gx_tls_flush(ptr, bus.io, False) == -errno.ECANCELED
    assert bus.calls == calls


@pytest.mark.parametrize("frame,err", [
    (packet(b"x", 0xa0), errno.EPROTO), (packet(b"", 0xb2), errno.EPROTO),
    (packet(b"x")[:3] + b"\x00x", errno.EPROTO),
    (packet(bytes(16385)), errno.EMSGSIZE),
])
def test_bad_header(session, frame, err):
    lib, ptr, bus = session
    bus.queue(frame)
    assert lib.gx_tls_receive(ptr, bus.io) == -err
    assert bus.calls == 2
    check_stopped(lib, ptr, bus)


@pytest.mark.parametrize("step", range(1, 7))
def test_failure_no_retry(session, step):
    lib, ptr, bus = session
    client, _, outgoing = make_client()
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    bus.queue(packet(outgoing.read()))
    bus.fail_at = step
    rc = lib.gx_tls_receive(ptr, bus.io)
    if step > 4:
        assert rc == 0 and lib.gx_tls_advance(ptr) == 0
        rc = lib.gx_tls_flush(ptr, bus.io, False)
    assert rc == -errno.EIO and bus.calls == step
    check_stopped(lib, ptr, bus)


@pytest.mark.parametrize("options", [{"identity": "other"}, {"psk": bytes(32)}])
def test_rejected_client_no_followup_write(session, options):
    lib, ptr, bus = session
    client, incoming, outgoing = make_client(**options)
    for flight in range(2):
        with pytest.raises(ssl.SSLWantReadError):
            client.do_handshake()
        bus.queue(packet(outgoing.read()))
        assert lib.gx_tls_receive(ptr, bus.io) == 0
        if flight == 0:
            assert lib.gx_tls_advance(ptr) == 0
            assert lib.gx_tls_flush(ptr, bus.io, True) == 0
            tx, = bus.writes
            incoming.write(tx[9:9+int.from_bytes(tx[6:8], "little")])
            bus.writes.clear()
        else:
            assert lib.gx_tls_advance(ptr) == -errno.EPROTO
            check_stopped(lib, ptr, bus)
            assert not bus.writes


@pytest.mark.parametrize("batch", [False, True])
def test_gram_shaped_hello_first_flight(session, batch):
    # Match observed length and suites only. Random and record version are
    # synthetic. This is not a replay and cannot establish authentication.
    lib, ptr, bus = session
    wire = record(hello(bytes.fromhex("00 0004 00ae 00ff 01 00")))
    assert len(wire) == 52
    bus.queue(packet(wire))
    assert lib.gx_tls_receive(ptr, bus.io) == 0
    assert not bus.pending
    assert lib.gx_tls_advance(ptr) == 0
    assert lib.gx_tls_cipher(ptr) is None
    assert lib.gx_tls_flush(ptr, bus.io, batch) == 0
    assert len(bus.writes) == (1 if batch else 2)
    stream = TLSRecordStream()
    records = []
    for tx in bus.writes:
        length = int.from_bytes(tx[6:8], "little")
        group = stream.feed(tx[9:9+length])
        assert tx == encode_spi_write(encode_tls_spi_batch(group))
        records.extend(group)
    assert not stream.pending_bytes
    assert [r[0] for r in records] == [22, 22]
    assert [r[5] for r in records] == [2, 14]  # ServerHello, ServerHelloDone
    body = records[0][9:]
    assert body[:2] == b"\x03\x03"
    suite_pos = 35 + body[34]
    assert body[suite_pos:suite_pos+2] == b"\x00\xae"
    assert lib.gx_tls_cipher(ptr) is None
    lib.gx_tls_abort(ptr)
    check_stopped(lib, ptr, bus)
