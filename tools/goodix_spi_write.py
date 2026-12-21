"""Offline Geneva SPI write-frame construction.

No hardware access or TLS cryptography.
"""

from .goodix_transport import decode_transport_header


def encode_spi_write(frame: bytes) -> bytes:
    """Wrap an A0/B0 frame for writing to SPI address 0x3D00."""

    if not isinstance(frame, bytes):
        raise TypeError("Frame must be bytes")

    if len(frame) < 4 or frame[0] not in (0xA0, 0xB0):
        raise ValueError("Unsupported transport frame")

    header = decode_transport_header(
        frame[:4], max_body_length=65535
    )

    if len(frame) != 4 + header.body_length:
        raise ValueError("Transport frame length mismatch")

    padded_length = (len(frame) + 1) & ~1

    if padded_length > 65535:
        raise ValueError("SPI write length exceeds 16-bit field")

    padding = b"\x00" if len(frame) % 2 else b""

    return (
        b"\xF0\x3D\x00"
        + padded_length.to_bytes(2, "big")
        + frame
        + padding
    )
