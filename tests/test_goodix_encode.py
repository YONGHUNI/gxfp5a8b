import pytest

from tools.goodix_protocol import encode_frame, decode_frame


def test_tls_connection_request():
    """Verify the A0 D0 request against the Windows Geneva implementation."""
    packet = encode_frame(0xD0, b"\x00\x00")

    assert packet == bytes.fromhex(
        "A0 06 00 A6 D0 03 00 00 00 D7"
    )


def test_encode_decode_roundtrip():
    payload = bytes(range(32))
    packet = encode_frame(0x90, payload)

    decoded = decode_frame(packet[:4], packet[4:])

    assert decoded.command == 0x90
    assert decoded.payload == payload


def test_invalid_command():
    with pytest.raises(ValueError):
        encode_frame(0x100)
