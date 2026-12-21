"""Independent TLS 1.2 client with the measured Gram ClientHello shape."""
import ctypes as c
import errno
import os
from pathlib import Path
import shlex
import shutil
import subprocess

import pytest

from tests.unit.test_c_capture import Pixels
from tests.integration.test_c_session import api, blocked
from tests.integration.test_session_engine import adapter, make_engine
from research.goodix_tls_engine import GoodixTlsServer
from tests.integration.test_c_tls_provider import Provider
from tests.mock.spi import Bus
from tests.unit.test_goodix_client_hello import packet


@pytest.fixture(scope="module")
def mbed(tmp_path_factory):
    src = os.getenv("GX_MBEDTLS_SRC")
    if not src:
        pytest.skip("GX_MBEDTLS_SRC missing; run in the project devShell")
    work = tmp_path_factory.mktemp("mbed")
    tree = work / "src"
    shutil.copytree(src, tree)
    for root in ("library", "3rdparty"):
        for directory, _, _ in os.walk(tree / root):
            Path(directory).chmod(0o755)
    tests = Path(__file__).resolve().parents[1] / "mock"
    shutil.copyfile(tests / "mbed-profile.h", work / "profile.h")
    flags = ['-DMBEDTLS_CONFIG_FILE="profile.h"', "-I..", "-I../..", "-fPIC", "-O1"]
    libs = ["libmbedtls.a", "libmbedcrypto.a"]
    subprocess.run(["make", "-j4", "CFLAGS=" + shlex.join(flags), *libs],
                   cwd=tree / "library", check=True, stdout=subprocess.DEVNULL)
    so = work / "peer.so"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared", *flags,
                    "-I../include", str(tests / "mbed-client.c"), *libs, "-o", str(so)],
                   cwd=tree / "library", check=True)
    lib = c.CDLL(str(so))
    lib.peer_new.argtypes, lib.peer_new.restype = [], c.c_void_p
    lib.peer_step.argtypes = [c.c_void_p, c.c_char_p, c.c_size_t, c.c_void_p, c.c_size_t]
    lib.peer_write.argtypes = [*lib.peer_step.argtypes, c.c_size_t]
    lib.peer_free.argtypes, lib.peer_free.restype = [c.c_void_p], None
    return lib


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("agree", [False, True])
@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("backend", ["provider", "session"])
def test_gram_profile(adapter, mbed, batch, agree, split, backend):
    api = adapter
    api.gx_session_gram_window.argtypes = [c.c_void_p, c.c_char_p, c.c_char_p, c.c_size_t]
    api.gx_session_gram_window.restype = c.c_int
    closed = []
    key = bytes([1 if agree else 2]) + bytes(15)
    calls = []

    @Provider
    def provider(_, identity, out, capacity):
        calls.append(identity)
        if identity != b"mock" or capacity < 16:
            return 0
        c.memmove(out, key, len(key))
        return 16

    bus = Bus()
    out = c.create_string_buffer(4096)
    incoming = b""
    client = mbed.peer_new()
    assert client
    if backend == "provider":
        server = api.gx_session_new(provider, None)
    else:
        class SyntheticPeerServer(GoodixTlsServer):
            TEST_PSK_SIZE = 16
            IDENTITY = "mock"

        engine = make_engine(SyntheticPeerServer(key), closed)
        server = api.gx_session_new_engine(engine, 42)
    expected_calls = [b"mock"] if backend == "provider" else []
    try:
        assert server
        for flight in range(2):
            n = mbed.peer_step(client, incoming, len(incoming), out, len(out))
            assert n > 0
            data = out.raw[:n]
            if flight == 0:
                assert len(data) == 52
                assert data[:11] == bytes.fromhex("16 0303 002f 01 00002b 0303")
                assert data[43:] == bytes.fromhex("00 0004 00ae 00ff 01 00")
            if flight and split:
                # Deliver ClientKeyExchange separately from CCS and Finished.
                assert data[0] == 22 and data[5] == 16
                end = 5 + int.from_bytes(data[3:5], "big")
                assert data[end] == 20
                bus.queue(packet(data[:end]))
                assert api.gx_session_step(server, bus.io, batch) == 0
                assert calls == expected_calls and not bus.writes
                blocked(api, server, errno.EACCES)
                bus.queue(packet(data[end:], 0xb2))
            else:
                bus.queue(packet(data))
            rc = api.gx_session_step(server, bus.io, batch)
            assert not bus.pending and not bus.mismatch
            assert calls == (expected_calls if flight else [])
            if flight and not agree:
                assert rc == -errno.EPROTO and not bus.writes
                blocked(api, server, errno.ECANCELED)
                return
            assert rc == flight and bus.writes
            if not flight:
                blocked(api, server, errno.EACCES)
            incoming = b"".join(tx[9:9 + int.from_bytes(tx[6:8], "little")]
                                for tx in bus.writes)
            bus.writes.clear()
        assert mbed.peer_step(client, incoming, len(incoming), out, len(out)) == 0
        # Two independent image boundaries on the same authenticated session.
        layout = int(split)
        wire = c.create_string_buffer(16384)
        for value in (0xabc, 0x123):
            frame = bytes(8 * layout) + value.to_bytes(2, "big") + bytes(10562 + layout)
            assert api.gx_session_down(server, layout) == 0
            n = mbed.peer_write(client, frame, len(frame), wire, len(wire), 1024)
            assert 0 < n <= len(wire)
            for start in range(0, n, 509):
                bus.queue(packet(wire.raw[start:min(n, start + 509)], 0xb2 if start else 0xb0))
                assert api.gx_session_receive(server, bus.io) == 0
            pixels = Pixels()
            assert api.gx_session_finish(server, pixels, len(pixels)) == 0
            assert pixels[0] == value and not any(pixels[1:])
            assert api.gx_session_up(server) == 0
            assert not bus.writes and not bus.pending and not bus.mismatch
        # Gram comparison profile: one full B2 mailbox, no per-row padding.
        frame = bytes.fromhex("6a bc 23 45 fe d1") * (108 * 88 // 4) + b"tail"
        for offset in (None, 13, 1400, 4109):
            assert api.gx_session_down(server, 2) == 0
            n = mbed.peer_write(client, frame, len(frame), wire, len(wire), 0)
            assert n == 14325
            mailbox = packet(wire.raw[:n], 0xb2)
            assert len(mailbox) == 4 + 14334
            if offset is None:
                bus.queue(mailbox)
                assert api.gx_session_receive(server, bus.io) == 0
            else:
                window = mailbox[:4] + bytes(offset - 4) + wire.raw[:n] + bytes(4109 - offset)
                assert api.gx_session_gram_window(server, mailbox[:4], window, len(window)) == 0
            pixels = (c.c_uint16 * (108 * 88))()
            assert api.gx_session_finish(server, pixels, len(pixels)) == 0
            assert list(pixels) == [0xabc, 0x456, 0x123, 0xfed] * (108 * 88 // 4)
            assert api.gx_session_up(server) == 0
            assert not bus.writes and not bus.pending and not bus.mismatch

        # Each authenticated session ends with one rejected mailbox.
        assert api.gx_session_down(server, 2) == 0
        header = mailbox[:4]
        window = bytearray(window)
        if backend == "provider":
            if batch:
                window[4:9] = wire.raw[:5]  # two plausible records
            else:
                window.pop()  # final candidate is truncated
        elif split:
            header = header[:3] + bytes([header[3] ^ 1])
        else:
            window[-1] ^= 1  # damaged encrypted record
        assert api.gx_session_gram_window(server, header, bytes(window), len(window)) == -errno.EPROTO
        blocked(api, server, errno.ECANCELED)
    finally:
        api.gx_session_free(server)
        mbed.peer_free(client)
        assert closed == ([42] if backend == "session" else [])
