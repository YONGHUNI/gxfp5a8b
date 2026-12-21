"""In-memory synthetic identities only. No configuration, device or file I/O."""
import ctypes as c
import errno
import ssl

import pytest

from tests.unit.test_goodix_tls_engine import make_client

Provider = c.CFUNCTYPE(c.c_size_t, c.c_void_p, c.c_char_p, c.c_void_p, c.c_size_t)


@pytest.fixture
def engine(tls_lib):
    create = tls_lib.gx_tls_new_with_provider
    create.argtypes = [Provider, c.c_void_p]
    create.restype = c.c_void_p
    return tls_lib


def test_missing_provider(engine):
    assert not engine.gx_tls_new_with_provider(Provider(), None)


@pytest.mark.parametrize("case", ["ok", "denied", "overflow", "unknown", "wrong-key"])
def test_session_provider(engine, case):
    calls = []
    identity = "offline-fixture"
    key = bytes(range(16))

    @Provider
    def lookup(ctx, offered, out, cap):
        calls.append((ctx, offered))
        if offered != identity.encode() or cap < len(key):
            return 0
        c.memmove(out, key, len(key))
        if case == "denied":
            return 0
        return cap + 1 if case == "overflow" else len(key)

    ptr = engine.gx_tls_new_with_provider(lookup, 17)
    assert ptr
    try:
        name = "Client_identity" if case == "unknown" else identity
        client, incoming, outgoing = make_client(
            identity=name, psk=key[::-1] if case == "wrong-key" else key)
        buf = c.create_string_buffer(4096)
        for step in range(2):
            with pytest.raises(ssl.SSLWantReadError):
                client.do_handshake()
            fragment = outgoing.read()
            assert engine.gx_tls_feed(ptr, fragment, len(fragment)) == 0
            rc = engine.gx_tls_advance(ptr)
            n = engine.gx_tls_pull(ptr, buf, len(buf))
            if step == 0:
                assert rc == 0 and n > 0 and not calls
                incoming.write(buf.raw[:n])
        assert calls == [(17, name.encode())]
        if case == "ok":
            assert rc == 1 and n > 0
            incoming.write(buf.raw[:n])
            client.do_handshake()
            assert engine.gx_tls_cipher(ptr) == b"PSK-AES128-CBC-SHA256"
        else:
            assert rc == -errno.EPROTO and n == 0
            assert engine.gx_tls_advance(ptr) == -errno.ECANCELED
            assert engine.gx_tls_cipher(ptr) is None
        assert len(calls) == 1
    finally:
        engine.gx_tls_free(ptr)
