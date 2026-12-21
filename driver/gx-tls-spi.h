#pragma once
#include "gx-transport.h"
#include "gx-tls.h"
#include <stdbool.h>

/* Offline mock transport only. The caller supplies one ready packet per
 * receive, excluding ACKs. Advance TLS separately and flush its entire flight
 * after each advance. No IRQ management, automatic retries or device setup. */
int gx_tls_receive(struct gx_tls *s, const struct gx_io *io);
int gx_tls_flush(struct gx_tls *s, const struct gx_io *io, bool batch);
/* Calls consume synchronously with one unpadded B0/B2 fragment. */
int gx_read_tls_packet(const struct gx_io *io, void *ctx,
                       int (*consume)(void *, const uint8_t *, size_t));

/* Drain and validate a complete server handshake flight before any mock
 * transfer. The caller disposes of the engine on failure. first_sent starts
 * false and becomes true only after all initial writes succeed. NULL is
 * reserved for the standalone OpenSSL transport without session tracking. */
int gx_flush_handshake(void *ctx, int (*pull)(void *, uint8_t *, size_t),
                       const struct gx_io *io, bool batch, bool final, bool *first_sent);
