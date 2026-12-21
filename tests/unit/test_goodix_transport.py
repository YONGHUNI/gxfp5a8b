import unittest

from tools.goodix_transport import decode_transport_header


class TestGoodixTransport(unittest.TestCase):

    def test_normal_otp_header(self):
        h = decode_transport_header(
            bytes.fromhex("A0 24 00 C4")
        )
        self.assertEqual(h.packet_type, 0xA)
        self.assertEqual(h.body_length, 36)

    def test_tls_header(self):
        h = decode_transport_header(
            bytes.fromhex("B0 1A 00 CA")
        )
        self.assertEqual(h.packet_type, 0xB)
        self.assertEqual(h.body_length, 26)

    def test_large_tls_header(self):
        h = decode_transport_header(
            bytes.fromhex("B0 6A 29 43")
        )
        self.assertEqual(h.packet_type, 0xB)
        self.assertEqual(h.body_length, 10602)

    def test_header_flags(self):
        h = decode_transport_header(
            bytes.fromhex("A1 06 00 A7")
        )
        self.assertEqual(h.packet_type, 0xA)

    def test_invalid_checksum(self):
        with self.assertRaises(ValueError):
            decode_transport_header(
                bytes.fromhex("B0 1A 00 00")
            )

    def test_unknown_type(self):
        with self.assertRaises(ValueError):
            decode_transport_header(
                bytes.fromhex("C0 01 00 C1")
            )

    def test_body_limit(self):
        with self.assertRaises(ValueError):
            decode_transport_header(
                bytes.fromhex("B0 6A 29 43"),
                max_body_length=4096,
            )

    def test_short_header(self):
        with self.assertRaises(ValueError):
            decode_transport_header(
                bytes.fromhex("A0 24 00")
            )


if __name__ == "__main__":
    unittest.main()
