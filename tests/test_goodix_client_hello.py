import ssl

import pytest

from tools.goodix_client_hello import inspect_client_hello
from tools.goodix_tls_records import encode_tls_spi_frame


def packet(data, kind=0xB0):
    body = bytes(9) + data if kind == 0xB2 else data
    header = bytes([kind]) + len(body).to_bytes(2, "little")
    return header + bytes([sum(header) & 255]) + body


def record(data):
    return b"\x16\x03\x01" + len(data).to_bytes(2, "big") + data


def hello(fields):
    body = b"\x03\x03" + b"Z" * 32 + fields
    return b"\x01" + len(body).to_bytes(3, "big") + body


def test_no_extensions_split_across_records_and_packets():
    msg = hello(bytes.fromhex("00 0002 002f 01 00"))
    wire = record(msg[:2]) + record(msg[2:])
    result = inspect_client_hello([packet(wire[:3]), packet(wire[3:], 0xB2)])
    assert result.legacy_version == 0x0303
    assert result.cipher_suites == (0x2F,)
    assert not result.offers_tested_cipher
    assert "ZZZZ" not in repr(result)


@pytest.mark.parametrize("fields", [
    "21", "00 0000 01 00", "00 0001 ae 01 00", "00 0002 00ae 00",
    "00 0002 00ae 01 00 0002 ff", "00 0002 00ae 01 00 0000 ff",
])
def test_bad_lengths(fields):
    with pytest.raises(ValueError):
        inspect_client_hello([packet(record(hello(bytes.fromhex(fields))))])


@pytest.mark.parametrize("wire", [
    b"", b"\x16\x03", record(b"\x02"), record(b"\x01\x00\x40\x01"),
    b"\x15\x03\x03\x00\x02\x02\x28", record(b"\x01\x00\x00\x40"),
])
def test_invalid_or_partial_handshake(wire):
    with pytest.raises(ValueError):
        inspect_client_hello([packet(wire)])


def test_transport_budget():
    with pytest.raises(ValueError, match="budget"):
        inspect_client_hello([packet(bytes(32768))])


def test_openssl_client_hello():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("PSK-AES128-CBC-SHA256")
    ctx.set_psk_client_callback(lambda hint: ("synthetic", bytes(32)))
    outgoing = ssl.MemoryBIO()
    client = ctx.wrap_bio(ssl.MemoryBIO(), outgoing, server_hostname="example.test")
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    result = inspect_client_hello([encode_tls_spi_frame(outgoing.read())])
    assert result.legacy_version == 0x0303
    assert result.offers_tested_cipher
