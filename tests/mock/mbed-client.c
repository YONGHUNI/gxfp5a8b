/* Single-use synthetic peer. All records stay in memory. */
#include <string.h>
#include <mbedtls/ssl.h>
#include <stdlib.h>
#include <sys/random.h>

struct peer {
    mbedtls_ssl_config config;
    mbedtls_ssl_context ssl;
    const unsigned char *in;
    unsigned char *out;
    size_t remaining, used, capacity;
};

static int random_bytes(void *unused, unsigned char *out, size_t n)
{
    (void)unused;
    return getrandom(out, n, 0) == (ssize_t)n ? 0 : -1;
}

void peer_free(struct peer *p)
{
    mbedtls_ssl_free(&p->ssl);
    mbedtls_ssl_config_free(&p->config);
    free(p);
}

static int emit(void *ctx, const unsigned char *src, size_t n)
{
    struct peer *p = ctx;
    if (n > p->capacity - p->used)
        return MBEDTLS_ERR_SSL_BUFFER_TOO_SMALL;
    memcpy(p->out + p->used, src, n);
    p->used += n;
    return (int)n;
}

static int consume(void *ctx, unsigned char *dst, size_t n)
{
    struct peer *p = ctx;
    if (!p->remaining)
        return MBEDTLS_ERR_SSL_WANT_READ;
    if (n > p->remaining)
        n = p->remaining;
    memcpy(dst, p->in, n);
    p->in += n;
    p->remaining -= n;
    return (int)n;
}

struct peer *peer_new(void)
{
    static const unsigned char key[16] = {1};
    static const unsigned char name[] = "mock";
    struct peer *p = calloc(1, sizeof *p);
    if (!p)
        return NULL;
    mbedtls_ssl_config_init(&p->config);
    mbedtls_ssl_init(&p->ssl);
    if (mbedtls_ssl_config_defaults(&p->config, MBEDTLS_SSL_IS_CLIENT,
                                    MBEDTLS_SSL_TRANSPORT_STREAM, MBEDTLS_SSL_PRESET_DEFAULT))
        goto fail;
    mbedtls_ssl_conf_rng(&p->config, random_bytes, NULL);
    if (mbedtls_ssl_conf_psk(&p->config, key, sizeof key, name, sizeof name - 1) ||
        mbedtls_ssl_setup(&p->ssl, &p->config))
        goto fail;
    mbedtls_ssl_set_bio(&p->ssl, p, emit, consume, NULL);
    return p;
fail:
    peer_free(p);
    return NULL;
}

int peer_step(struct peer *p, const unsigned char *in, size_t n,
              unsigned char *out, size_t capacity)
{
    p->in = in;
    p->remaining = n;
    p->out = out;
    p->capacity = capacity;
    p->used = 0;
    int rc = mbedtls_ssl_handshake(&p->ssl);
    p->in = NULL;
    p->out = NULL;
    if (p->remaining)
        return -1;
    if (rc == MBEDTLS_ERR_SSL_WANT_READ && p->used)
        return (int)p->used;
    return rc == 0 && p->used ? -1 : rc;
}

/* Keep the legacy comparison frames split over multiple TLS records. */
int peer_write(struct peer *p, const unsigned char *plain, size_t len,
               unsigned char *out, size_t capacity, size_t chunk)
{
    p->out = out;
    p->capacity = capacity;
    p->used = 0;
    if (!chunk)
        chunk = len;
    while (len) {
        int n = mbedtls_ssl_write(&p->ssl, plain, len < chunk ? len : chunk);
        if (n <= 0 || (size_t)n > len) {
            p->out = NULL;
            return -1;
        }
        plain += n;
        len -= n;
    }
    p->out = NULL;
    return (int)p->used;
}
