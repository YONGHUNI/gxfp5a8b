from unittest.mock import Mock

import pytest

from tools.goodix_packet import receive_transport_packet
from tools.goodix_spi import read_address


@pytest.mark.parametrize("length", [8192, 16384])
@pytest.mark.parametrize("packet_type", [0xB0, 0xB2])
def test_large_packet(length, packet_type):
    body = bytes(i % 256 for i in range(length))

    header = bytes((packet_type,)) + length.to_bytes(2, "little")
    header += bytes((sum(header) & 0xFF,))

    spi = Mock()
    spi.xfer.side_effect = [
        [b"", header],
        [b"", body],
    ]

    result = receive_transport_packet(
        spi, max_body_length=16384
    )

    assert result == header + body
    assert spi.xfer.call_count == 2

    expected_address = (
        bytes.fromhex("F0 40 62")
        if packet_type == 0xB2
        else bytes.fromhex("F0 3B 04")
    )

    assert spi.duplex.call_args_list[1].args[0] == expected_address


def test_default_limit_is_preserved():
    length = 8192
    header = bytes((0xB0,)) + length.to_bytes(2, "little")
    header += bytes((sum(header) & 0xFF,))

    spi = Mock()
    spi.xfer.return_value = [b"", header]

    assert receive_transport_packet(spi) is None
    assert spi.xfer.call_count == 1


def test_excessive_limit_rejected_before_io():
    spi = Mock()

    with pytest.raises(ValueError):
        receive_transport_packet(spi, max_body_length=32768)

    with pytest.raises(ValueError):
        read_address(spi, 0x4062, 32768, max_length=32768)

    spi.assert_not_called()
