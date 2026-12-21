#include "gx-hello.h"

#include <errno.h>
#include <stdlib.h>
#include <string.h>

enum { MAX_HELLO = 16384, MAX_WIRE = 2 * MAX_HELLO };

static unsigned be16(const uint8_t *p)
{
    return ((unsigned)p[0] << 8) | p[1];
}

static int summarize(const uint8_t *p, size_t n, struct gx_hello *out)
{
    /* Version, random, session ID length. */
    if (n < 35 || p[34] > 32)
        return -EPROTO;
    size_t pos = 35 + p[34];
    if (pos + 2 > n)
        return -EPROTO;
    size_t len = be16(p + pos);
    pos += 2;
    if (!len || len % 2 || pos + len >= n)
        return -EPROTO;
    struct gx_hello result = { be16(p), len / 2, 0 };
    for (size_t end = pos + len; pos < end; pos += 2)
        if (be16(p + pos) == 0x00ae)
            result.offers_psk_aes128_cbc_sha256 = 1;

    size_t compression = p[pos++];
    if (!compression || compression > n - pos)
        return -EPROTO;
    pos += compression;
    if (pos != n && (n - pos < 2 || be16(p + pos) != n - pos - 2))
        return -EPROTO;
    *out = result;
    return 0;
}

static int inspect(const struct gx_packet *packets, size_t count,
                   uint8_t *buf, struct gx_hello *out)
{
    /* Compact record bodies in place, retaining a partial record at the tail. */
    size_t budget = MAX_WIRE, used = 0, msg = 0;
    for (size_t i = 0; i < count; i++) {
        const uint8_t *p = packets[i].data;
        size_t n = packets[i].len;
        if (n > budget)
            return -EMSGSIZE;
        budget -= n;
        if (!p || n < 4 || (p[0] != 0xb0 && p[0] != 0xb2) ||
            p[3] != (uint8_t)(p[0] + p[1] + p[2]) ||
            n - 4 != p[1] + 256u * p[2])
            return -EPROTO;
        size_t offset = p[0] == 0xb2 ? 13 : 4;
        if (n <= offset)
            return -EPROTO;
        memcpy(buf + used, p + offset, n - offset);
        used += n - offset;
        size_t read_pos = msg;
        while (used - read_pos >= 5) {
            const uint8_t *r = buf + read_pos;
            size_t len = be16(r + 3);
            if (r[0] != 22 || r[1] != 3 || r[2] > 4 || !len)
                return -EPROTO;
            if (len > MAX_HELLO)
                return -EMSGSIZE;
            if (used - read_pos < 5 + len)
                break;
            memmove(buf + msg, r + 5, len);
            msg += len;
            read_pos += 5 + len;
            if (buf[0] != 1)
                return -EPROTO;
            if (msg >= 4) {
                size_t body = 65536u * buf[1] + be16(buf + 2);
                if (body > MAX_HELLO)
                    return -EMSGSIZE;
                if (msg >= 4 + body)
                    return summarize(buf + 4, body, out);
            }
        }
        if (read_pos != msg) {
            memmove(buf + msg, buf + read_pos, used - read_pos);
            used = msg + (used - read_pos);
        }
    }
    return -EAGAIN;
}

int gx_inspect_hello(const struct gx_packet *packets, size_t count,
                     struct gx_hello *out)
{
    if (!out)
        return -EINVAL;
    *out = (struct gx_hello){0};
    if (!packets && count)
        return -EINVAL;
    uint8_t *buf = malloc(MAX_WIRE);
    if (!buf)
        return -ENOMEM;
    int rc = inspect(packets, count, buf, out);
    free(buf);
    return rc;
}
