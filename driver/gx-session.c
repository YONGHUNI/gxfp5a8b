#include "gx-session.h"
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <openssl/crypto.h>

struct gx_session {
    struct gx_session_engine engine;
    void *ctx;
    size_t remaining;
    struct gx_capture capture;
    bool first_sent;
    bool ready;
    uint8_t wire[16384];
    size_t used;
};

struct gx_session *gx_session_new_engine(const struct gx_session_engine *engine, void *ctx)
{
    if (!ctx || !engine || !engine->handshake || !engine->pull ||
        !engine->read || !engine->destroy)
        return NULL;
    struct gx_session *s = calloc(1, sizeof *s);
    if (s) {
        s->engine = *engine;
        s->ctx = ctx;
        s->remaining = 65536;
    }
    return s;
}

static int tls_handshake(void *ctx, const uint8_t *data, size_t len)
{
    int rc = gx_tls_feed(ctx, data, len);
    return rc ? rc : gx_tls_advance(ctx);
}

static int tls_pull(void *ctx, uint8_t *out, size_t capacity)
{
    return gx_tls_pull(ctx, out, capacity);
}

static int tls_read(void *ctx, const uint8_t *record, size_t len,
                    uint8_t *out, size_t capacity)
{
    return gx_tls_read_record(ctx, record, len, out, capacity);
}

static void tls_destroy(void *ctx)
{
    gx_tls_free(ctx);
}

struct gx_session *gx_session_new(gx_psk_provider provider, void *ctx)
{
    static const struct gx_session_engine openssl = {
        .handshake = tls_handshake, .pull = tls_pull,
        .read = tls_read, .destroy = tls_destroy,
    };
    struct gx_tls *tls = gx_tls_new_with_provider(provider, ctx);
    if (!tls)
        return NULL;
    struct gx_session *s = gx_session_new_engine(&openssl, tls);
    if (!s)
        gx_tls_free(tls);
    return s;
}

void gx_session_cancel(struct gx_session *s)
{
    if (!s)
        return;
    s->ready = false;
    OPENSSL_cleanse(s->wire, sizeof s->wire);
    s->used = 0;
    gx_capture_cancel(&s->capture);
    if (s->ctx) {
        void *ctx = s->ctx;
        s->ctx = NULL;
        s->engine.destroy(ctx);
    }
}

void gx_session_free(struct gx_session *s)
{
    gx_session_cancel(s);
    free(s);
}

struct step_input {
    struct gx_session *session;
    bool authenticated;
};

static int handshake(void *opaque, const uint8_t *data, size_t len)
{
    struct step_input *step = opaque;
    struct gx_session *s = step->session;
    if (len > s->remaining)
        return -EMSGSIZE;
    s->remaining -= len;
    int state = s->engine.handshake(s->ctx, data, len);
    step->authenticated = state == 1;
    return state < 0 ? state : state > 1 ? -EPROTO : 0;
}

int gx_session_step(struct gx_session *s, const struct gx_io *io, bool batch)
{
    if (!s || !s->ctx)
        return -ECANCELED;
    if (s->ready)
        return -EALREADY;
    struct step_input step = { .session = s };
    int rc = gx_read_tls_packet(io, &step, handshake);
    if (rc)
        goto stop;
    rc = gx_flush_handshake(s->ctx, s->engine.pull, io, batch,
                            step.authenticated, &s->first_sent);
    if (rc)
        goto stop;
    s->ready = step.authenticated;
    return s->ready;
stop:
    gx_session_cancel(s);
    return rc < 0 ? rc : -EIO;
}

static int require_ready(const struct gx_session *s)
{
    if (!s || !s->ctx)
        return -ECANCELED;
    return s->ready ? 0 : -EACCES;
}

int gx_session_down(struct gx_session *s, enum gx_layout layout)
{
    int rc = require_ready(s);
    return rc ? rc : gx_finger_down(&s->capture, layout);
}

static int records(void *ctx, const uint8_t *data, size_t len)
{
    struct gx_session *s = ctx;
    while (len) {
        size_t need = s->used < 5 ? 5 : 5 + 256u * s->wire[3] + s->wire[4];
        size_t take = need - s->used;
        if (take > len)
            take = len;
        memcpy(s->wire + s->used, data, take);
        s->used += take;
        data += take;
        len -= take;
        if (s->used < need)
            break;
        if (need == 5) {
            /* Validate before waiting for a body in another SPI packet. */
            size_t body = 256u * s->wire[3] + s->wire[4];
            if (!body || body > sizeof s->wire - 5)
                return -EMSGSIZE;
            if (s->wire[0] != 23)
                return -EPROTO;
        } else {
            uint8_t plain[sizeof s->capture.frame];
            size_t limit = gx_frame_size(s->capture.layout);
            int n = s->engine.read(s->ctx, s->wire, need, plain, limit);
            if (n == 0 || n > (int)limit)
                n = -EPROTO;
            int rc = n < 0 ? n : gx_capture_feed(&s->capture, plain, (size_t)n);
            OPENSSL_cleanse(plain, sizeof plain);
            s->used = 0;
            if (rc)
                return rc;
        }
    }
    return 0;
}

int gx_session_receive(struct gx_session *s, const struct gx_io *io)
{
    int rc = require_ready(s);
    if (rc)
        return rc;
    if (s->capture.phase != GX_RECEIVING)
        return -EPROTO;
    rc = gx_read_tls_packet(io, s, records);
    if (rc)
        gx_session_cancel(s);
    return rc;
}

int gx_session_finish(struct gx_session *s, uint16_t *out, size_t capacity)
{
    int rc = require_ready(s);
    if (rc)
        return rc;
    if (s->used) {
        gx_session_cancel(s);
        return -EMSGSIZE;
    }
    return gx_capture_finish(&s->capture, out, capacity);
}

int gx_session_up(struct gx_session *s)
{
    int rc = require_ready(s);
    if (rc)
        return rc;
    if (s->capture.phase == GX_RECEIVING) {
        gx_session_cancel(s);
        return -ECANCELED;
    }
    return gx_finger_up(&s->capture);
}

int gx_session_gram_window(struct gx_session *s, const uint8_t header[4],
                           const uint8_t *window, size_t len)
{
    enum { BODY = 14334, RECORD = BODY - 9, CIPHER = RECORD - 5 };
    int rc = require_ready(s);
    if (rc)
        return rc;
    if (!header || !window)
        return -EINVAL;
    if (s->capture.layout != GX_SPI_GRAM || s->capture.phase != GX_RECEIVING)
        return -EPROTO;
    rc = -EPROTO;
    if (s->used || s->capture.used || header[0] != 0xb2 ||
        header[1] + 256u * header[2] != BODY ||
        (uint8_t)(header[0] + header[1] + header[2]) != header[3])
        goto fail;
    if (len < 4 + BODY || len > 4 + BODY + 4096) {
        rc = -EMSGSIZE;
        goto fail;
    }
    /* A second read can place the record later than the logical prefix.
     * Never try multiple candidates against a stateful TLS engine. */
    const uint8_t *record = NULL;
    for (size_t i = 4; i <= len - RECORD; i++) {
        const uint8_t *p = window + i;
        if (p[0] != 23 || p[1] != 3 || p[2] != 3 ||
            256u * p[3] + p[4] != CIPHER)
            continue;
        if (record)
            goto fail;
        record = p;
    }
    if (!record)
        goto fail;
    rc = records(s, record, RECORD);
    if (!rc && s->capture.used == GX_GRAM_FRAME)
        return 0;
fail:
    gx_session_cancel(s);
    return rc ? rc : -EMSGSIZE;
}
