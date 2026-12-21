from unittest.mock import Mock

import pytest

from tools.goodix_packet import receive_transport_packet


def make_header(packet_type, length):
    header = bytes((packet_type,)) + length.to_bytes(2, "little")
    return header + bytes((sum(header) & 0xFF,))


@pytest.mark.parametrize("packet_type", [0xB0, 0xB2])
def test_odd_length_alignment(packet_type):
    body = bytes(range(256)) * 63 + bytes(range(255))
    assert len(body) == 16383

    header = make_header(packet_type, len(body))

    spi = Mock()
    spi.xfer.side_effect = [
        [b"", header],
        [b"", body + b"\x00"],
    ]

    result = receive_transport_packet(
        spi, max_body_length=16384
    )

    assert result == header + body

    assert spi.xfer.call_args_list[1].args[0] == [
        (b"\xF1", 0, 0, 0),
        (None, 16384, 0, 0),
    ]


@pytest.mark.parametrize("packet_type", [0xB0, 0xB2])
def test_reject_packet_over_limit(packet_type):
    header = make_header(packet_type, 16385)

    spi = Mock()
    spi.xfer.return_value = [b"", header]

    result = receive_transport_packet(
        spi, max_body_length=16384
    )

    assert result is None
    assert spi.xfer.call_count == 1
    assert spi.duplex.call_count == 1
