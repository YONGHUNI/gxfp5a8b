#include "gx-session.h"
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <openssl/crypto.h>

struct gx_session {
    struct gx_tls *tls;
    struct gx_capture capture;
    bool ready;
    uint8_t wire[16384];
    size_t used;
};

struct gx_session *gx_session_new(gx_psk_provider provider, void *ctx)
{
    if (!provider)
        return NULL;
    struct gx_session *s = calloc(1, sizeof *s);
    if (!s)
        return NULL;
    s->tls = gx_tls_new_with_provider(provider, ctx);
    if (!s->tls) {
        free(s);
        return NULL;
    }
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
    gx_tls_free(s->tls);
    s->tls = NULL;
}

void gx_session_free(struct gx_session *s)
{
    gx_session_cancel(s);
    free(s);
}

int gx_session_step(struct gx_session *s, const struct gx_io *io, bool batch)
{
    if (!s || !s->tls)
        return -ECANCELED;
    if (s->ready)
        return -EALREADY;
    int rc = gx_tls_receive(s->tls, io);
    if (rc)
        goto stop;
    int state = gx_tls_advance(s->tls);
    if (state < 0) {
        rc = state;
        goto stop;
    }
    rc = gx_tls_flush(s->tls, io, batch);
    if (rc)
        goto stop;
    s->ready = state == 1;
    return state;
stop:
    gx_session_cancel(s);
    return rc;
}

static int require_ready(const struct gx_session *s)
{
    if (!s || !s->tls)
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
            int n = gx_tls_read_record(s->tls, s->wire, need, plain, sizeof plain);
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
