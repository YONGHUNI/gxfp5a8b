"""Offline trusted session adapter. No key callback crosses the C interface."""
import ctypes as c
import errno
import ssl

import pytest

from tests.integration.test_c_session import api, blocked
from tests.unit.test_c_capture import Pixels
from tests.mock.spi import Bus
from tests.unit.test_goodix_client_hello import packet
from tests.unit.test_goodix_tls_engine import make_client, TEST_PSK
from research.goodix_tls_engine import GoodixTlsServer

Ptr, Size = c.c_void_p, c.c_size_t
Handshake = c.CFUNCTYPE(c.c_int, Ptr, Ptr, Size)
Pull = c.CFUNCTYPE(c.c_int, Ptr, Ptr, Size)
Read = c.CFUNCTYPE(c.c_int, Ptr, Ptr, Size, Ptr, Size)
Destroy = c.CFUNCTYPE(None, Ptr)


class Engine(c.Structure):
    _fields_ = [("handshake", Handshake), ("pull", Pull), ("read", Read),
                ("destroy", Destroy)]


@pytest.fixture
def adapter(api):
    api.gx_session_new_engine.argtypes = [c.POINTER(Engine), Ptr]
    api.gx_session_new_engine.restype = Ptr
    return api


def make_engine(server, closed, case="ok"):
    @Handshake
    def handshake(ctx, buf, size):
        try:
            server.feed(c.string_at(buf, size))
            return int(server.advance())
        except ssl.SSLError:
            return -errno.EPROTO

    @Pull
    def pull(ctx, out, capacity):
        data = server.pull()
        if len(data) > capacity:
            return -errno.EMSGSIZE
        c.memmove(out, data, len(data))
        return len(data)

    @Read
    def read(ctx, wire, size, out, capacity):
        if case == "oversize-read":
            return capacity + 1
        if case == "empty-read":
            return 0
        try:
            plain = server.read_record(c.string_at(wire, size), capacity)
        except ssl.SSLError:
            return -errno.EPROTO
        c.memmove(out, plain, len(plain))
        return len(plain)

    @Destroy
    def destroy(ctx):
        closed.append(ctx)
        server.abort()

    return Engine(handshake, pull, read, destroy)


@pytest.mark.parametrize("batch", [True, False])
@pytest.mark.parametrize("case", ["ok", "wrong-key", "oversize-read", "empty-read", "bad-record", "oversize-plain"])
def test_session_owned_tls(adapter, batch, case):
    server = GoodixTlsServer(TEST_PSK)
    closed = []
    bus = Bus()

    engine = make_engine(server, closed, case)
    s = adapter.gx_session_new_engine(engine, 42)
    assert s
    try:
        key = TEST_PSK[::-1] if case == "wrong-key" else TEST_PSK
        client, incoming, outgoing = make_client(psk=key)
        for i in range(2):
            with pytest.raises(ssl.SSLWantReadError):
                client.do_handshake()
            data = outgoing.read()
            bus.queue(packet(data[:4]))
            assert adapter.gx_session_step(s, bus.io, batch) == 0
            blocked(adapter, s, errno.EACCES)
            assert not bus.writes
            bus.queue(packet(data[4:], 0xb2))
            rc = adapter.gx_session_step(s, bus.io, batch)
            if i and case == "wrong-key":
                assert rc == -errno.EPROTO and not bus.writes
                assert closed == [42]
                blocked(adapter, s, errno.ECANCELED)
                return
            assert rc == i and bus.writes
            for tx in bus.writes:
                incoming.write(tx[9:9 + int.from_bytes(tx[6:8], "little")])
            bus.writes.clear()
        client.do_handshake()
        assert adapter.gx_session_down(s, int(case == "oversize-plain")) == 0
        frame = bytes.fromhex("0a bc") + bytes(10562)
        if case == "oversize-plain":
            frame = bytes(10573 + 64)
        assert client.write(frame) == len(frame)
        record = outgoing.read()
        if case == "bad-record":
            record = record[:-1] + bytes([record[-1] ^ 1])
        bus.queue(packet(record))
        rc = adapter.gx_session_receive(s, bus.io)
        if case != "ok":
            assert rc == -errno.EPROTO and closed == [42]
            blocked(adapter, s, errno.ECANCELED)
        else:
            out = Pixels()
            assert rc == 0 and not closed
            assert adapter.gx_session_finish(s, out, len(out)) == 0
            assert out[0] == 0xabc and not any(out[1:])
    finally:
        adapter.gx_session_cancel(s)
        adapter.gx_session_free(s)
        assert closed == [42]
        assert not bus.mismatch and not bus.pending and not bus.writes


