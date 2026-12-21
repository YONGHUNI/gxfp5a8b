import unittest


def verify_frame(header_hex, body_hex):
    header = bytes.fromhex(header_hex)
    body = bytes.fromhex(body_hex)

    # SPI transport header
    assert len(header) == 4
    assert header[0] >> 4 in (0xA, 0xB)
    assert header[3] == sum(header[:3]) & 0xFF

    # Payload length
    assert int.from_bytes(header[1:3], "little") == len(body)
    assert int.from_bytes(body[1:3], "little") == len(body) - 3

    # Inner Milan checksum
    assert sum(body) & 0xFF == 0xAA


class TestWindowsProtocol(unittest.TestCase):

    def test_firmware_request(self):
        verify_frame(
            "A0 06 00 A6",
            "A8 03 00 00 00 FF",
        )

    def test_firmware_ack(self):
        verify_frame(
            "A0 06 00 A6",
            "B0 03 00 A8 03 4C",
        )

    def test_chip_id_request(self):
        verify_frame(
            "A0 09 00 A9",
            "82 06 00 00 00 00 04 00 1E",
        )

    def test_firmware_response(self):
        body = (
            "A8 1B 00 "
            "47 46 33 32 36 38 5F 47 4D 31 36 38 53 "
            "45 43 5F 41 50 50 5F 32 30 30 31 31 00 87"
        )
        verify_frame("A0 1E 00 BE", body)

        firmware = bytes.fromhex(body)[3:-2].decode("ascii")
        self.assertEqual(firmware, "GF3268_GM168SEC_APP_20011")


if __name__ == "__main__":
    unittest.main()
