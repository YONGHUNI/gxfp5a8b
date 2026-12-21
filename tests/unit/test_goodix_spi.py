import unittest

from tools.goodix_spi import read_at, receive_frame


class FakeSPI:
    def __init__(self, replies):
        self.replies = list(replies)
        self.operations = []

    def duplex(self, data):
        self.operations.append(("write", bytes(data)))
        return bytes(len(data))

    def xfer(self, segments):
        assert len(segments) == 2
        assert segments[0][0] == b"\xF1"
        assert segments[1][0] is None

        length = segments[1][1]
        self.operations.append(("read", length))

        data = self.replies.pop(0)
        assert len(data) == length

        return [b"", data]


class TestGoodixSPI(unittest.TestCase):

    def test_read_sequence(self):
        spi = FakeSPI([bytes.fromhex("00 a1")])

        result = read_at(spi, 0xA8, 2)

        self.assertEqual(result, bytes.fromhex("00 a1"))
        self.assertEqual(spi.operations, [
            ("write", bytes.fromhex("f0 3b a8")),
            ("read", 2),
        ])

    def test_firmware_ack(self):
        spi = FakeSPI([
            bytes.fromhex("a0 06 00 a6"),
            bytes.fromhex("b0 03 00 a8 01 4e"),
        ])

        frame = receive_frame(spi)

        self.assertIsNotNone(frame)
        self.assertEqual(frame.command, 0xB0)
        self.assertEqual(frame.payload, b"\xA8\x01")
        self.assertEqual(len(spi.replies), 0)

    def test_reset_response_alignment(self):
        spi = FakeSPI([
            bytes.fromhex("a0 07 00 a7"),
            bytes.fromhex("a2 04 00 01 00 04 ff 00"),
        ])

        frame = receive_frame(spi)

        self.assertIsNotNone(frame)
        self.assertEqual(frame.command, 0xA2)
        self.assertEqual(frame.payload, bytes.fromhex("01 00 04"))
        self.assertIn(("read", 8), spi.operations)

    def test_invalid_header(self):
        spi = FakeSPI([
            bytes.fromhex("a0 06 00 00"),
        ])

        self.assertIsNone(receive_frame(spi))
        self.assertEqual(len(spi.operations), 2)

    def test_invalid_body_checksum(self):
        spi = FakeSPI([
            bytes.fromhex("a0 06 00 a6"),
            bytes.fromhex("b0 03 00 a8 01 4f"),
        ])

        self.assertIsNone(receive_frame(spi))

    def test_excessive_body_length(self):
        spi = FakeSPI([
            bytes.fromhex("a0 ff 00 9f"),
        ])

        self.assertIsNone(receive_frame(spi))
        self.assertEqual(len(spi.operations), 2)

    def test_invalid_read_length(self):
        spi = FakeSPI([])

        with self.assertRaises(ValueError):
            read_at(spi, 0, 1000)

        self.assertEqual(spi.operations, [])


if __name__ == "__main__":
    unittest.main()
