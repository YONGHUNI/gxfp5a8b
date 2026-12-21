#include "gx-tls-spi.h"

#include <errno.h>
#include <stdlib.h>
#include <string.h>

enum { RX_MAX = 16384, TX_MAX = 65530, PREFIX = 9 };

static int fail(struct gx_tls *s, int rc)
{
    gx_tls_abort(s);
    return rc;
}

int gx_read_tls_packet(const struct gx_io *io, void *ctx,
                       int (*consume)(void *, const uint8_t *, size_t))
{
    if (!io || !io->xfer || !consume)
        return -EINVAL;
    uint8_t h[4];
    int rc = gx_read_address(io, 0x3b00, h, sizeof h);
    if (rc)
        return rc;
    size_t n = h[1] + 256u * h[2];
    size_t skip = h[0] == 0xb2 ? 9 : 0;
    if ((h[0] != 0xb0 && h[0] != 0xb2) ||
        (uint8_t)(h[0] + h[1] + h[2]) != h[3] || n <= skip)
        return -EPROTO;
    if (n > RX_MAX)
        return -EMSGSIZE;
    size_t padded = n + (n & 1);
    uint8_t *body = malloc(padded);
    if (!body)
        return -ENOMEM;
    rc = gx_read_address(io, skip ? 0x4062 : 0x3b04, body, padded);
    if (!rc)
        rc = consume(ctx, body + skip, n - skip);
    free(body);
    return rc;
}

static int feed_handshake(void *ctx, const uint8_t *data, size_t len)
{
    return gx_tls_feed(ctx, data, len);
}

int gx_tls_receive(struct gx_tls *s, const struct gx_io *io)
{
    if (!s || !io || !io->xfer)
        return -EINVAL;
    int status = gx_tls_status(s);
    if (status)
        return status < 0 ? status : -EALREADY;
    int rc = gx_read_tls_packet(io, s, feed_handshake);
    return rc ? fail(s, rc) : 0;
}

static int send_group(const struct gx_io *io, uint8_t *tx, size_t n)
{
    /* The SPI length is big-endian and includes the padded B0 envelope.
     * The B0 length is little-endian and excludes the padding. */
    size_t padded = 4 + n + (n & 1);
    uint8_t header[PREFIX] = {0xf0, 0x3d, 0, padded >> 8, padded,
                              0xb0, n, n >> 8, 0xb0 + n + (n >> 8)};
    memcpy(tx, header, PREFIX);
    if (n & 1)
        tx[PREFIX + n] = 0;
    return io->xfer(io->ctx, tx, padded + 5, NULL, 0);
}

static int tls_pull(void *ctx, uint8_t *out, size_t capacity)
{
    return gx_tls_pull(ctx, out, capacity);
}

int gx_tls_flush(struct gx_tls *s, const struct gx_io *io, bool batch)
{
    if (!s || !io || !io->xfer)
        return -EINVAL;
    if (gx_tls_status(s) < 0)
        return -ECANCELED;
    int rc = gx_flush_handshake(s, tls_pull, io, batch, false, NULL);
    return rc ? fail(s, rc) : 0;
}

/* A full PSK first flight is ServerHello, optional ServerKeyExchange,
 * ServerHelloDone. A TLS record boundary need not be a message boundary.
 * Only check the envelope here. The TLS engine validates the transcript. */
