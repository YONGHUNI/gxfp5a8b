import unittest

import pytest

from tools.goodix_protocol import (
    decode_frame,
    encode_frame,
    ack_status,
    ack_accepted,
)


def frame(header, body):
    return decode_frame(
        bytes.fromhex(header),
        bytes.fromhex(body),
    )


class TestGoodixProtocol(unittest.TestCase):

    def test_ack_01(self):
        result = frame(
            "a0 06 00 a6",
            "b0 03 00 a8 01 4e",
        )
        status = ack_status(result, 0xA8)
        self.assertEqual(status, 0x01)
        self.assertTrue(ack_accepted(status))

    def test_ack_03(self):
        result = frame(
            "a0 06 00 a6",
            "b0 03 00 a8 03 4c",
        )
        self.assertTrue(ack_accepted(ack_status(result, 0xA8)))

    def test_firmware_response(self):
        result = frame(
            "a0 1e 00 be",
            "a8 1b 00 "
            "47 46 33 32 36 38 5f 47 4d 31 36 38 "
            "53 45 43 5f 41 50 50 5f 32 30 30 31 31 00 87",
        )
        self.assertEqual(result.command, 0xA8)
        self.assertEqual(
            result.payload.rstrip(b"\x00").decode("ascii"),
            "GF3268_GM168SEC_APP_20011",
        )

    def test_reset_response(self):
        result = frame(
            "a0 07 00 a7",
            "a2 04 00 01 00 04 ff",
        )
        self.assertEqual(result.command, 0xA2)
        self.assertEqual(
            result.payload,
            bytes.fromhex("01 00 04"),
        )

    def test_chip_id_response(self):
        result = frame(
            "a0 08 00 a8",
            "82 05 00 0c a1 00 22 54",
        )
        self.assertEqual(result.command, 0x82)
        self.assertEqual(
            result.payload,
            bytes.fromhex("0c a1 00 22"),
        )

    def test_invalid_checksum(self):
        with self.assertRaises(ValueError):
            frame(
                "a0 06 00 a6",
                "b0 03 00 a8 01 4f",
            )

    def test_invalid_length(self):
        with self.assertRaises(ValueError):
            frame(
                "a0 05 00 a5",
                "b0 03 00 a8 01 4e",
            )


@pytest.mark.parametrize("command,payload,expected", [
    (0xA8, bytes(2), "A0 06 00 A6 A8 03 00 00 00 FF"),
    (0x82, bytes.fromhex("00 00 00 04 00"), "A0 09 00 A9 82 06 00 00 00 00 04 00 1E"),
    (0xD0, bytes(2), "A0 06 00 A6 D0 03 00 00 00 D7"),
])
def test_request_vectors(command, payload, expected):
    packet = encode_frame(command, payload)
    assert packet == bytes.fromhex(expected)
    assert decode_frame(packet[:4], packet[4:]).payload == payload


def test_encode_decode_roundtrip():
    payload = bytes(range(32))
    packet = encode_frame(0x90, payload)

    decoded = decode_frame(packet[:4], packet[4:])

    assert decoded.command == 0x90
    assert decoded.payload == payload


def test_invalid_command():
    with pytest.raises(ValueError):
        encode_frame(0x100)
