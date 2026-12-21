#pragma once
#include "gx-capture.h"
#include "gx-tls-spi.h"

/* Single-owner offline harness. Synthetic images arrive in TLS records.
 * The mock client supplies explicit contact and image boundaries.
 * Keep the provider context alive until the handshake completes or stops.
 * Cancel between calls, never from an I/O or provider callback. */
struct gx_session;
struct gx_session *gx_session_new(gx_psk_provider provider, void *ctx);
void gx_session_cancel(struct gx_session *s);
void gx_session_free(struct gx_session *s);

/* Process one ready B0/B2 packet. Return 1 only after local authentication
 * and successful output transfer, 0 for more input or negative errno. */
int gx_session_step(struct gx_session *s, const struct gx_io *io, bool batch);
int gx_session_down(struct gx_session *s, enum gx_layout layout);
int gx_session_receive(struct gx_session *s, const struct gx_io *io);
int gx_session_finish(struct gx_session *s, uint16_t *out, size_t capacity);
int gx_session_up(struct gx_session *s);
