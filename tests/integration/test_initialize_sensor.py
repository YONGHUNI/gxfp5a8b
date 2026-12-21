"""Synthetic initialization with real frame decoding and no device access."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import pytest

from tools import initialize_sensor as init
from tools.goodix_protocol import encode_frame


@pytest.fixture
def spi(monkeypatch):
    bus = Mock()
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setitem(sys.modules, "spidev_raw", SimpleNamespace(Spi=lambda *a, **k: bus))
    monkeypatch.setattr(init, "verify_device", Mock())
    monkeypatch.setattr(init, "request_irq", MagicMock())
    monkeypatch.setattr(init.time, "sleep", Mock())
    monkeypatch.setattr("tools.goodix_session.wait_rising",
                        Mock(side_effect=[SimpleNamespace(timestamp_ns=n) for n in range(8)]))
    return bus


def reply(opcode, payload, status=1):
    for frame in (encode_frame(0xB0, bytes([opcode, status])), encode_frame(opcode, payload)):
        yield [b"", frame[:4]]
        yield [b"", frame[4:] + bytes(len(frame) % 2)]


def test_firmware_only_stops_after_a8(spi):
    spi.xfer.side_effect = reply(0xA8, b"GF3268_GM168SEC_APP_20011\0")
    init.main(["--firmware-only"])
    assert spi.duplex.call_args_list == [
        call(b"\xe5"),
        call(bytes.fromhex("F0 3D 00 00 0A A0 06 00 A6 A8 03 00 00 00 FF")),
        call(b"\xf0\x3b\x00"), call(b"\xf0\x3b\x04"),
        call(b"\xf0\x3b\x00"), call(b"\xf0\x3b\x04"),
    ]
    spi.close.assert_called_once_with()


def test_mismatch_stops_full_sequence(spi):
    spi.xfer.side_effect = reply(0xA8, b"unexpected\0")
    with pytest.raises(RuntimeError, match="firmware version"):
        init.main([])
    assert spi.duplex.call_count == 6
    spi.close.assert_called_once_with()


def test_full_sequence_and_otp_redaction(spi, capsys):
    spi.xfer.side_effect = [
        *reply(0xA8, b"GF3268_GM168SEC_APP_20011\0"),
        [b"", b"\x00\xa1"],
        *reply(0xA2, bytes.fromhex("01 00 04")),
        *reply(0x82, bytes.fromhex("0C A1 00 22")),
        *reply(0xA6, b"Z" * 32),
    ]
    init.main([])
    writes = [c.args[0] for c in spi.duplex.call_args_list
              if not c.args[0].startswith(b"\xf0\x3b")]
    assert writes == [
        b"\xe5", init.FIRMWARE_REQUEST, bytes.fromhex("F0 00 A8"),
        bytes.fromhex("F0 3D 00 00 0A A0 06 00 A6 A2 03 00 05 14 EC"),
        bytes.fromhex("F0 3D 00 00 0E A0 09 00 A9 82 06 00 00 00 00 04 00 1E 00"),
        b"\xe5", bytes.fromhex("F0 3D 00 00 0A A0 06 00 A6 A6 03 00 00 00 01"),
    ]
    # Match Linux SPI statistics. Each duplex is a single full-duplex
    # transfer, while xfer groups all its segments into one message.
    duplex = [len(c.args[0]) for c in spi.duplex.call_args_list]
    segments = [c.args[0] for c in spi.xfer.call_args_list]
    lengths = [max(len(tx or b""), rx) for msg in segments for tx, rx, _, _ in msg]
    assert len(duplex) + len(segments) == 40
    assert len(duplex) + len(lengths) == 57
    assert sum(duplex) + sum(lengths) == 274

    output = capsys.readouterr().out
    assert "OTP length: 32 bytes" in output
    assert "ZZZZ" not in output and "5a5a" not in output.lower().replace(" ", "")
    spi.close.assert_called_once_with()


def test_custom_irq_route_for_both_events(spi, monkeypatch):
    waits = Mock(side_effect=[SimpleNamespace(timestamp_ns=n) for n in (10, 20)])
    monkeypatch.setattr("tools.goodix_session.wait_rising", waits)
    spi.xfer.side_effect = reply(0xA8, b"GF3268_GM168SEC_APP_20011\0")
    init.main(["--firmware-only", "--gpio-chip", "/dev/mock", "--irq-line", "17"])
    init.request_irq.assert_called_once_with(chip="/dev/mock", line=17)
    assert [c.kwargs["line"] for c in waits.call_args_list] == [17, 17]


def test_bad_reset_stops_before_chip_and_otp(spi):
    spi.xfer.side_effect = [
        *reply(0xA8, b"GF3268_GM168SEC_APP_20011\0"),
        [b"", b"\x00\xa1"],
        *reply(0xA2, b"\x00\x00\x00"),
    ]
    with pytest.raises(RuntimeError, match="Reset completion"):
        init.main([])
    assert call(init.CHIP_ID_REQUEST) not in spi.duplex.call_args_list
    assert call(init.OTP_REQUEST) not in spi.duplex.call_args_list
    spi.close.assert_called_once_with()


@pytest.mark.parametrize("corrupt", [False, True])
def test_invalid_otp_stays_private(spi, capsys, corrupt):
    otp = list(reply(0xA6, b"Z" * (32 if corrupt else 31)))
    if corrupt:
        body = otp[-1][1]
        otp[-1][1] = body[:-1] + bytes([body[-1] ^ 1])
    spi.xfer.side_effect = [
        *reply(0xA8, b"GF3268_GM168SEC_APP_20011\0"),
        [b"", b"\x00\xa1"],
        *reply(0xA2, bytes.fromhex("01 00 04")),
        *reply(0x82, bytes.fromhex("0C A1 00 22")),
        *otp,
    ]
    with pytest.raises(RuntimeError if corrupt else ValueError) as error:
        init.main([])
    captured = capsys.readouterr()
    text = captured.out + captured.err + str(error.value)
    assert "PASS:" not in text
    assert "ZZZZ" not in text and "5a5a" not in text.lower().replace(" ", "")
    assert spi.duplex.call_args_list.count(call(init.OTP_REQUEST)) == 1
    spi.close.assert_called_once_with()


@pytest.mark.parametrize("otp_size", [31, 32])
@pytest.mark.parametrize("option,observer", [
    ("--client-hello", "observe_client_hello"),
    ("--local-server-hello", "observe_local_hello"),
])
def test_hello_only_after_valid_initialization(spi, monkeypatch, otp_size, option, observer):
    spi.xfer.side_effect = [
        *reply(0xA8, b"GF3268_GM168SEC_APP_20011\0"),
        [b"", b"\x00\xa1"],
        *reply(0xA2, bytes.fromhex("01 00 04")),
        *reply(0x82, bytes.fromhex("0C A1 00 22")),
        *reply(0xA6, bytes(otp_size)),
    ]
    observe = Mock(side_effect=TimeoutError("D0 timeout"))
    monkeypatch.setattr(init, observer, observe)
    with pytest.raises(TimeoutError if otp_size == 32 else ValueError):
        init.main([option])
    if otp_size == 32:
        observe.assert_called_once_with(spi, init.request_irq.return_value.__enter__.return_value,
                                        line=48)
    else:
        observe.assert_not_called()
    spi.close.assert_called_once_with()


@pytest.mark.parametrize("status", [0x01, 0x03])
def test_full_local_hello_observed_ack_patterns(spi, monkeypatch, capsys, status):
    from tools.goodix_tls_probe import TLS_START
    from tests.integration.test_goodix_tls_probe import GRAM, packet

    monkeypatch.setattr("tools.goodix_tls_probe.wait_rising", Mock(side_effect=[
        SimpleNamespace(timestamp_ns=579000), SimpleNamespace(timestamp_ns=12990000)]))
    monkeypatch.setattr("time.monotonic_ns", lambda: 0)
    ack = encode_frame(0xB0, bytes([0xd0, status]))
    hello = packet(0xB0, GRAM)
    spi.xfer.side_effect = [
        *reply(0xA8, init.EXPECTED_FIRMWARE.encode() + b"\0", status),
        [b"", b"\x00\xa1"],
        *reply(0xA2, bytes.fromhex("01 00 04"), status),
        *reply(0x82, bytes.fromhex("0C A1 00 22"), status),
        *reply(0xA6, b"Z" * 32, status),
        [b"", ack[:4]], [b"", ack[4:]],
        [b"", hello[:4]], [b"", hello[4:]],
    ]
    init.main(["--local-server-hello"])
    writes = [c.args[0] for c in spi.duplex.call_args_list
              if c.args[0].startswith(b"\xf0\x3d")]
    assert writes == [init.FIRMWARE_REQUEST, init.RESET_REQUEST, init.CHIP_ID_REQUEST,
                      init.OTP_REQUEST, TLS_START]
    spi.close.assert_called_once_with()
    output = capsys.readouterr().out
    assert output.count(f"ACK status: 0x{status:02X}") == 5
    assert "Local OpenSSL selected 0x00AE. No TLS reply sent. Not authenticated." in output
    assert "ZZZZ" not in output
