from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from tools.check_firmware import sensor_args
from tools.goodix_protocol import encode_frame
from tools.goodix_tls_probe import TLS_START, observe_client_hello

ACK = encode_frame(0xB0, bytes.fromhex("d0 03"))
BODY = b"\x03\x03" + b"Z" * 32 + bytes.fromhex("00 0002 00ae 01 00")
HELLO = bytes.fromhex("16 0301 002d 01 000029") + BODY


def packet(kind, data):
    h = bytes([kind]) + len(data).to_bytes(2, "little")
    return h + bytes([sum(h) & 255]) + data


def bus(monkeypatch, packets):
    monkeypatch.setattr("time.monotonic_ns", lambda: 100)
    spi, irq = Mock(), Mock()
    events = [SimpleNamespace(line_offset=48, timestamp_ns=t)
              for t in [99, *range(101, 101 + len(packets))]]
    irq.wait_edge_events.side_effect = lambda timeout: bool(events)
    irq.read_edge_events.side_effect = lambda max_events: [events.pop(0)]
    spi.xfer.side_effect = [
        [b"", chunk] for p in packets for chunk in (p[:4], p[4:] + bytes(len(p) % 2))
    ]
    return spi, irq


@pytest.mark.parametrize("ack", [True, False])
def test_one_d0_no_tls_reply(monkeypatch, ack, capsys):
    packets = [ACK] if ack else []
    packets += [packet(0xB0, HELLO[:3]), packet(0xB2, bytes(9) + HELLO[3:])]
    spi, irq = bus(monkeypatch, packets)
    result = observe_client_hello(spi, irq, line=48)
    assert result.offers_tested_cipher
    expected = [call(bytes.fromhex("f0 3d 00 00 0a a0 06 00 a6 d0 03 00 00 00 d7"))]
    for p in packets:
        expected += [call(b"\xf0\x3b\x00"),
                     call(b"\xf0\x40\x62" if p[0] == 0xB2 else b"\xf0\x3b\x04")]
    assert spi.duplex.call_args_list == expected
    assert "ZZZZ" not in capsys.readouterr().out


@pytest.mark.parametrize("packets,exc", [
    ([], TimeoutError), ([ACK], TimeoutError), ([ACK, ACK], ValueError),
    ([encode_frame(0xB0, b"\xd0\x00")], RuntimeError),
    ([encode_frame(0xB0, b"\xa6\x03")], ValueError),
    ([packet(0xB0, bytes(2049))], ValueError),
    ([packet(0xB0, b"\x16\x03\x03\x01\x00")]+[packet(0xB0, b"x")]*15, ValueError),
])
def test_stops_without_retry(monkeypatch, packets, exc):
    spi, irq = bus(monkeypatch, packets)
    with pytest.raises(exc):
        observe_client_hello(spi, irq, line=48)
    assert spi.duplex.call_args_list.count(call(TLS_START)) == 1


def test_explicit_option_only():
    assert sensor_args(["--client-hello"])[0] == "--client-hello"
    for argv in (["--client"], ["--client-hello", "--full-init"]):
        with pytest.raises(SystemExit):
            sensor_args(argv)


def test_observed_hello_shape_reaches_offline_server_hello(monkeypatch):
    from research.goodix_tls_engine import GoodixTlsServer
    from tools.goodix_tls_records import TLSRecordStream

    # Synthetic random and record version. Only the size, legacy_version
    # and offered codes were reported by the live metadata probe.
    wire = (bytes.fromhex("16 0303 002f 01 00002b 0303") + bytes(range(32))
            + bytes.fromhex("00 0004 00ae 00ff 01 00"))
    assert len(wire) == 52
    spi, irq = bus(monkeypatch, [ACK, packet(0xB0, wire)])
    hello = observe_client_hello(spi, irq, line=48)
    assert hello.legacy_version == 0x0303
    assert hello.cipher_suites == (0x00AE, 0x00FF)
    assert hello.offers_tested_cipher

    # Run the server separately. No output goes back to SPI.
    server = GoodixTlsServer(bytes(32))
    server.feed(wire)
    assert not server.advance()
    records = TLSRecordStream().feed(server.pull())
    first = records[0]
    assert first[0] == 22 and first[5] == 2  # handshake, ServerHello
    assert first[9:11] == b"\x03\x03"
    session_id_size = first[43]
    suite = 44 + session_id_size
    assert first[suite:suite + 2] == b"\x00\xae"
    assert not server.handshake_complete
    server.abort()


GRAM = (bytes.fromhex("16 0303 002f 01 00002b 0303") + b"Z" * 32
        + bytes.fromhex("00 0004 00ae 00ff 01 00"))


@pytest.mark.parametrize("version", [1, 3])
def test_local_openssl_matches_receive_only_spi(monkeypatch, capsys, version):
    from tools.goodix_tls_probe import observe_local_hello

    wire = GRAM[:2] + bytes([version]) + GRAM[3:]
    packets = [ACK, packet(0xB0, wire)]
    reference, irq = bus(monkeypatch, packets)
    summary = observe_client_hello(reference, irq, line=48)
    spi, irq = bus(monkeypatch, packets)
    assert observe_local_hello(spi, irq, line=48) == summary
    assert spi.mock_calls == reference.mock_calls
    assert spi.duplex.call_args_list.count(call(TLS_START)) == 1
    assert "ZZZZ" not in capsys.readouterr().out


@pytest.mark.parametrize("packets", [
    [packet(0xB0, GRAM)],
    [ACK, packet(0xB2, bytes(9) + GRAM)],
    [ACK, packet(0xB0, GRAM[:3])],
    [ACK, packet(0xB0, GRAM + b"\x16")],
    [ACK, packet(0xB0, GRAM[:-1] + b"\x01")],
    [ACK, packet(0xB0, GRAM.replace(b"\x00\xae", b"\x00\x2f"))],
])
def test_local_rejects_unexpected_input(monkeypatch, packets):
    from tools.goodix_tls_probe import observe_local_hello

    spi, irq = bus(monkeypatch, packets)
    with pytest.raises(ValueError):
        observe_local_hello(spi, irq, line=48)
    assert [x.args[0] for x in spi.duplex.call_args_list
            if x.args[0].startswith(b"\xf0\x3d")] == [TLS_START]


def test_local_explicit_only():
    assert sensor_args(["--local-server-hello"]) == [
        "--local-server-hello", "--gpio-chip", "/dev/gpiochip0", "--irq-line", "48"]
    for argv in (["--local"], ["--local-server-hello", "--client-hello"]):
        with pytest.raises(SystemExit):
            sensor_args(argv)
