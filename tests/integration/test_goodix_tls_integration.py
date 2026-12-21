"""Offline end-to-end Goodix B0/TLS/SPI integration test."""

import ssl
from unittest.mock import Mock, call

import pytest

from tools.goodix_packet import receive_transport_packet
from tools.goodix_tls_records import (
    TLSRecordStream,
    encode_tls_spi_frame,
    encode_tls_spi_batch,
)
from tools.goodix_tls_transport import extract_tls_fragment
from tools.goodix_spi_write import encode_spi_write


TEST_PSK = bytes(range(32))


def make_client():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("PSK-AES128-CBC-SHA256")

    ctx.set_psk_client_callback(
        lambda hint: ("Client_identity", TEST_PSK)
    )

    incoming = ssl.MemoryBIO()
    outgoing = ssl.MemoryBIO()

    client = ctx.wrap_bio(
        incoming, outgoing, server_side=False
    )

    return client, incoming, outgoing


def read_split_record(record, stream):
    # Split inside the TLS header and use both Geneva storage regions.
    packets = [
        (0xB0, record[:3], b"\xf0\x3b\x04"),
        (0xB2, bytes(range(9)) + record[3:], b"\xf0\x40\x62"),
    ]
    records = []
    for kind, body, address in packets:
        header = bytes([kind]) + len(body).to_bytes(2, "little")
        header += bytes([sum(header) & 0xff])
        padded = body + b"\xff" * (len(body) % 2)
        spi = Mock()
        spi.xfer.side_effect = [[b"", header], [b"", padded]]
        packet = receive_transport_packet(spi, max_body_length=16384)
        assert spi.duplex.call_args_list == [
            call(b"\xf0\x3b\x00"), call(address)
        ]
        assert packet == header + body
        records.extend(stream.feed(extract_tls_fragment(packet)))
    assert records == [record]
    return records[0]


@pytest.mark.parametrize("split_rx", [False, True])
@pytest.mark.parametrize("batch_tx", [False, True])
def test_b0_tls_spi_complete_handshake(split_rx, batch_tx, tls_server):
    server = tls_server(TEST_PSK)
    client, client_in, client_out = make_client()

    client_stream = TLSRecordStream()
    server_stream = TLSRecordStream()
    rx_stream = TLSRecordStream()

    client_done = False
    received_records = 0
    transmitted_records = 0
    padded_writes = 0
    write_count = 0

    for _ in range(32):
        # Mock MCU generates TLS records.
        if not client_done:
            try:
                client.do_handshake()
                client_done = True
            except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
                pass

        # MCU -> B0 -> host TLS engine
        for record in client_stream.feed(client_out.read()):
            frame = encode_tls_spi_frame(record)

            assert frame[0] == 0xB0
            assert extract_tls_fragment(frame) == record

            if split_rx:
                server.feed(read_split_record(record, rx_stream))
            else:
                server.feed(extract_tls_fragment(frame))
            received_records += 1

        server.advance()

        # Host TLS engine -> B0 -> SPI write -> mock MCU
        records = server_stream.feed(server.pull())
        groups = [records] if batch_tx and records else [[r] for r in records]
        for group in groups:
            frame = (encode_tls_spi_batch(group) if batch_tx
                     else encode_tls_spi_frame(group[0]))
            write_count += 1
            spi_packet = encode_spi_write(frame)

            assert spi_packet[:3] == b"\xF0\x3D\x00"

            announced_length = int.from_bytes(
                spi_packet[3:5], "big"
            )

            assert announced_length == len(spi_packet) - 5
            assert announced_length == (len(frame) + 1) & ~1

            # Recover B0 from the simulated SPI write,
            # excluding optional alignment padding.
            recovered = spi_packet[5:5 + len(frame)]

            assert recovered == frame
            assert extract_tls_fragment(recovered) == b"".join(group)

            if len(frame) % 2:
                assert spi_packet[-1] == 0
                padded_writes += 1

            client_in.write(extract_tls_fragment(recovered))
            transmitted_records += len(group)

        if client_done and server.handshake_complete:
            break
    else:
        raise AssertionError("Integrated TLS handshake timed out")

    assert server.handshake_complete
    assert client.version() == "TLSv1.2"
    assert server.cipher() == "PSK-AES128-CBC-SHA256"

    assert received_records >= 2
    assert transmitted_records >= 2
    if batch_tx:
        assert write_count < transmitted_records
    else:
        assert write_count == transmitted_records
        assert padded_writes >= 1

    assert client_stream.pending_bytes == 0
    assert server_stream.pending_bytes == 0
    assert rx_stream.pending_bytes == 0


def test_batch_rejects_partial_and_empty_records():
    record = bytes.fromhex("16 03 03 00 01 01")
    for group in ([], [record, b""], [record, record[:-1]], [record + record]):
        with pytest.raises(ValueError):
            encode_tls_spi_batch(group)


def test_batch_spi_length_boundary():
    record = bytes.fromhex("16 03 03 7f f8") + bytes(32760)
    frame = encode_tls_spi_batch([record, record])
    assert len(frame) == 65534
    assert encode_spi_write(frame)[3:5] == b"\xff\xfe"
    with pytest.raises(ValueError, match="batch size"):
        encode_tls_spi_batch([record, record, record])