static bool valid_plain_handshake(const uint8_t *records, size_t used, bool final)
{
    /* Before the final ChangeCipherSpec only NewSessionTicket is optional. */
    enum { HELLO, OPTIONAL_HINT, DONE, TICKET, COMPLETE } phase = final ? TICKET : HELLO;
    uint8_t header[4];
    size_t have = 0, remaining = 0;

    /* Record lengths have already been checked. */
    for (size_t pos = 0; pos < used;) {
        const uint8_t *r = records + pos;
        size_t end = pos + 5 + 256u * r[3] + r[4];
        pos += 5;
        while (pos < end) {
            if (remaining) {
                size_t n = remaining < end - pos ? remaining : end - pos;
                remaining -= n;
                pos += n;
                continue;
            }
            if (phase == COMPLETE)
                return false;
            header[have++] = records[pos++];
            if (have < sizeof header)
                continue;
            have = 0;
            remaining = 65536u * header[1] + 256u * header[2] + header[3];
            if (phase == TICKET && header[0] == 4 && remaining >= 6)
                phase = COMPLETE;
            else if (phase == HELLO && header[0] == 2 && remaining >= 38)
                phase = OPTIONAL_HINT;
            else if (phase == OPTIONAL_HINT && header[0] == 12 && remaining >= 2)
                phase = DONE;
            else if ((phase == OPTIONAL_HINT || phase == DONE) &&
                     header[0] == 14 && remaining == 0)
                phase = COMPLETE;
            else
                return false;
        }
    }
    return phase == COMPLETE && remaining == 0;
}

int gx_flush_handshake(void *ctx, int (*pull)(void *, uint8_t *, size_t),
                       const struct gx_io *io, bool batch, bool final, bool *first_sent)
{
    if (!io || !io->xfer || !pull || !ctx)
        return -EINVAL;
    /* One extra byte detects overflow before the first SPI write. */
    uint8_t *buf = malloc(PREFIX + TX_MAX + 1);
    if (!buf)
        return -ENOMEM;
    uint8_t *records = buf + PREFIX;
    int rc = 0;
    size_t used = 0;
    while (used <= TX_MAX) {
        int got = pull(ctx, records + used, TX_MAX + 1 - used);
        if (got < 0) {
            rc = got;
            goto done;
        }
        if (!got)
            break;
        if ((size_t)got > TX_MAX + 1 - used) {
            rc = -EMSGSIZE;
            goto done;
        }
        used += (size_t)got;
    }
    if (used > TX_MAX) {
        rc = -EMSGSIZE;
        goto done;
    }
    /* A full TLS 1.2 PSK server finishes with ChangeCipherSpec followed
     * by an encrypted handshake record. Authentication stays in the engine. */
    bool changed = false;
    if (first_sent && ((final && !*first_sent) || (!final && *first_sent && used))) {
        rc = -EPROTO;
        goto done;
    }
    if (final && !used) {
        rc = -EPROTO;
        goto done;
    }
    for (size_t pos = 0; pos < used;) {
        const uint8_t *r = records + pos;
        if (used - pos < 5 || (r[0] != 20 && r[0] != 22) ||
            r[1] != 3 || r[2] != 3) {
            rc = -EPROTO;
            goto done;
        }
        size_t len = 5 + 256u * r[3] + r[4];
        if (len == 5 || len > used - pos) {
            rc = -EPROTO;
            goto done;
        }
        if (r[0] == 20) {
            if ((first_sent && final && pos && !valid_plain_handshake(records, pos, true)) ||
                changed || len != 6 || r[5] != 1 || pos + len == used) {
                rc = -EPROTO;
                goto done;
            }
            changed = true;
        }
        pos += len;
    }
    if ((final && !changed) ||
        (first_sent && !final && used &&
         (changed || !valid_plain_handshake(records, used, false)))) {
        rc = -EPROTO;
        goto done;
    }
    for (size_t pos = 0; pos < used;) {
        const uint8_t *r = records + pos;
        size_t len = batch ? used : 5 + 256u * r[3] + r[4];
        /* Reuse consumed bytes for each header. Preserve the next record
         * type when an odd-length record needs a padding byte. */
        uint8_t next = pos + len < used ? records[pos + len] : 0;
        rc = send_group(io, buf + pos, len);
        if (rc)
            break;
        pos += len;
        if (pos < used)
            records[pos] = next;
    }
    if (!rc && first_sent && !final && used)
        *first_sent = true;
done:
    free(buf);
    return rc;
}
