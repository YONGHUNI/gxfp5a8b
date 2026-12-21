#include "gx-tls.h"

#include <errno.h>
#include <limits.h>
#include <string.h>
#include <openssl/err.h>
#include <openssl/ssl.h>

struct gx_tls {
    SSL *ssl;
    uint8_t key[32];
    size_t remaining;
};

static unsigned provide_key(SSL *ssl, const char *identity,
                            unsigned char *out, unsigned cap)
{
    struct gx_tls *s = SSL_get_app_data(ssl);
    if (!s || !identity || strcmp(identity, "Client_identity") ||
        cap < sizeof s->key)
        return 0;
    memcpy(out, s->key, sizeof s->key);
    return sizeof s->key;
}

void gx_tls_abort(struct gx_tls *s)
{
    if (!s)
        return;
    SSL_free(s->ssl); /* Releases both BIOs, including unsent alerts. */
    s->ssl = NULL;
    OPENSSL_cleanse(s->key, sizeof s->key);
}

void gx_tls_free(struct gx_tls *s)
{
    gx_tls_abort(s);
    OPENSSL_free(s);
}

struct gx_tls *gx_tls_new(const uint8_t *key, size_t len)
{
    struct gx_tls *s = NULL;
    if (!key || len != sizeof s->key)
        return NULL;
    SSL_CTX *ctx = SSL_CTX_new(TLS_server_method());
    if (!ctx)
        return NULL;
    if (!SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION) ||
        !SSL_CTX_set_max_proto_version(ctx, TLS1_2_VERSION) ||
        !SSL_CTX_set_cipher_list(ctx, "PSK-AES128-CBC-SHA256"))
        goto done;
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
    memcpy(s->key, key, len);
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
    if (rc == 1) {
        OPENSSL_cleanse(s->key, sizeof s->key);
        return 1;
    }
    if (SSL_get_error(s->ssl, rc) == SSL_ERROR_WANT_READ)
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
