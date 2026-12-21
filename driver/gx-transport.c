#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE
#endif
#include "gx-transport.h"

#include <errno.h>
#include <string.h>

#define SECOND_NS UINT64_C(1000000000)

static uint8_t
sum8(const uint8_t *data, size_t n)
{
    uint8_t sum = 0;
    while (n--)
        sum += *data++;
    return sum;
}

static int
read_frame(const struct gx_io *io, uint8_t cmd, uint8_t *payload, size_t size)
{
    uint8_t h[4], body[64];
    int rc = gx_read_address(io, 0x3b00, h, sizeof h);
    if (rc)
        return rc;
    size_t n = h[1] | (h[2] << 8);
    if (h[0] != 0xa0 || sum8(h, 3) != h[3] || n < 4 ||
        n > sizeof body || n - 4 != size)
        return -EPROTO;
    rc = gx_read_address(io, 0x3b04, body, n + (n & 1));
    if (!rc && (body[0] != cmd || body[1] != n - 3 || body[2] ||
                sum8(body, n) != 0xaa))
        rc = -EPROTO;
    /* A NULL destination requests validation only, including for OTP. */
    if (!rc && payload)
        memcpy(payload, body + 3, size);
    explicit_bzero(body, sizeof body);
    return rc;
}

static int
fresh_edge(const struct gx_io *io, uint64_t earliest, uint64_t timeout,
           uint64_t *stamp)
{
    uint64_t deadline = io->now_ns(io->ctx) + timeout;
    while (io->now_ns(io->ctx) < deadline) {
        int rc = io->edge(io->ctx, deadline, stamp);
        if (rc)
            return rc;
        if (*stamp >= deadline)
            return -ETIMEDOUT;
        if (*stamp >= earliest)
            return 0;
    }
    return -ETIMEDOUT;
}

/* Short A0 commands used for identification only. */
static int
exchange(const struct gx_io *io, uint8_t cmd, const uint8_t *args, size_t count,
         uint8_t *reply, size_t size)
{
    uint8_t tx[19] = {0xf0, 0x3d, 0x00, 0, 0, 0xa0};
    uint8_t ack[2];
    uint64_t stamp;
    if (count > 5)
        return -EINVAL;
    tx[4] = 8 + count + (count & 1);
    tx[6] = count + 4;
    tx[8] = sum8(tx + 5, 3);
    tx[9] = cmd;
    tx[10] = count + 1;
    memcpy(tx + 12, args, count);
    tx[12 + count] = 0xaa - sum8(tx + 9, count + 3);

    uint64_t start = io->now_ns(io->ctx);
    int rc = io->xfer(io->ctx, tx, 5 + tx[4], NULL, 0);
    if (rc)
        return rc;
    rc = fresh_edge(io, start, SECOND_NS, &stamp);
    if (rc)
        return rc;
    rc = read_frame(io, 0xb0, ack, sizeof ack);
    if (rc)
        return rc;
    if (ack[0] != cmd || !(ack[1] & 1))
        return -EPROTO;
    rc = fresh_edge(io, stamp + 1, 2 * SECOND_NS, &stamp);
    if (rc)
        return rc;
    return read_frame(io, cmd, reply, size);
}

static int
wake(const struct gx_io *io)
{
    const uint8_t command = 0xe5;
    int rc = io->xfer(io->ctx, &command, 1, NULL, 0);
    return rc ? rc : io->delay_ms(io->ctx, 75);
}

int
gx_check_firmware(const struct gx_io *io)
{
    const uint8_t args[] = {0, 0};
    static const uint8_t expected[] = "GF3268_GM168SEC_APP_20011";
    uint8_t version[sizeof expected];
    int rc = wake(io);
    if (rc)
        return rc;
    rc = exchange(io, 0xa8, args, sizeof args, version, sizeof version);
    if (rc)
        return rc;
    return memcmp(version, expected, sizeof expected) ? -ENODEV : 0;
}

int
gx_check_chip(const struct gx_io *io)
{
    const uint8_t reset[] = {5, 0x14}, reg[] = {0, 0, 0, 4, 0};
    uint8_t reply[4];
    int rc = gx_check_firmware(io);
    if (rc)
        return rc;
    rc = gx_read_address(io, 0x00a8, reply, 2);
    if (rc)
        return rc;
    if (memcmp(reply, "\x00\xa1", 2))
        return -ENODEV;
    rc = exchange(io, 0xa2, reset, sizeof reset, reply, 3);
    if (rc)
        return rc;
    if (memcmp(reply, "\x01\x00\x04", 3))
        return -EPROTO;
    rc = exchange(io, 0x82, reg, sizeof reg, reply, 4);
    if (rc)
        return rc;
    return memcmp(reply, "\x0c\xa1\x00\x22", 4) ? -ENODEV : 0;
}

int
gx_check_otp_metadata(const struct gx_io *io)
{
    const uint8_t args[] = {0, 0};
    int rc = gx_check_chip(io);
    if (rc)
        return rc;
    rc = wake(io);
    if (rc)
        return rc;
    return exchange(io, 0xa6, args, sizeof args, NULL, 32);
}
