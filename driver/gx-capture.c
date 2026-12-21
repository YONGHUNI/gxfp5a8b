#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE
#endif
#include "gx-capture.h"
#include <errno.h>
#include <string.h>

static size_t frame_size(enum gx_layout layout)
{
    return GX_PAYLOAD + (layout == GX_USB_GM168 ? 4 : 13);
}

void gx_capture_cancel(struct gx_capture *c)
{
    if (c)
        explicit_bzero(c, sizeof *c);
}

int gx_finger_down(struct gx_capture *c, enum gx_layout layout)
{
    if (!c || (layout != GX_USB_GM168 && layout != GX_SPI_ST411))
        return -EINVAL;
    if (c->phase != GX_IDLE)
        return -EBUSY;
    c->layout = layout;
    c->phase = GX_RECEIVING;
    return 0;
}

static int discard(struct gx_capture *c, int rc)
{
    explicit_bzero(c->frame, sizeof c->frame);
    c->used = 0;
    c->phase = GX_WAIT_UP;
    return rc;
}

int gx_capture_feed(struct gx_capture *c, const uint8_t *data, size_t size)
{
    if (!c || !data || !size)
        return -EINVAL;
    if (c->phase != GX_RECEIVING)
        return -EPROTO;
    size_t limit = frame_size(c->layout);
    if (c->used > limit || size > limit - c->used)
        return discard(c, -EMSGSIZE);
    memcpy(c->frame + c->used, data, size);
    c->used += size;
    return 0;
}

int gx_capture_finish(struct gx_capture *c, uint16_t *pixels, size_t capacity)
{
    if (!c || !pixels)
        return -EINVAL;
    if (c->phase != GX_RECEIVING)
        return -EPROTO;
    if (capacity < GX_PIXELS)
        return discard(c, -ENOSPC);
    if (c->used != frame_size(c->layout))
        return discard(c, -EMSGSIZE);

    const int usb = c->layout == GX_USB_GM168;
    const uint8_t *base = c->frame + (usb ? 0 : 8);
    /* Check all 36 padding bytes per row before publishing any pixels. */
    for (size_t row = 0; row < 80; row++)
        for (size_t i = 96; i < 132; i++)
            if (base[row * 132 + i])
                return discard(c, -EPROTO);

    for (size_t row = 0; row < 80; row++) {
        for (size_t col = 0; col < 64; col += 4) {
            const uint8_t *p = base + row * 132 + col / 4 * 6;
            size_t pos = usb ? col * 80 + row : row * 64 + col;
            size_t step = usb ? 80 : 1;
            pixels[pos] = p[1] + 256 * (p[0] & 15);
            pixels[pos + step] = 16 * p[3] + (p[0] >> 4);
            pixels[pos + 2 * step] = p[2] + 256 * (p[5] & 15);
            pixels[pos + 3 * step] = 16 * p[4] + (p[5] >> 4);
        }
    }
    return discard(c, 0);
}

int gx_finger_up(struct gx_capture *c)
{
    if (!c || c->phase == GX_IDLE)
        return -EINVAL;
    int rc = c->phase == GX_RECEIVING ? -ECANCELED : 0;
    gx_capture_cancel(c);
    return rc;
}

int gx_correct_preview(const uint16_t *raw, const uint16_t *background,
                       size_t count, uint8_t *out, size_t capacity)
{
    return gx_correct_bounded(raw, background, count, out, capacity, 0);
}

int gx_correct_bounded(const uint16_t *raw, const uint16_t *background,
                       size_t count, uint8_t *out, size_t capacity,
                       unsigned max_error)
{
    if (!raw || !background || !out || count != GX_PIXELS || max_error > 4095)
        return -EINVAL;
    if (capacity < count)
        return -ENOSPC;
    /* Signed subtraction spans -4095..4095. Avoid promoting a few extreme
     * values to endpoints by trimming 1% at each end of the histogram. */
    enum { MAX12 = 4095, BINS = 2 * MAX12 + 1 };
    uint16_t hist[BINS] = {0};
    int rc = 0;
    for (size_t i = 0; i < count; i++) {
        if (raw[i] > MAX12 || background[i] > MAX12) {
            rc = -ERANGE;
            goto done;
        }
        hist[MAX12 + raw[i] - background[i]]++;
    }
    int lo = 0, hi = BINS - 1;
    size_t trim = count / 100;
    while (trim >= hist[lo])
        trim -= hist[lo++];
    trim = count / 100;
    while (trim >= hist[hi])
        trim -= hist[hi--];
    /* Opposite errors on samples of one level can span 2 * max_error.
     * Saturate only at the extremes, keeping intermediate levels linear. */
    lo += 2 * (int)max_error;
    hi -= 2 * (int)max_error;
    /* Synthetic fixture noise floor, not a calibrated sensor threshold. */
    if (hi - lo < 16) {
        rc = -ENODATA;
        goto done;
    }
    for (size_t i = 0; i < count; i++) {
        int sample = MAX12 + raw[i] - background[i];
        out[i] = sample <= lo ? 0 : sample >= hi ? 255 :
            ((sample - lo) * 255 + (hi - lo) / 2) / (hi - lo);
    }
done:
    explicit_bzero(hist, sizeof hist);
    return rc;
}
