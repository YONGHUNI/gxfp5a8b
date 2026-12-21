"""SPI transport for Goodix Milan devices."""

from .goodix_protocol import MilanFrame, decode_frame

MAX_BODY_LENGTH = 64
MAX_EXTENDED_READ_LENGTH = 16 * 1024


def read_address(
    spi, address: int, length: int, *,
    max_length: int = MAX_BODY_LENGTH,
) -> bytes:
    """Read from an absolute 16-bit Goodix SPI address."""

    if not 0 <= address <= 0xFFFF:
        raise ValueError("Invalid SPI address")

    if not 1 <= max_length <= MAX_EXTENDED_READ_LENGTH:
        raise ValueError("Invalid maximum SPI read length")

    if not 1 <= length <= max_length:
        raise ValueError("Invalid SPI read length")

    # Address phase: separate SPI transaction.
    spi.duplex(bytes((
        0xF0,
        (address >> 8) & 0xFF,
        address & 0xFF,
    )))

    # F1 and read phase under one CS assertion.
    segments = [
        (b"\xF1", 0, 0, 0),
        (None, length, 0, 0),
    ]

    result = spi.xfer(segments)
    data = result[1]

    if len(data) != length:
        raise IOError("Incomplete SPI read")

    return data


def read_at(spi, offset: int, length: int) -> bytes:
    """Compatibility wrapper for the 0x3B00 register region."""

    if not 0 <= offset <= 255:
        raise ValueError("Invalid SPI register offset")

    return read_address(spi, 0x3B00 + offset, length)


def receive_frame(spi) -> MilanFrame | None:
    """Read and validate one Milan application frame.

    Returns None for malformed frames. Does not retry.
    """

    header = read_at(spi, 0, 4)

    if len(header) != 4 or header[0] != 0xA0:
        return None

    if header[3] != (sum(header[:3]) & 0xFF):
        return None

    length = int.from_bytes(header[1:3], "little")

    if not 4 <= length <= MAX_BODY_LENGTH:
        return None

    # Goodix SPI reads are aligned to even byte counts.
    padded_length = (length + 1) & ~1
    body = read_at(spi, 4, padded_length)[:length]

    try:
        return decode_frame(header, body)
    except ValueError:
        return None
