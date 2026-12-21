"""Synthetic TLS flights and encrypted synthetic frames on a mock bus."""
import ctypes as c
import errno
import ssl

import pytest

from tests.unit.test_c_capture import Pixels, configure_reference
from tests.integration.test_c_tls_provider import Provider
from tests.mock.spi import Bus, IO
from tests.unit.test_goodix_client_hello import packet
from tests.unit.test_goodix_tls_engine import make_client


@pytest.fixture
def api(tls_lib):
    ptr = c.c_void_p
    for name, result, args in [
        ("new", ptr, [Provider, ptr]), ("free", None, [ptr]),
        ("cancel", None, [ptr]), ("step", c.c_int, [ptr, c.POINTER(IO), c.c_bool]),
        ("down", c.c_int, [ptr, c.c_int]), ("up", c.c_int, [ptr]),
        ("receive", c.c_int, [ptr, c.POINTER(IO)]),
        ("finish", c.c_int, [ptr, c.POINTER(c.c_uint16), c.c_size_t]),
    ]:
        fn = getattr(tls_lib, "gx_session_" + name)
        fn.argtypes, fn.restype = args, result
    configure_reference(tls_lib)
    return tls_lib


def blocked(api, s, err):
    out = Pixels(123)
    assert api.gx_session_down(s, 0) == -err
    assert api.gx_session_receive(s, None) == -err
    assert api.gx_session_finish(s, out, len(out)) == -err
    assert out[0] == 123
    assert api.gx_session_up(s) == -err


def test_missing_provider(api):
    assert not api.gx_session_new(Provider(), None)
    blocked(api, None, errno.ECANCELED)


def run(api, bus, case, batch):
    key = bytes(range(16))
    calls = []

    @Provider
    def lookup(ctx, name, out, capacity):
        calls.append(name)
        if name != b"mock" or case == "reject" or capacity < len(key):
            return 0
        c.memmove(out, key, len(key))
        return len(key)

    s = api.gx_session_new(lookup, None)
    assert s
    try:
        client, incoming, outgoing = make_client(identity="mock", psk=key)
        for i in range(2):
            with pytest.raises(ssl.SSLWantReadError):
                client.do_handshake()
            data = outgoing.read()
            bus.queue(packet(data[:3]))
            assert api.gx_session_step(s, bus.io, batch) == 0
            assert not bus.writes and not bus.pending
            blocked(api, s, errno.EACCES)
            if case == "cancel-fragment":
                break
            if i == 1 and case == "extra-after-finished":
                data += b"\x17"
            bus.queue(packet(data[3:], 0xb2))
            if i == 1 and case == "final-write":
                bus.fail_at = bus.calls + 5
            rc = api.gx_session_step(s, bus.io, batch)
            assert not bus.pending and not bus.mismatch
            if i == 1 and case in ("reject", "final-write", "extra-after-finished"):
                assert rc == (-errno.EIO if case == "final-write" else -errno.EPROTO)
                assert not bus.writes
                blocked(api, s, errno.ECANCELED)
                break
            assert rc == i and bus.writes
            for tx in bus.writes:
                incoming.write(tx[9:9+int.from_bytes(tx[6:8], "little")])
            bus.writes.clear()
            if i == 0:
                assert not calls
                blocked(api, s, errno.EACCES)
                if case == "cancel-flight":
                    break
        else:
            client.do_handshake()
            n = bus.calls
            assert api.gx_session_step(s, bus.io, batch) == -errno.EALREADY
            assert bus.calls == n
            assert api.gx_session_receive(s, bus.io) == -errno.EPROTO
            layout = int(case in ("spi-layout", "calibration-spi"))
            if case.startswith("calibration-"):
                check_reference_frames(api, bus, s, client, outgoing, layout)
            assert api.gx_session_down(s, layout) == 0
            frame = bytes(8 * layout) + bytes.fromhex("0a bc") + bytes(10562 + layout)
            for chunk in (frame[:23], frame[23:]):
                assert client.write(chunk) == len(chunk)
            encrypted = outgoing.read()
            assert encrypted[0] == 23
            if case in ("zero-length", "oversize", "alert-header"):
                header = {
                    "zero-length": encrypted[:3] + bytes(2),
                    "oversize": encrypted[:3] + (16380).to_bytes(2, "big"),
                    "alert-header": b"\x15" + encrypted[1:5],
                }[case]
                bus.queue(packet(header[:3]))
                assert api.gx_session_receive(s, bus.io) == 0
                bus.queue(packet(header[3:], 0xb2))
                err = errno.EPROTO if case == "alert-header" else errno.EMSGSIZE
                assert api.gx_session_receive(s, bus.io) == -err
                blocked(api, s, errno.ECANCELED)
                api.gx_session_cancel(s)
                assert not bus.writes and not bus.pending and not bus.mismatch
                return
            split = 5 if case == "valid-header" else 3
            bus.queue(packet(encrypted[:split]))
            assert api.gx_session_receive(s, bus.io) == 0
            out = Pixels(123)
            if case == "early-up":
                assert api.gx_session_up(s) == -errno.ECANCELED
                blocked(api, s, errno.ECANCELED)
            elif case == "closed":
                with pytest.raises(ssl.SSLWantReadError):
                    client.unwrap()
                end = 5 + int.from_bytes(encrypted[3:5], "big")
                # Deliver both data records followed by the peer close alert.
                bus.queue(packet(encrypted[split:end]))
                assert api.gx_session_receive(s, bus.io) == 0
                bus.queue(packet(encrypted[end:] + outgoing.read()))
                assert api.gx_session_receive(s, bus.io) == -errno.EPROTO
                blocked(api, s, errno.ECANCELED)
            elif case == "partial-image":
                # End exactly after the first complete TLS record.
                end = 5 + int.from_bytes(encrypted[3:5], "big")
                bus.queue(packet(encrypted[split:end]))
                assert api.gx_session_receive(s, bus.io) == 0
            else:
                tail = encrypted[split:]
                if case == "truncated":
                    tail = tail[:-1]
                if case == "corrupt":
                    tail = tail[:-1] + bytes([tail[-1] ^ 1])
                bus.queue(packet(tail, 0xb2))
                rc = api.gx_session_receive(s, bus.io)
                if case == "corrupt":
                    assert rc == -errno.EPROTO
                    blocked(api, s, errno.ECANCELED)
                elif case == "truncated":
                    assert rc == 0
                    assert api.gx_session_finish(s, out, len(out)) == -errno.EMSGSIZE
                    assert out[0] == 123
                    blocked(api, s, errno.ECANCELED)
                else:
                    assert rc == 0
                    assert api.gx_session_finish(s, out, len(out)) == 0
                    assert out[0] == 0xabc and not any(out[1:])
                    assert api.gx_session_up(s) == 0
                    # A second frame uses the same TLS connection, new pixels.
                    assert api.gx_session_down(s, layout) == 0
                    assert client.write(bytes(len(frame))) == len(frame)
                    bus.queue(packet(outgoing.read()))
                    assert api.gx_session_receive(s, bus.io) == 0
                    assert api.gx_session_finish(s, out, len(out)) == 0
                    assert not any(out)
                    assert api.gx_session_up(s) == 0
        assert calls == ([] if case.startswith("cancel-") else [b"mock"])
        n = bus.calls
        api.gx_session_cancel(s)
        api.gx_session_cancel(s)
        blocked(api, s, errno.ECANCELED)
        assert api.gx_session_step(s, bus.io, batch) == -errno.ECANCELED
        assert bus.calls == n and not bus.writes and not bus.pending
    finally:
        api.gx_session_free(s)


