"""Goodix Milan SPI application-frame parsing."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MilanFrame:
    command: int
    payload: bytes


def decode_frame(header: bytes, body: bytes) -> MilanFrame:
    """Validate and decode a Milan application frame."""

    if len(header) != 4:
        raise ValueError("Invalid transport header length")

    if header[0] != 0xA0:
        raise ValueError("Unsupported transport packet type")

    if header[3] != (sum(header[:3]) & 0xFF):
        raise ValueError("Invalid transport header checksum")

    expected_length = int.from_bytes(header[1:3], "little")

    if expected_length != len(body):
        raise ValueError("Transport body length mismatch")

    if len(body) < 4:
        raise ValueError("Milan message too short")

    message_length = int.from_bytes(body[1:3], "little")

    if message_length != len(body) - 3:
        raise ValueError("Milan message length mismatch")

    if (sum(body) & 0xFF) != 0xAA:
        raise ValueError("Invalid Milan checksum")

    return MilanFrame(
        command=body[0],
        payload=body[3:-1],
    )


def ack_status(frame: MilanFrame, expected_command: int) -> int:
    """Extract the status from an ACK for a specific command."""

    if (
        frame.command != 0xB0
        or len(frame.payload) != 2
        or frame.payload[0] != expected_command
    ):
        raise ValueError("Unexpected ACK")

    return frame.payload[1]


def ack_accepted(status: int) -> bool:
    """Bit 0 indicates command acceptance."""
    return bool(status & 0x01)


def decode_gxfp5a8b_chip_id(payload: bytes) -> int:
    """Decode GXFP5A8B Chip ID from the observed register response."""
    if len(payload) != 4:
        raise ValueError("Invalid Chip ID response length")

    # Verified: 0C A1 00 22 -> 0x220C
    return (payload[3] << 8) | payload[0]

def encode_frame(command: int, payload: bytes = b"") -> bytes:
    """Encode a Goodix Geneva/Milan A0 command frame."""

    if not 0 <= command <= 0xFF:
        raise ValueError("Invalid command")

    if not isinstance(payload, bytes):
        raise TypeError("Payload must be bytes")

    if len(payload) > 0xFFFF - 4:
        raise ValueError("Payload exceeds frame length limit")

    inner_length = len(payload) + 1

    body = (
        bytes((command,))
        + inner_length.to_bytes(2, "little")
        + payload
    )

    checksum = (0xAA - sum(body)) & 0xFF
    body += bytes((checksum,))

    header = bytes((0xA0,)) + len(body).to_bytes(2, "little")
    header += bytes((sum(header) & 0xFF,))

    return header + body
