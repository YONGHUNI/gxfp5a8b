import unittest

from tools.goodix_protocol import MilanFrame, decode_frame
from tools.goodix_otp import validate_otp_response


class TestGoodixOTP(unittest.TestCase):

    def test_synthetic_otp_frame(self):
        # Synthetic zero-filled data, not real OTP.
        body = bytes.fromhex("a6 21 00") + bytes(32)
        checksum = (0xAA - sum(body)) & 0xFF
        body += bytes([checksum])

        header = bytes.fromhex("a0 24 00 c4")
        frame = decode_frame(header, body)

        self.assertEqual(validate_otp_response(frame), 32)

    def test_wrong_command(self):
        frame = MilanFrame(0xA8, bytes(32))

        with self.assertRaises(ValueError):
            validate_otp_response(frame)

    def test_wrong_length(self):
        frame = MilanFrame(0xA6, bytes(31))

        with self.assertRaises(ValueError):
            validate_otp_response(frame)


if __name__ == "__main__":
    unittest.main()
