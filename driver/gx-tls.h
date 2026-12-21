#pragma once
#include <stddef.h>
#include <stdint.h>

/* Offline TLS 1.2 test profile only. No device integration.
 * A single caller owns the session and must free it even after failure. */
struct gx_tls;
/* The provider must validate identity, write at most capacity bytes and
 * return the exact length or zero to reject. The context is borrowed until
 * handshake completion or abort. No fallback provider is consulted. */
typedef size_t (*gx_psk_provider)(void *ctx, const char *identity,
                                  uint8_t *out, size_t capacity);
struct gx_tls *gx_tls_new_with_provider(gx_psk_provider provider, void *ctx);

/* Compatibility fixture only: Client_identity and a 32-byte synthetic key. */
struct gx_tls *gx_tls_new(const uint8_t *key, size_t len);
void gx_tls_abort(struct gx_tls *s);
void gx_tls_free(struct gx_tls *s);
int gx_tls_feed(struct gx_tls *s, const uint8_t *data, size_t len);
/* 1 authenticated, 0 waiting for input, negative errno on failure. */
int gx_tls_status(const struct gx_tls *s);
int gx_tls_advance(struct gx_tls *s);
/* Returns bytes drained, zero when empty, or negative errno. */
int gx_tls_pull(struct gx_tls *s, uint8_t *out, size_t cap);
const char *gx_tls_cipher(const struct gx_tls *s);

/* Offline fixture: exactly one complete application record per call.
 * Returns authenticated bytes or a negative errno. */
int gx_tls_read_record(struct gx_tls *s, const uint8_t *wire, size_t len,
                       uint8_t *out, size_t capacity);
