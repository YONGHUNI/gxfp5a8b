"""Goodix Milan-SPI outer transport header.

Packet types:
  0xA: normal Milan message
  0xB: TLS record

This module performs no hardware I/O or TLS decryption.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TransportHeader:
    packet_type: int
    body_length: int


def decode_transport_header(
    data: bytes,
    *,
    max_body_length: int = 32768,
) -> TransportHeader:
    if len(data) != 4:
        raise ValueError("Transport header must be 4 bytes")

    if not 0 <= max_body_length <= 65535:
        raise ValueError("Invalid maximum body length")

    packet_type = data[0] >> 4

    if packet_type not in (0xA, 0xB):
        raise ValueError("Unknown transport packet type")

    expected_checksum = sum(data[:3]) & 0xFF

    if data[3] != expected_checksum:
        raise ValueError("Invalid transport header checksum")

    body_length = int.from_bytes(data[1:3], "little")

    if body_length > max_body_length:
        raise ValueError("Transport body exceeds size limit")

    return TransportHeader(packet_type, body_length)
