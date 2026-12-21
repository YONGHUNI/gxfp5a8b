import ssl

import pytest



TEST_PSK = bytes(range(32))


def make_client(*, identity="Client_identity", psk=TEST_PSK):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2

    ctx.set_ciphers(
        "PSK-AES128-CBC-SHA256"
    )

    ctx.set_psk_client_callback(
        lambda hint: (identity, psk)
    )

    incoming = ssl.MemoryBIO()
    outgoing = ssl.MemoryBIO()

    client = ctx.wrap_bio(
        incoming, outgoing, server_side=False
    )

    return client, incoming, outgoing


@pytest.mark.parametrize("chunk_size", [1, 7, 4096])
def test_tls_handshake_with_fragmented_input(chunk_size, tls_server):
    server = tls_server(TEST_PSK)
    client, client_in, client_out = make_client()

    client_done = False

    for _ in range(100):
        if not client_done:
            try:
                client.do_handshake()
                client_done = True
            except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
                pass

        data = client_out.read()

        for pos in range(0, len(data), chunk_size):
            server.feed(data[pos:pos + chunk_size])
            server.advance()

        server.advance()

        response = server.pull()
        if response:
            client_in.write(response)

        if client_done and server.handshake_complete:
            break
    else:
        pytest.fail("TLS handshake did not complete")

    assert client.version() == "TLSv1.2"
    assert server.handshake_complete
    assert server.cipher() == "PSK-AES128-CBC-SHA256"


def test_invalid_psk_length(tls_server):
    with pytest.raises(ValueError):
        tls_server(b"invalid")


def assert_aborted(server):
    assert not server.handshake_complete
    assert server.cipher() is None
    assert server.pull() == b""
    with pytest.raises(RuntimeError, match="aborted"):
        server.advance()
    with pytest.raises(RuntimeError, match="aborted"):
        server.feed(b"data")


def test_abort_with_pending_server_flight(tls_server):
    server = tls_server(TEST_PSK)
    client, _, outgoing = make_client()
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    server.feed(outgoing.read())
    assert not server.advance()
    server.abort()
    server.abort()
    assert_aborted(server)


def test_fatal_handshake_error_aborts_session(tls_server):
    server = tls_server(TEST_PSK)
    server.feed(b"invalid TLS record")
    with pytest.raises(ssl.SSLError):
        server.advance()
    assert_aborted(server)


@pytest.mark.parametrize("identity,psk", [
    ("synthetic-unknown", TEST_PSK),
    ("Client_identity", bytes(reversed(TEST_PSK))),
], ids=["unknown-identity", "different-key"])
def test_server_hello_does_not_prove_authentication(identity, psk, tls_server):
    server = tls_server(TEST_PSK)
    client, incoming, outgoing = make_client(identity=identity, psk=psk)
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    server.feed(outgoing.read())
    assert not server.advance()
    first_flight = server.pull()
    assert first_flight[0] == 22 and first_flight[5] == 2  # ServerHello

    incoming.write(first_flight)
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    server.feed(outgoing.read())
    with pytest.raises(ssl.SSLError):
        server.advance()
    assert_aborted(server)


def test_c_cumulative_limit(tls_lib):
    import ctypes
    import errno

    lib = tls_lib
    ptr = lib.gx_tls_new(TEST_PSK, len(TEST_PSK))
    assert ptr
    try:
        for _ in range(2):
            assert lib.gx_tls_feed(ptr, bytes(32768), 32768) == 0
        assert lib.gx_tls_feed(ptr, b"x", 1) == -errno.EMSGSIZE
        assert lib.gx_tls_advance(ptr) == -errno.ECANCELED
        assert lib.gx_tls_cipher(ptr) is None
        assert lib.gx_tls_pull(ptr, ctypes.create_string_buffer(1), 1) == 0
    finally:
        lib.gx_tls_free(ptr)


def test_interleaved_sessions_keep_separate_keys(tls_server):
    keys = [TEST_PSK, bytes(reversed(TEST_PSK))]
    pairs = [(tls_server(key), make_client(psk=key)) for key in keys]
    done = [False, False]
    for _ in range(16):
        for i, (server, (client, incoming, outgoing)) in enumerate(pairs):
            if done[i]:
                continue
            try:
                client.do_handshake()
                done[i] = True
            except ssl.SSLWantReadError:
                pass
            if data := outgoing.read():
                server.feed(data)
            server.advance()
            if response := server.pull():
                incoming.write(response)
        if all(done):
            break
    assert all(done)
    assert all(server.handshake_complete for server, _ in pairs)
    pairs[0][0].abort()
    assert_aborted(pairs[0][0])
    assert pairs[1][0].cipher() == "PSK-AES128-CBC-SHA256"


@pytest.mark.parametrize("extra", [b"\x17", bytes.fromhex("170303000100")],
                         ids=["partial-header", "unexpected-record"])
def test_extra_after_finished_aborts_before_final_output(tls_server, extra):
    server = tls_server(TEST_PSK)
    client, incoming, outgoing = make_client()
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    server.feed(outgoing.read())
    assert not server.advance()
    incoming.write(server.pull())
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    server.feed(outgoing.read() + extra)
    with pytest.raises(ssl.SSLError):
        server.advance()
    assert_aborted(server)