@pytest.mark.parametrize("batch", [True, False])
@pytest.mark.parametrize("case", ["cancel-fragment", "cancel-flight", "reject",
                                  "extra-after-finished", "final-write", "partial-image", "complete",
                                  "calibration-spi", "calibration-usb",
                                  "zero-length", "oversize", "alert-header", "valid-header",
                                  "early-up", "truncated", "corrupt", "spi-layout", "closed"])
def test_clean_reconnect(api, case, batch):
    bus = Bus()
    run(api, bus, case, batch)
    run(api, bus, "complete", batch)


@pytest.mark.parametrize("batch,fail_write", [(True, 1), (False, 1), (False, 2)])
def test_first_flight_io_failure_never_retries(api, batch, fail_write):
    """A failed second transfer cannot retract the first ServerHello."""
    calls = []

    @Provider
    def deny(*_):
        calls.append(True)
        return 0

    bus = Bus()
    s = api.gx_session_new(deny, None)
    assert s
    try:
        # Synthetic random, observed ClientHello shape, no hardware.
        from tests.integration.test_goodix_tls_probe import GRAM
        bus.queue(packet(GRAM))
        bus.fail_at = len(bus.pending) + fail_write
        assert api.gx_session_step(s, bus.io, batch) == -errno.EIO
        assert not bus.pending and not bus.mismatch and not calls
        assert len(bus.writes) == fail_write - 1
        if bus.writes:
            assert bus.writes[0][9] == 22 and bus.writes[0][14] == 2
        count = bus.calls
        blocked(api, s, errno.ECANCELED)
        assert api.gx_session_step(s, bus.io, batch) == -errno.ECANCELED
        assert bus.calls == count == bus.fail_at
    finally:
        api.gx_session_free(s)


def check_reference_frames(api, bus, s, client, outgoing, layout):
    # Explicit synthetic frame boundaries. No physical contact command.
    def receive(levels):
        rows = bytearray()
        for value in levels:
            high, low = divmod(value, 256)
            shared = ((value & 15) << 4) | high
            group = bytes([shared, low, low, value >> 4, value >> 4, shared])
            rows.extend(group * 16 + bytes(36))
        frame = bytes(8 * layout) + rows + bytes(4 + layout)
        assert api.gx_session_down(s, layout) == 0
        assert client.write(frame) == len(frame)
        wire = outgoing.read()
        for part, kind in [(wire[:5], 0xb0), (wire[5:], 0xb2)]:
            bus.queue(packet(part, kind))
            assert api.gx_session_receive(s, bus.io) == 0
        pixels = Pixels()
        assert api.gx_session_finish(s, pixels, len(pixels)) == 0
        assert api.gx_session_up(s) == 0
        assert not bus.pending and not bus.mismatch
        expected = [v for v in levels for _ in range(64)] if layout else levels * 64
        assert list(pixels) == expected
        return pixels

    base = [1800 + 5 * row for row in range(80)]
    a = receive(base)
    b = receive([v + 1 for v in base])
    c = receive([4095 if i % 2 else 0 for i in range(80)])
    ref = Pixels()
    assert api.gx_reference_median(a, b, c, len(a), ref, len(ref)) == 0
    assert max(abs(x - y) for x, y in zip(a, ref)) <= 1
    for strength in [0, 90, 0]:
        pixels = receive([v + 120 + (strength if i % 2 else -strength)
                          for i, v in enumerate(base)])
        assert api.gx_contact_span(pixels, ref, len(ref)) == abs(2 * strength - 1)
