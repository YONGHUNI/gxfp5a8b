"""Single D0 request and metadata-only ClientHello observation."""

import time

from .goodix_client_hello import inspect_client_hello
from .goodix_irq import wait_rising
from .goodix_packet import receive_transport_packet
from .goodix_protocol import ack_accepted, ack_status, decode_frame, encode_frame
from .goodix_spi_write import encode_spi_write

TLS_START = encode_spi_write(encode_frame(0xD0, bytes(2)))


def _packets(spi, irq, line, start, *, require_ack=False):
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
            if require_ack:
                raise ValueError("Missing D0 ACK")
            print("  No preceding Milan ACK observed")
        yield packet
    raise ValueError("D0 packet limit exceeded")


def observe_client_hello(spi, irq, *, line):
    """Never retry D0, provide a key or send TLS data."""
    start = time.monotonic_ns()
    spi.duplex(TLS_START)
    return inspect_client_hello(_packets(spi, irq, line, start))


def check_local_server_hello(wire: bytes) -> None:
    """Check the observed single-record profile. No SPI handle or key input."""
    import ssl
    from .goodix_tls_records import TLSRecordStream

    # Require exactly the observed layout, allowing the record version and
    # random to vary. Never pass a second handshake message to OpenSSL.
    if (len(wire) != 52 or wire[0] != 22 or wire[1] != 3 or wire[2] > 3
            or wire[3:11] != bytes.fromhex("002f 01 00002b 0303")
            or wire[43:] != bytes.fromhex("00 0004 00ae 00ff 01 00")):
        raise ValueError("Unexpected ClientHello profile")

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("PSK-AES128-CBC-SHA256")
    ctx.options |= ssl.OP_NO_RENEGOTIATION
    ctx.set_psk_server_callback(lambda identity: b"")  # Always reject key requests.
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    server = ctx.wrap_bio(incoming, outgoing, server_side=True)
    incoming.write(wire)
    try:
        server.do_handshake()
    except ssl.SSLWantReadError:
        pass
    else:
        raise RuntimeError("Unexpected TLS completion")

    stream = TLSRecordStream()
    records = stream.feed(outgoing.read())
    if (incoming.pending or stream.pending_bytes or len(records) != 2
            or any(r[:3] != b"\x16\x03\x03" for r in records)
            or records[1][5:] != bytes.fromhex("0e 000000")):
        raise ValueError("Unexpected local TLS response")
    first = records[0]
    if (len(first) < 47 or first[5] != 2 or first[9:11] != b"\x03\x03"
            or int.from_bytes(first[6:9], "big") != len(first) - 9 or first[43] > 32):
        raise ValueError("Malformed local ServerHello")
    pos = 44 + first[43]
    if first[pos:pos + 3] != bytes.fromhex("00ae 00"):
        raise ValueError("Unexpected local cipher or compression")


def observe_local_hello(spi, irq, *, line):
    """As for --client-hello, but require the ACK and one B0 of known shape."""
    start = time.monotonic_ns()
    spi.duplex(TLS_START)
    packets = _packets(spi, irq, line, start, require_ack=True)
    packet = next(packets)
    if packet[0] != 0xB0 or len(packet) != 56:
        raise ValueError("Expected a single 52-byte B0 body")
    summary = inspect_client_hello([packet])
    check_local_server_hello(packet[4:])
    return summary
