#pragma once
#include <stddef.h>
#include <stdint.h>

/* Offline TLS 1.2 test profile only. No device integration or application I/O.
 * Client_identity and the 32-byte key length are synthetic fixture settings.
 * A single caller owns the session and must free it even after failure. */
struct gx_tls;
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
