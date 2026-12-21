import unittest

from tools.goodix_protocol import decode_gxfp5a8b_chip_id


class TestChipIdDecode(unittest.TestCase):

    def test_windows_reference(self):
        raw = bytes.fromhex("0c a1 00 22")
        self.assertEqual(
            decode_gxfp5a8b_chip_id(raw),
            0x220C,
        )

    def test_invalid_length(self):
        with self.assertRaises(ValueError):
            decode_gxfp5a8b_chip_id(b"\x00\x22")


if __name__ == "__main__":
    unittest.main()
