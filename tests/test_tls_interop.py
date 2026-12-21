"""Independent TLS 1.2 client with the measured Gram ClientHello shape."""
import ctypes as c
import errno
import os
from pathlib import Path
import shlex
import shutil
import subprocess

import pytest

from tests.test_c_session import api, blocked
from tests.test_c_tls_provider import Provider
from tests.test_c_tls_spi import Bus, packet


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
    tests = Path(__file__).resolve().parent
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
    lib.peer_free.argtypes, lib.peer_free.restype = [c.c_void_p], None
    return lib


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("agree", [False, True])
@pytest.mark.parametrize("split", [False, True])
def test_gram_profile(api, mbed, batch, agree, split):
    calls = []

    @Provider
    def provider(_, identity, out, capacity):
        calls.append(identity)
        if identity != b"mock" or capacity < 16:
            return 0
        c.memmove(out, bytes([1 if agree else 2]) + bytes(15), 16)
        return 16

    bus = Bus()
    out = c.create_string_buffer(4096)
    incoming = b""
    client = mbed.peer_new()
    assert client
    server = api.gx_session_new(provider, None)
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
                assert calls == [b"mock"] and not bus.writes
                blocked(api, server, errno.EACCES)
                bus.queue(packet(data[end:], 0xb2))
            else:
                bus.queue(packet(data))
            rc = api.gx_session_step(server, bus.io, batch)
            assert not bus.pending and not bus.mismatch
            assert calls == ([b"mock"] if flight else [])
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
    finally:
        api.gx_session_free(server)
        mbed.peer_free(client)
