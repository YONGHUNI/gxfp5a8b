#pragma once

#include <stddef.h>
#include <stdint.h>

/* One transaction per xfer. Keep CS asserted between TX and RX.
 * Return 0 only for exact transfers, negative errno otherwise.
 * edge waits for a rising event on the configured input, using an absolute
 * monotonic deadline. All callbacks run in the caller's worker context. */
struct gx_io {
    void *ctx;
    int (*xfer)(void *, const uint8_t *, size_t, uint8_t *, size_t);
    uint64_t (*now_ns)(void *);
    int (*edge)(void *, uint64_t deadline_ns, uint64_t *timestamp_ns);
    int (*delay_ms)(void *, unsigned);
};

/* The caller owns the IRQ source. No automatic retries or TLS negotiation. */
int gx_check_firmware(const struct gx_io *io);
int gx_check_chip(const struct gx_io *io);

/* Includes chip identification and one MCU reset. No OTP bytes returned. */
int gx_check_otp_metadata(const struct gx_io *io);

static inline int
gx_read_address(const struct gx_io *io, uint16_t address, uint8_t *data, size_t n)
{
    const uint8_t select[] = {0xf0, address >> 8, address & 0xff};
    const uint8_t read = 0xf1;
    int rc = io->xfer(io->ctx, select, sizeof select, NULL, 0);
    if (rc)
        return rc;
    return io->xfer(io->ctx, &read, 1, data, n);
}
