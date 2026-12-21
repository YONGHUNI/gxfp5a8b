#include "gx-tls.h"

#include <errno.h>
#include <limits.h>
#include <string.h>
#include <openssl/err.h>
#include <openssl/ssl.h>

struct gx_tls {
    SSL *ssl;
    gx_psk_provider provider;
    void *provider_ctx;
    uint8_t fixture_key[32];
    size_t remaining;
};

static size_t fixture_provider(void *ctx, const char *identity,
                               uint8_t *out, size_t capacity)
{
    struct gx_tls *s = ctx;
    if (strcmp(identity, "Client_identity") || capacity < sizeof s->fixture_key)
        return 0;
    memcpy(out, s->fixture_key, sizeof s->fixture_key);
    return sizeof s->fixture_key;
}

static void detach_provider(struct gx_tls *s)
{
    s->provider = NULL;
    s->provider_ctx = NULL;
    OPENSSL_cleanse(s->fixture_key, sizeof s->fixture_key);
}

static unsigned provide_key(SSL *ssl, const char *identity,
                            unsigned char *out, unsigned cap)
{
    struct gx_tls *s = SSL_get_app_data(ssl);
    if (!s || !s->provider || !identity || !out || !cap)
        return 0;
    size_t n = s->provider(s->provider_ctx, identity, out, cap);
    if (!n || n > cap) {
        OPENSSL_cleanse(out, cap);
        return 0;
    }
    return (unsigned)n;
}

void gx_tls_abort(struct gx_tls *s)
{
    if (!s)
        return;
    SSL_free(s->ssl); /* Releases both BIOs, including unsent alerts. */
    s->ssl = NULL;
    detach_provider(s);
}

void gx_tls_free(struct gx_tls *s)
{
    gx_tls_abort(s);
    OPENSSL_free(s);
}

struct gx_tls *gx_tls_new(const uint8_t *key, size_t len)
{
    struct gx_tls *s = NULL;
    if (!key || len != sizeof s->fixture_key)
        return NULL;
    s = gx_tls_new_with_provider(fixture_provider, NULL);
    if (s) {
        memcpy(s->fixture_key, key, len);
        s->provider_ctx = s;
    }
    return s;
}

struct gx_tls *gx_tls_new_with_provider(gx_psk_provider provider, void *opaque)
{
    struct gx_tls *s = NULL;
    if (!provider)
        return NULL;
    SSL_CTX *ctx = SSL_CTX_new(TLS_server_method());
    if (!ctx)
        return NULL;
    if (!SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION) ||
        !SSL_CTX_set_max_proto_version(ctx, TLS1_2_VERSION) ||
        !SSL_CTX_set_cipher_list(ctx, "PSK-AES128-CBC-SHA256"))
        goto done;
    SSL_CTX_set_options(ctx, SSL_OP_NO_RENEGOTIATION);
    SSL_CTX_set_psk_server_callback(ctx, provide_key);
    s = OPENSSL_zalloc(sizeof *s);
    if (!s)
        goto done;
    s->ssl = SSL_new(ctx);
    if (!s->ssl || !SSL_set_app_data(s->ssl, s))
        goto fail;
    BIO *in = BIO_new(BIO_s_mem());
    BIO *out = BIO_new(BIO_s_mem());
    if (!in || !out) {
        BIO_free(in);
        BIO_free(out);
        goto fail;
    }
    SSL_set_bio(s->ssl, in, out);
    SSL_set_accept_state(s->ssl);
    s->provider = provider;
    s->provider_ctx = opaque;
    s->remaining = 65536; /* Cumulative input budget for one test handshake. */
    goto done;
fail:
    gx_tls_free(s);
    s = NULL;
done:
    SSL_CTX_free(ctx);
    return s;
}

int gx_tls_feed(struct gx_tls *s, const uint8_t *data, size_t len)
{
    if (!s || !s->ssl)
        return -ECANCELED;
    if (!len)
        return 0;
    if (!data || SSL_is_init_finished(s->ssl))
        return -EINVAL;
    if (len > s->remaining) {
        gx_tls_abort(s);
        return -EMSGSIZE;
    }
    if (BIO_write(SSL_get_rbio(s->ssl), data, (int)len) != (int)len) {
        gx_tls_abort(s);
        return -EIO;
    }
    s->remaining -= len;
    return 0;
}

int gx_tls_status(const struct gx_tls *s)
{
    if (!s || !s->ssl)
        return -ECANCELED;
    return SSL_is_init_finished(s->ssl) ? 1 : 0;
}

int gx_tls_advance(struct gx_tls *s)
{
    int status = gx_tls_status(s);
    if (status)
        return status;
    ERR_clear_error();
    int rc = SSL_do_handshake(s->ssl);
    /* This profile starts capture only after the server flight. Never
     * publish readiness with unconsumed input that read_record would reject. */
    if (rc == 1 && !BIO_ctrl_pending(SSL_get_rbio(s->ssl)) && !SSL_has_pending(s->ssl)) {
        detach_provider(s);
        return 1;
    }
    if (rc != 1 && SSL_get_error(s->ssl, rc) == SSL_ERROR_WANT_READ)
        return 0;
    gx_tls_abort(s);
    ERR_clear_error();
    return -EPROTO;
}

int gx_tls_pull(struct gx_tls *s, uint8_t *out, size_t cap)
{
    if (!s || !s->ssl)
        return 0;
    if (!out || !cap || cap > INT_MAX)
        return -EINVAL;
    BIO *bio = SSL_get_wbio(s->ssl);
    if (!BIO_ctrl_pending(bio))
        return 0;
    int n = BIO_read(bio, out, (int)cap);
    if (n > 0)
        return n;
    gx_tls_abort(s);
    return -EIO;
}

const char *gx_tls_cipher(const struct gx_tls *s)
{
    return s && s->ssl && SSL_is_init_finished(s->ssl)
        ? SSL_get_cipher_name(s->ssl) : NULL;
}

int gx_tls_read_record(struct gx_tls *s, const uint8_t *wire, size_t len,
                       uint8_t *out, size_t capacity)
{
    if (gx_tls_status(s) != 1)
        return -EACCES;
    if (!wire || !out || !capacity)
        return -EINVAL;
    BIO *input = SSL_get_rbio(s->ssl);
    if (len < 5 || len > 16384 || wire[0] != 23 ||
        len != 5 + 256u * wire[3] + wire[4] ||
        BIO_ctrl_pending(input) || BIO_ctrl_pending(SSL_get_wbio(s->ssl)) ||
        BIO_write(input, wire, (int)len) != (int)len)
        goto fail;
    size_t n = 0;
    ERR_clear_error();
    if (SSL_read_ex(s->ssl, out, capacity, &n) == 1 && n &&
        !SSL_pending(s->ssl) && !BIO_ctrl_pending(input))
        return (int)n;
fail:
    OPENSSL_cleanse(out, capacity);
    gx_tls_abort(s);
    ERR_clear_error();
    return -EPROTO;
}
