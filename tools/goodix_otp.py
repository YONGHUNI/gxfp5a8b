"""Metadata-only validation for GXFP5A8B OTP responses.

Do not print, log, or persist device-specific OTP payloads.
"""

from .goodix_protocol import MilanFrame

OTP_COMMAND = 0xA6
OTP_SIZE = 32


def validate_otp_response(frame: MilanFrame) -> int:
    """Validate command and payload size without exposing OTP bytes."""

    if frame.command != OTP_COMMAND:
        raise ValueError("Unexpected OTP response command")

    if len(frame.payload) != OTP_SIZE:
        raise ValueError("Unexpected OTP payload length")

    return OTP_SIZE
