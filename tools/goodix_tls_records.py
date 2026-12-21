"""Offline TLS record framing for Goodix transport research.

No I/O, crypto, logging, or key management.
"""

TLS_CONTENT_TYPES = frozenset((20, 21, 22, 23, 24))


def _tls_total_length(header: bytes, max_record_body: int) -> int:
    if len(header) != 5:
        raise ValueError("TLS header must be 5 bytes")

    if header[0] not in TLS_CONTENT_TYPES:
        raise ValueError("Unsupported TLS content type")

    if header[1] != 3 or header[2] > 4:
        raise ValueError("Unexpected TLS record version")

    body_len = int.from_bytes(header[3:5], "big")

    if body_len > max_record_body:
        raise ValueError("TLS record exceeds limit")

    return 5 + body_len


class TLSRecordStream:
    """Reassemble TLS records from arbitrarily chunked byte streams."""

    def __init__(self, max_record_body: int = 32768):
        if not 0 < max_record_body <= 65535:
            raise ValueError("Invalid record limit")

        self._limit = max_record_body
        self._pending = bytearray()

    @property
    def pending_bytes(self) -> int:
        return len(self._pending)

    def feed(self, data: bytes) -> list[bytes]:
        self._pending.extend(data)
        records = []

        while len(self._pending) >= 5:
            try:
                total = _tls_total_length(
                    self._pending[:5],
                    self._limit,
                )
            except ValueError:
                self._pending.clear()
                raise

            if len(self._pending) < total:
                break

            records.append(bytes(self._pending[:total]))
            del self._pending[:total]

        return records


def encode_tls_spi_frame(record: bytes) -> bytes:
    """Build a Goodix 0xB0 SPI envelope from one TLS record."""

    if len(record) < 5:
        raise ValueError("Incomplete TLS record")

    expected = _tls_total_length(record[:5], 65535)

    if len(record) != expected:
        raise ValueError("Record length mismatch")

    if len(record) > 65535:
        raise ValueError("Record too large for Goodix SPI header")

    return _b0(record)


def encode_tls_spi_batch(records: list[bytes]) -> bytes:
    """Offline comparison mode: one B0 containing complete TLS records."""
    # Leave four bytes for the B0 header and allow even SPI alignment.
    if not records or sum(map(len, records)) > 65530:
        raise ValueError("Invalid TLS batch size")
    for record in records:
        if len(record) != _tls_total_length(record[:5], 65535):
            raise ValueError("Record length mismatch")
    return _b0(b"".join(records))


def _b0(record: bytes) -> bytes:
    n = len(record)

    header = bytes((
        0xB0,
        n & 255,
        n >> 8,
        (0xB0 + (n & 255) + (n >> 8)) & 255,
    ))

    return header + record