@pytest.mark.parametrize("state,output,err", [
    (2, b"", errno.EPROTO),
    (1, b"", errno.EPROTO),
    (1, bytes.fromhex("16 0303 0001 00"), errno.EPROTO),
    (1, bytes.fromhex("14 0303 0001 01"), errno.EPROTO),
    (0, bytes.fromhex("16 0303 0001 00 17 0303 0001 00"), errno.EPROTO),
    (0, bytes.fromhex("15 0303 0001 00"), errno.EPROTO),
    (0, None, errno.EMSGSIZE),
    (-errno.EACCES, b"", errno.EACCES),
])
def test_invalid_engine_stops_before_output(adapter, state, output, err):
    closed = []
    pulls = []

    @Pull
    def pull(ctx, out, capacity):
        pulls.append(ctx)
        if output is None:
            return capacity + 1
        if len(pulls) > 1:
            return 0
        c.memmove(out, output, len(output))
        return len(output)

    engine = Engine(Handshake(lambda *_: state), pull, Read(lambda *_: -1),
                    Destroy(closed.append))
    assert not adapter.gx_session_new_engine(Engine(), 12)
    assert not adapter.gx_session_new_engine(engine, None)
    assert not closed
    s = adapter.gx_session_new_engine(engine, 12)
    assert s
    bus = Bus()
    try:
        bus.queue(packet(b"fragment"))
        assert adapter.gx_session_step(s, bus.io, False) == -err
        assert not bus.writes and not bus.pending and not bus.mismatch
        assert closed == [12]
        if state not in (0, 1):
            assert not pulls
        assert adapter.gx_session_step(s, bus.io, False) == -errno.ECANCELED
        assert bus.calls == 4
    finally:
        adapter.gx_session_free(s)
    assert closed == [12]


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("fault", ["early-complete", "early-ccs", "missing-done",
                                   "duplicate-first", "late-ccs", "repeated-hello-final"])
def test_engine_flight_order(adapter, batch, fault):
    # Real first flight from a synthetic peer. Faults model a broken adapter,
    # not a physical device. No bad output may reach the mock transport.
    server = GoodixTlsServer(TEST_PSK)
    client, _, outgoing = make_client()
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    hello = outgoing.read()
    server.feed(hello)
    assert not server.advance()
    first = server.pull()
    end = 5 + int.from_bytes(first[3:5], "big")
    assert first[5] == 2 and first[end + 5] == 14
    server.abort()
    ccs = bytes.fromhex("14 0303 0001 01 16 0303 0001 00")
    closed, queue = [], []

    @Pull
    def pull(ctx, buf, capacity):
        if not queue:
            return 0
        data = queue.pop()
        c.memmove(buf, data, len(data))
        return len(data)

    complete = fault == "early-complete"
    engine = Engine(Handshake(lambda *_: int(complete)),
                    pull, Read(lambda *_: -1), Destroy(closed.append))
    s = adapter.gx_session_new_engine(engine, 19)
    assert s
    bus = Bus()
    try:
        if fault in ("duplicate-first", "late-ccs", "repeated-hello-final"):
            queue.append(first)
            bus.queue(packet(hello))
            assert adapter.gx_session_step(s, bus.io, batch) == 0
            assert len(bus.writes) == (1 if batch else 2)
            bus.writes.clear()
        complete = fault in ("early-complete", "repeated-hello-final")
        queue.append({"duplicate-first": first, "missing-done": first[:end],
                      "repeated-hello-final": first + ccs}.get(fault, ccs))
        bus.queue(packet(hello))
        assert adapter.gx_session_step(s, bus.io, batch) == -errno.EPROTO
        assert not bus.writes and not bus.pending and not bus.mismatch
        blocked(adapter, s, errno.ECANCELED)
    finally:
        adapter.gx_session_free(s)
    assert closed == [19]


@pytest.mark.parametrize("hint", [False, True])
def test_first_flight_message_boundaries(adapter, hint):
    # Regroup an actual synthetic ServerHello and ServerHelloDone. Exercise
    # splits within both message headers, payloads, and at message boundaries.
    server = GoodixTlsServer(TEST_PSK)
    client, _, outgoing = make_client()
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    hello = outgoing.read()
    server.feed(hello)
    assert not server.advance()
    first = server.pull()
    server.abort()
    end = 5 + int.from_bytes(first[3:5], "big")
    extra = bytes.fromhex("0c 000003 0001 41") if hint else b""
    messages = first[5:end] + extra + first[end + 5:]
    queue, closed = [], []

    def record(data):
        return bytes.fromhex("16 0303") + len(data).to_bytes(2, "big") + data

    @Pull
    def pull(ctx, out, capacity):
        if not queue:
            return 0
        data = queue.pop()
        c.memmove(out, data, len(data))
        return len(data)

    engine = Engine(Handshake(lambda *_: 0), pull, Read(lambda *_: -1),
                    Destroy(closed.append))
    for split in range(len(messages)):
        bus = Bus()
        wire = (record(messages[:split]) if split else b"") + record(messages[split:])
        queue.append(wire)
        s = adapter.gx_session_new_engine(engine, split + 1)
        assert s
        try:
            bus.queue(packet(hello))
            assert adapter.gx_session_step(s, bus.io, True) == 0
            assert len(bus.writes) == 1 and bus.writes[0][9:9 + len(wire)] == wire
            blocked(adapter, s, errno.EACCES)
        finally:
            adapter.gx_session_free(s)
    assert closed == list(range(1, len(messages) + 1))
