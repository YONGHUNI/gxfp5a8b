"""IRQ-driven Goodix Milan command transactions."""

import time

from .goodix_irq import IRQ_LINE, validate_timeout, wait_rising
from .goodix_protocol import ack_status, ack_accepted
from .goodix_spi import receive_frame


def exchange_two_irq(
    spi,
    irq,
    request: bytes,
    expected_command: int,
    *,
    irq_line: int = IRQ_LINE,
    ack_timeout: float = 1.0,
    response_timeout: float = 2.0,
):
    """Execute a command with separate ACK and response IRQs.

    Returns (response_frame, ack_status_code, irq_interval_ms).

    Only use for commands known to generate two rising-edge events.
    The response payload is never printed by this function.
    """

    if not request:
        raise ValueError("Empty SPI request")

    if not 0 <= expected_command <= 0xFF:
        raise ValueError("Invalid expected command")

    validate_timeout(ack_timeout)
    validate_timeout(response_timeout)

    started_ns = time.monotonic_ns()
    spi.duplex(request)

    ack_event = wait_rising(
        irq,
        line=irq_line,
        timeout=ack_timeout,
        not_before_ns=started_ns,
    )

    ack = receive_frame(spi)

    if ack is None:
        raise RuntimeError("Invalid Milan ACK frame")

    status = ack_status(ack, expected_command)

    if not ack_accepted(status):
        raise RuntimeError("Milan command rejected")

    response_event = wait_rising(
        irq,
        line=irq_line,
        timeout=response_timeout,
        not_before_ns=ack_event.timestamp_ns + 1,
    )

    response = receive_frame(spi)

    if response is None:
        raise RuntimeError("Invalid Milan response frame")

    if response.command != expected_command:
        raise RuntimeError("Unexpected Milan response command")

    interval_ms = (
        response_event.timestamp_ns - ack_event.timestamp_ns
    ) / 1_000_000

    return response, status, interval_ms
