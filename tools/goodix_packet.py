"""Bounded raw packet reception for Goodix Geneva SPI.

Offline-testable. TLS decryption is intentionally excluded.
"""

from .goodix_spi import (
    MAX_BODY_LENGTH,
    MAX_EXTENDED_READ_LENGTH,
    read_address,
)
from .goodix_transport import decode_transport_header


def receive_transport_packet(
    spi, *, max_body_length: int = MAX_BODY_LENGTH
) -> bytes | None:
    """Receive one A0/B0/B2 frame, preserving its raw bytes.

    Defaults to 64 bytes. Larger bodies up to 16 KiB require an
    explicit limit and a backend supporting a single padded read.
    """

    if not 1 <= max_body_length <= MAX_EXTENDED_READ_LENGTH:
        raise ValueError("Invalid maximum transport body length")

    header = read_address(spi, 0x3B00, 4)

    if header[0] not in (0xA0, 0xB0, 0xB2):
        return None

    try:
        parsed = decode_transport_header(
            header,
            max_body_length=max_body_length,
        )
    except ValueError:
        return None

    length = parsed.body_length

    if length == 0:
        return None

    if header[0] == 0xA0 and length < 4:
        return None

    # Geneva InterruptIsr: bit 1 selects alternate storage.
    address = 0x4062 if (header[0] & 0x02) else 0x3B04

    # SPI reads require an even byte count.
    padded_length = (length + 1) & ~1

    body = read_address(
        spi, address, padded_length,
        max_length=MAX_EXTENDED_READ_LENGTH,
    )

    return header + body[:length]
