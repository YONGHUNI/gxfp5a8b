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

/* Trusted in-process TLS engine for offline interoperability tests.
 * No SPI handle or key material crosses this interface. The engine owns
 * peer authentication and record integrity. It must never retain buffers.
 * handshake: consume a fragment, return 0 (waiting), 1 (authenticated)
 * or negative errno. pull: drain TLS flight, return bytes or 0 when empty.
 * read: verify one complete application record and return plaintext length.
 * Both output callbacks must respect capacity and return negative errno on
 * error. The table is copied. On success the session owns ctx and calls
 * destroy exactly once. On construction failure ctx remains caller-owned. */
struct gx_session_engine {
    int (*handshake)(void *ctx, const uint8_t *data, size_t len);
    int (*pull)(void *ctx, uint8_t *out, size_t capacity);
    int (*read)(void *ctx, const uint8_t *record, size_t len,
                uint8_t *out, size_t capacity);
    void (*destroy)(void *ctx);
};
struct gx_session *gx_session_new_engine(const struct gx_session_engine *engine, void *ctx);

/* Offline Gram input, after gx_session_down(GX_SPI_GRAM). The polled B2
 * header and the separate full mailbox read both start at address 0x3b00.
 * The caller supplies snapshots. No device access or retries. */
int gx_session_gram_window(struct gx_session *s, const uint8_t header[4],
                           const uint8_t *window, size_t len);
