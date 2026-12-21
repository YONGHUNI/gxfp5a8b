"""Extract TLS fragments from Geneva B0/B2 packets.

No hardware access, TLS decryption, or key management.
"""

from .goodix_transport import decode_transport_header


def extract_tls_fragment(packet: bytes) -> bytes:
    """Extract TLS bytes from one complete B0/B2 transport packet."""

    if len(packet) < 4:
        raise ValueError("Transport packet too short")

    packet_type = packet[0]

    if packet_type not in (0xB0, 0xB2):
        raise ValueError("Not a TLS transport packet")

    header = decode_transport_header(
        packet[:4],
        max_body_length=65535,
    )

    if len(packet) != 4 + header.body_length:
        raise ValueError("Transport packet length mismatch")

    # B2 carries 9 additional bytes before its TLS payload.
    offset = 13 if packet_type == 0xB2 else 4

    if len(packet) < offset:
        raise ValueError("Incomplete B2 metadata")

    return packet[offset:]
