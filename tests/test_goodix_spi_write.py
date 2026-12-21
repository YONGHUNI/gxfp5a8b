import pytest

from tools.goodix_protocol import encode_frame
from tools.goodix_spi_write import encode_spi_write


def test_tls_start_spi_request():
    frame = encode_frame(0xD0, b"\x00\x00")

    result = encode_spi_write(frame)

    assert result == bytes.fromhex(
        "F0 3D 00 00 0A "
        "A0 06 00 A6 D0 03 00 00 00 D7"
    )


def test_odd_length_frame_padding():
    frame = bytes.fromhex(
        "B0 05 00 B5 17 03 03 00 00"
    )

    result = encode_spi_write(frame)

    assert result == (
        bytes.fromhex("F0 3D 00 00 0A")
        + frame
        + b"\x00"
    )


def test_invalid_frame_length():
    frame = encode_frame(0xD0, b"\x00\x00")

    with pytest.raises(ValueError):
        encode_spi_write(frame[:-1])


def test_invalid_header_checksum():
    frame = bytearray(encode_frame(0xD0, b"\x00\x00"))
    frame[3] = 0

    with pytest.raises(ValueError):
        encode_spi_write(bytes(frame))
