"""Compare the offline C inspector with the Python ClientHello decoder."""

import ctypes as c
import errno
from pathlib import Path
import ssl
import subprocess

import pytest

from tools.goodix_client_hello import inspect_client_hello
from tests.unit.test_goodix_client_hello import hello, packet, record


class Packet(c.Structure):
    _fields_ = [("data", c.c_char_p), ("length", c.c_size_t)]


class Summary(c.Structure):
    _fields_ = [("version", c.c_uint16), ("count", c.c_uint16), ("psk", c.c_uint8)]


@pytest.fixture(scope="module")
def inspect_c(tmp_path_factory):
    so = tmp_path_factory.mktemp("hello") / "hello.so"
    src = Path(__file__).resolve().parents[2] / "driver/gx-hello.c"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-shared", "-fPIC", str(src), "-o", str(so)], check=True)
    fn = c.CDLL(str(so)).gx_inspect_hello
    fn.argtypes = [c.POINTER(Packet), c.c_size_t, c.POINTER(Summary)]
    fn.restype = c.c_int

    def check(packets):
        data = (Packet * len(packets))(*(Packet(p, len(p)) for p in packets))
        out = Summary(1, 1, 1)
        rc = fn(data, len(data), c.byref(out))
        values = out.version, out.count, out.psk
        if rc:
            assert values == (0, 0, 0)
            with pytest.raises(ValueError):
                inspect_client_hello(packets)
        else:
            ref = inspect_client_hello(packets)
            assert values == (ref.legacy_version, len(ref.cipher_suites),
                              ref.offers_tested_cipher)
        return rc

    return check


MSG = hello(bytes.fromhex("00 0004 00ae 00ff 01 00"))
WIRE = record(MSG)


def test_all_splits(inspect_c):
    assert len(WIRE) == 52
    assert inspect_c([packet(WIRE)]) == 0
    for i in range(1, len(MSG)):
        wire = record(MSG[:i]) + record(MSG[i:])
        for j in range(1, len(wire)):
            assert inspect_c([packet(wire[:j]), packet(wire[j:], 0xB2)]) == 0
    assert inspect_c([packet(bytes([v])) for v in WIRE]) == 0
    assert inspect_c([packet(record(hello(bytes.fromhex("00 0002 002f 01 00"))))]) == 0


def test_incomplete_and_limits(inspect_c):
    assert inspect_c([]) == -errno.EAGAIN
    for i in range(1, len(WIRE)):
        assert inspect_c([packet(WIRE[:i])]) == -errno.EAGAIN
    for wire in (bytes(32768), b'\x16\x03\x03\x40\x01', record(b'\x01\x00\x40\x01')):
        assert inspect_c([packet(wire)]) == -errno.EMSGSIZE


@pytest.mark.parametrize("bad", [
    b"", packet(WIRE)[:-1], packet(WIRE, 0xA0), packet(b"", 0xB2),
    packet(WIRE)[:3] + b"\x00" + WIRE, packet(record(b"")),
    packet(record(b"\x02")), packet(b"\x15" + WIRE[1:]),
    packet(b"\x16\x02" + WIRE[2:]),
    *(packet(record(hello(bytes.fromhex(fields)))) for fields in (
        "21", "00 0000 01 00", "00 0001 ae 01 00", "00 0002 00ae 00",
        "00 0002 00ae 01 00 0002 ff", "00 0002 00ae 01 00 0000 ff")),
])
def test_rejected(inspect_c, bad):
    assert inspect_c([bad]) == -errno.EPROTO


def test_openssl_memory_bio(inspect_c):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("PSK-AES128-CBC-SHA256")
    ctx.set_psk_client_callback(lambda hint: ("synthetic", bytes(32)))
    outgoing = ssl.MemoryBIO()
    client = ctx.wrap_bio(ssl.MemoryBIO(), outgoing, server_hostname="example.test")
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    assert inspect_c([packet(outgoing.read())]) == 0


def test_exact_limits(inspect_c):
    # The diagnostic treats extension contents as opaque.
    extra = 16384 - (len(MSG) - 4) - 2
    body = MSG[4:] + extra.to_bytes(2, "big") + bytes(extra)
    msg = b"\x01\x00\x40\x00" + body
    wire = record(msg[:16384]) + record(msg[16384:])
    assert inspect_c([packet(wire)]) == 0
    # Incomplete record at exactly the wire budget, then one packet over.
    first = record(msg[:16384])
    chunks = [packet(first[i:i+1]) for i in range(4094)]
    chunks.append(packet(first[4094:-1]))
    assert sum(map(len, chunks)) == 32768
    assert inspect_c(chunks) == -errno.EAGAIN
    assert inspect_c(chunks + [packet(first[-1:])]) == -errno.EMSGSIZE
