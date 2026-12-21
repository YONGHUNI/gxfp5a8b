"""Offline TLS-PSK engine for GXFP5A8B.

TLS transport only. No SPI, GPIO, or device access.
"""

import ssl


class GoodixTlsServer:
    # Offline fixture parameters. Neither is established by the MCU ClientHello.
    IDENTITY = "Client_identity"
    TEST_PSK_SIZE = 32

    def __init__(self, psk: bytes):
        if not ssl.HAS_PSK:
            raise RuntimeError("Python OpenSSL lacks PSK support")

        if not isinstance(psk, bytes) or len(psk) != self.TEST_PSK_SIZE:
            raise ValueError("Expected a 32-byte PSK for the offline test profile")

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.maximum_version = ssl.TLSVersion.TLSv1_2

        context.set_ciphers(
            "PSK-AES128-CBC-SHA256"
        )

        expected_identity = self.IDENTITY
        context.set_psk_server_callback(
            lambda identity: (
                psk if identity == expected_identity else b""
            )
        )

        self._incoming = ssl.MemoryBIO()
        self._outgoing = ssl.MemoryBIO()

        self._tls = context.wrap_bio(
            self._incoming,
            self._outgoing,
            server_side=True,
        )

        self.handshake_complete = False

    def abort(self) -> None:
        """Discard the session and all pending output, including alerts."""
        self.handshake_complete = False
        self._tls = None
        self._incoming = None
        self._outgoing = None

    def feed(self, fragment: bytes) -> None:
        """Supply TLS bytes received from the MCU."""
        if self._incoming is None:
            raise RuntimeError("TLS session aborted")
        if fragment:
            self._incoming.write(fragment)

    def advance(self) -> bool:
        """Advance the TLS handshake without blocking."""

        if self._tls is None:
            raise RuntimeError("TLS session aborted")
        if self.handshake_complete:
            return True

        try:
            self._tls.do_handshake()
            # This profile has no consumer for input ahead of the server flight.
            if self._incoming.pending or self._tls.pending():
                raise ssl.SSLError("Unexpected input after client Finished")
        except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
            return False
        except ssl.SSLError:
            self.abort()
            raise

        self.handshake_complete = True
        return True

    def pull(self) -> bytes:
        """Return pending TLS bytes for B0 framing."""
        if self._outgoing is None:
            return b""
        return self._outgoing.read()

    def cipher(self) -> str | None:
        if not self.handshake_complete:
            return None
        return self._tls.cipher()[0]

    def read_record(self, wire: bytes, capacity: int) -> bytes:
        """Read exactly one authenticated application record or discard the session."""
        if not self.handshake_complete:
            raise RuntimeError("TLS handshake incomplete")
        if capacity <= 0:
            raise ValueError("Expected positive output capacity")
        try:
            if (not 5 < len(wire) <= 16384 or wire[0] != 23
                    or len(wire) != 5 + int.from_bytes(wire[3:5], "big")
                    or self._incoming.pending or self._outgoing.pending or self._tls.pending()):
                raise ssl.SSLError("Unexpected application record boundary")
            self._incoming.write(wire)
            plain = self._tls.read(capacity)
            if not plain or self._tls.pending() or self._incoming.pending or self._outgoing.pending:
                raise ssl.SSLError("Incomplete application record consumption")
            return plain
        except ssl.SSLError:
            self.abort()
            raise
