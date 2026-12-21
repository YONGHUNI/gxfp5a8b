"""Single D0 request and metadata-only ClientHello observation."""

import time

from .goodix_client_hello import inspect_client_hello
from .goodix_irq import wait_rising
from .goodix_packet import receive_transport_packet
from .goodix_protocol import ack_accepted, ack_status, decode_frame, encode_frame
from .goodix_spi_write import encode_spi_write

TLS_START = encode_spi_write(encode_frame(0xD0, bytes(2)))


def _packets(spi, irq, line, start):
    earliest = start
    deadline = start + 3_000_000_000
    for index in range(16):
        remaining = deadline - time.monotonic_ns()
        if remaining <= 0:
            raise TimeoutError("D0 observation deadline exceeded")
        event = wait_rising(irq, timeout=remaining / 1e9,
                            not_before_ns=earliest, line=line)
        earliest = event.timestamp_ns + 1
        # Leave room for F1 and alignment within a 4 KiB spidev buffer.
        packet = receive_transport_packet(spi, max_body_length=2048)
        if packet is None:
            raise ValueError("Invalid or oversized D0 transport header")
        print(f"  IRQ +{(event.timestamp_ns - start) / 1e6:.3f} ms, "
              f"type=0x{packet[0]:02X}, body={len(packet) - 4}")
        if packet[0] == 0xA0:
            frame = decode_frame(packet[:4], packet[4:])
            if index or frame.command != 0xB0:
                raise ValueError(f"Unexpected Milan command 0x{frame.command:02X}")
            status = ack_status(frame, 0xD0)
            print(f"  D0 ACK status: 0x{status:02X}")
            if not ack_accepted(status):
                raise RuntimeError("D0 rejected")
            continue
        if index == 0:
            print("  No preceding Milan ACK observed")
        yield packet
    raise ValueError("D0 packet limit exceeded")


def observe_client_hello(spi, irq, *, line):
    """Never retry D0, provide a key or send TLS data."""
    start = time.monotonic_ns()
    spi.duplex(TLS_START)
    return inspect_client_hello(_packets(spi, irq, line, start))
