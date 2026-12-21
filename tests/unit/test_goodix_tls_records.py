import unittest

from tools.goodix_tls_records import (
    TLSRecordStream,
    encode_tls_spi_frame,
)


def record(
    data: bytes = b"\x01\x02\x03",
    content_type: int = 22,
) -> bytes:
    return (
        bytes((content_type, 3, 3))
        + len(data).to_bytes(2, "big")
        + data
    )


class TestTLSRecordStream(unittest.TestCase):

    def test_one_record(self):
        s = TLSRecordStream()
        self.assertEqual(s.feed(record()), [record()])
        self.assertEqual(s.pending_bytes, 0)

    def test_fragmented_record(self):
        s = TLSRecordStream()
        r = record()

        self.assertEqual(s.feed(r[:2]), [])
        self.assertEqual(s.feed(r[2:6]), [])
        self.assertEqual(s.feed(r[6:]), [r])

    def test_combined_records(self):
        s = TLSRecordStream()
        a = record()
        b = record(b"\x00", 23)

        self.assertEqual(s.feed(a + b), [a, b])

    def test_partial_second_record(self):
        s = TLSRecordStream()
        a = record()
        b = record(b"abc", 23)

        self.assertEqual(s.feed(a + b[:6]), [a])
        self.assertEqual(s.pending_bytes, 6)
        self.assertEqual(s.feed(b[6:]), [b])

    def test_reject_invalid_type(self):
        s = TLSRecordStream()

        with self.assertRaises(ValueError):
            s.feed(record(content_type=1))

    def test_reject_oversized_body(self):
        s = TLSRecordStream(max_record_body=4)

        with self.assertRaises(ValueError):
            s.feed(record(b"12345"))

    def test_encode_spi_envelope(self):
        r = record()
        framed = encode_tls_spi_frame(r)

        self.assertEqual(
            framed[:4],
            bytes((0xB0, 8, 0, 0xB8)),
        )
        self.assertEqual(framed[4:], r)

    def test_reject_mismatched_record(self):
        with self.assertRaises(ValueError):
            encode_tls_spi_frame(record()[:-1])


if __name__ == "__main__":
    unittest.main()
