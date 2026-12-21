"""Run the same offline TLS scenarios against both server implementations."""
import ctypes as c
import errno
from pathlib import Path
import shlex
import ssl
import subprocess

import pytest

from research.goodix_tls_engine import GoodixTlsServer


@pytest.fixture(scope="session")
def tls_lib(tmp_path_factory):
    path = tmp_path_factory.mktemp("tls") / "tls.so"
    src = Path(__file__).resolve().parents[1] / "driver/gx-tls.c"
    flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", "openssl"],
                                    text=True)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-fPIC", "-shared", str(src), str(src.with_name("gx-tls-spi.c")),
                    str(src.with_name("gx-capture.c")), str(src.with_name("gx-session.c")),
                    "-o", str(path),
                    *shlex.split(flags)], check=True)
    lib = c.CDLL(str(path))
    ptr = c.c_void_p
    for name, result, args in [
        ("new", ptr, [c.c_char_p, c.c_size_t]),
        ("abort", None, [ptr]), ("free", None, [ptr]),
        ("feed", c.c_int, [ptr, c.c_char_p, c.c_size_t]),
        ("advance", c.c_int, [ptr]),
        ("pull", c.c_int, [ptr, ptr, c.c_size_t]),
        ("cipher", c.c_char_p, [ptr]),
    ]:
        fn = getattr(lib, "gx_tls_" + name)
        fn.argtypes, fn.restype = args, result
    return lib


@pytest.fixture(params=["python", "c"])
def tls_server(request):
    if request.param == "python":
        return GoodixTlsServer
    lib = request.getfixturevalue("tls_lib")

    class CServer:
        def __init__(self, key):
            self.ptr = lib.gx_tls_new(key, len(key))
            if not self.ptr:
                if len(key) != 32:
                    raise ValueError("Invalid test key length")
                pytest.fail("C TLS initialization failed")
            request.addfinalizer(lambda: lib.gx_tls_free(self.ptr))

        def abort(self):
            lib.gx_tls_abort(self.ptr)

        @property
        def handshake_complete(self):
            return self.cipher() is not None

        def cipher(self):
            name = lib.gx_tls_cipher(self.ptr)
            return name.decode() if name else None

        def feed(self, data):
            rc = lib.gx_tls_feed(self.ptr, data, len(data))
            if rc == -errno.ECANCELED:
                raise RuntimeError("aborted")
            assert rc == 0

        def advance(self):
            rc = lib.gx_tls_advance(self.ptr)
            if rc == -errno.ECANCELED:
                raise RuntimeError("aborted")
            if rc == -errno.EPROTO:
                raise ssl.SSLError("Handshake failed")
            assert rc in (0, 1)
            return bool(rc)

        def pull(self):
            buf = c.create_string_buffer(7)
            result = bytearray()
            while True:
                n = lib.gx_tls_pull(self.ptr, buf, len(buf))
                assert 0 <= n <= len(buf)
                if not n:
                    return bytes(result)
                result.extend(buf.raw[:n])

    return CServer
