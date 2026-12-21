"""GPIO interrupt support for GXFP5A8B."""

import math

GPIO_CHIP = "/dev/gpiochip0"
IRQ_LINE = 48


def request_irq(*, line=IRQ_LINE, chip=GPIO_CHIP):
    import gpiod
    from gpiod.line import Direction, Edge

    return gpiod.request_lines(
        chip,
        consumer="gxfp5a8b-irq-test",
        config={
            line: gpiod.LineSettings(
                direction=Direction.INPUT,
                edge_detection=Edge.RISING,
            ),
        },
    )


def validate_timeout(timeout):
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Timeout must be finite and positive")


def wait_rising(request, timeout=1.0, *, not_before_ns=None, line=IRQ_LINE):
    """Wait for a fresh GPIO rising-edge event.

    Event timestamps use the kernel monotonic clock.
    Stale events are discarded until timeout.
    """
    import time

    validate_timeout(timeout)

    deadline = time.monotonic() + timeout

    while True:
        remaining = deadline - time.monotonic()

        if remaining <= 0:
            raise TimeoutError(f"GPIO {line} IRQ timeout")

        if not request.wait_edge_events(timeout=remaining):
            raise TimeoutError(f"GPIO {line} IRQ timeout")

        events = request.read_edge_events(max_events=1)

        if len(events) != 1:
            raise RuntimeError("Unexpected GPIO event count")

        event = events[0]

        if event.line_offset != line:
            raise RuntimeError("Unexpected GPIO line")

        if (
            not_before_ns is not None
            and event.timestamp_ns < not_before_ns
        ):
            # Ignore IRQ generated before the current command.
            continue

        return event
