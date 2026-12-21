from unittest.mock import Mock, call

import pytest

from tools.goodix_packet import receive_transport_packet


@pytest.mark.parametrize(
    "header_hex, body_hex, address_hex",
    [
        (
            "a0 06 00 a6",
            "b0 03 00 a8 01 4e",
            "f0 3b 04",
        ),
        (
            "b0 05 00 b5",
            "17 03 03 00 00",
            "f0 3b 04",
        ),
        (
            "b2 05 00 b7",
            "17 03 03 00 00",
            "f0 40 62",
        ),
    ],
)
def test_receive_transport_packet(
    header_hex, body_hex, address_hex
):
    header = bytes.fromhex(header_hex)
    body = bytes.fromhex(body_hex)

    padded = body + (b"\x00" if len(body) % 2 else b"")

    spi = Mock()
    spi.xfer.side_effect = [
        [b"", header],
        [b"", padded],
    ]

    packet = receive_transport_packet(spi)

    assert packet == header + body

    assert spi.duplex.call_args_list == [
        call(bytes.fromhex("f0 3b 00")),
        call(bytes.fromhex(address_hex)),
    ]

    assert spi.xfer.call_args_list == [
        call([(b"\xF1", 0, 0, 0), (None, 4, 0, 0)]),
        call([(b"\xF1", 0, 0, 0), (None, len(padded), 0, 0)]),
    ]


@pytest.mark.parametrize(
    "header_hex",
    [
        "b0 05 00 00",  # Invalid header checksum
        "b0 41 00 f1",  # Body exceeds current 64-byte limit
    ],
)
def test_reject_invalid_header(header_hex):
    spi = Mock()
    spi.xfer.return_value = [
        b"",
        bytes.fromhex(header_hex),
    ]

    assert receive_transport_packet(spi) is None
    assert spi.xfer.call_count == 1
