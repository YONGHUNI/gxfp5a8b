import pytest

from tools.goodix_tls_transport import extract_tls_fragment
from tools.goodix_tls_records import TLSRecordStream


def make_packet(packet_type: int, body: bytes) -> bytes:
    header = bytes((packet_type,)) + len(body).to_bytes(2, "little")
    return header + bytes((sum(header) & 255,)) + body


def test_b0_tls_extraction():
    record = bytes.fromhex("17 03 03 00 03 01 02 03")
    packet = make_packet(0xB0, record)

    assert extract_tls_fragment(packet) == record


def test_b0_fragment_reassembly():
    record = bytes.fromhex("17 03 03 00 03 01 02 03")
    stream = TLSRecordStream()

    first = make_packet(0xB0, record[:4])
    second = make_packet(0xB0, record[4:])

    assert stream.feed(extract_tls_fragment(first)) == []
    assert stream.feed(extract_tls_fragment(second)) == [record]


def test_b2_metadata_extraction():
    record = bytes.fromhex("17 03 03 00 00")
    metadata = bytes(9)

    packet = make_packet(0xB2, metadata + record)

    assert extract_tls_fragment(packet) == record


def test_invalid_header_checksum():
    packet = bytes.fromhex("B0 05 00 00 17 03 03 00 00")

    with pytest.raises(ValueError):
        extract_tls_fragment(packet)


def test_truncated_packet():
    packet = make_packet(
        0xB0,
        bytes.fromhex("17 03 03 00 00"),
    )

    with pytest.raises(ValueError):
        extract_tls_fragment(packet[:-1])


def test_incomplete_b2_metadata():
    packet = make_packet(0xB2, bytes(8))

    with pytest.raises(ValueError):
        extract_tls_fragment(packet)


def test_reject_a0_packet():
    packet = make_packet(0xA0, bytes(4))

    with pytest.raises(ValueError):
        extract_tls_fragment(packet)
