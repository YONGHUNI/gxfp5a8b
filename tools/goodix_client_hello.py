"""Inspect the first ClientHello from B0/B2 packets without sending a reply."""

from dataclasses import dataclass

from .goodix_tls_records import TLSRecordStream
from .goodix_tls_transport import extract_tls_fragment

MAX_HELLO = 16384
PSK_AES128_CBC_SHA256 = 0x00AE


@dataclass(frozen=True)
class HelloSummary:
    legacy_version: int
    cipher_suites: tuple[int, ...]

    @property
    def offers_tested_cipher(self):
        return PSK_AES128_CBC_SHA256 in self.cipher_suites


def _summarize(body):
    # Only retain version and suite IDs. Skip random, session ID and extensions.
    pos = 0

    def take(size):
        nonlocal pos
        if pos + size > len(body):
            raise ValueError("Truncated ClientHello field")
        pos += size
        return body[pos - size:pos]

    def vector(width):
        return take(int.from_bytes(take(width), "big"))

    version = int.from_bytes(take(2), "big")
    take(32)
    if len(vector(1)) > 32:
        raise ValueError("Invalid session ID length")
    suites = vector(2)
    if not suites or len(suites) % 2:
        raise ValueError("Invalid cipher suite list")
    if not vector(1):
        raise ValueError("Missing compression methods")
    if pos < len(body):
        vector(2)
    if pos != len(body):
        raise ValueError("Trailing ClientHello bytes")
    return HelloSummary(version, tuple(
        int.from_bytes(suites[i:i + 2], "big") for i in range(0, len(suites), 2)
    ))


def inspect_client_hello(packets):
    """Consume a bounded iterable of TLS transport packets, excluding any ACK.

    This offline diagnostic checks outer lengths only. It does not negotiate
    TLS, interpret extensions, verify identity or authenticate the sender.
    """
    stream = TLSRecordStream(max_record_body=MAX_HELLO)
    message = bytearray()
    remaining = 2 * MAX_HELLO
    for packet in packets:
        remaining -= len(packet)
        if remaining < 0:
            raise ValueError("ClientHello transport budget exceeded")
        fragment = extract_tls_fragment(packet)
        if not fragment:
            raise ValueError("Empty TLS fragment")
        for record in stream.feed(fragment):
            if record[0] != 22 or len(record) == 5:
                raise ValueError("Expected a nonempty TLS handshake record")
            message.extend(record[5:])
            if message[0] != 1:
                raise ValueError("Expected ClientHello")
            if len(message) < 4:
                continue
            size = int.from_bytes(message[1:4], "big")
            if size > MAX_HELLO:
                raise ValueError("ClientHello exceeds limit")
            if len(message) >= 4 + size:
                return _summarize(message[4:4 + size])
    raise ValueError("Incomplete ClientHello")
