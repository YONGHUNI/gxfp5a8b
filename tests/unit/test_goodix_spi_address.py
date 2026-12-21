from unittest.mock import Mock

from tools.goodix_spi import read_address


def test_absolute_address_read():
    spi = Mock()
    spi.xfer.return_value = [
        b"",
        bytes.fromhex("11 22 33 44"),
    ]

    result = read_address(spi, 0x4062, 4)

    assert result == bytes.fromhex("11 22 33 44")

    spi.duplex.assert_called_once_with(
        bytes.fromhex("F0 40 62")
    )

    spi.xfer.assert_called_once_with([
        (b"\xF1", 0, 0, 0),
        (None, 4, 0, 0),
    ])
