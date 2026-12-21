#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE
#endif
#include "gx-capture.h"
#include <errno.h>
#include <string.h>

size_t gx_frame_size(enum gx_layout layout)
{
    switch (layout) {
    case GX_USB_GM168: return GX_PAYLOAD + 4;
    case GX_SPI_ST411: return GX_PAYLOAD + 13;
    case GX_SPI_GRAM: return GX_GRAM_FRAME;
    default: return 0;
    }
}

void gx_capture_cancel(struct gx_capture *c)
{
    if (c)
        explicit_bzero(c, sizeof *c);
}

int gx_finger_down(struct gx_capture *c, enum gx_layout layout)
{
    if (!c || !gx_frame_size(layout))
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
    size_t limit = gx_frame_size(c->layout);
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
    const int gram = c->layout == GX_SPI_GRAM;
    if (!gx_frame_size(c->layout))
        return discard(c, -EINVAL);
    if (capacity < (gram ? GX_GRAM_PIXELS : GX_PIXELS))
        return discard(c, -ENOSPC);
    if (c->used != gx_frame_size(c->layout))
        return discard(c, -EMSGSIZE);

    const int usb = c->layout == GX_USB_GM168;
    const size_t rows = gram ? GX_GRAM_HEIGHT : 80;
    const size_t cols = gram ? GX_GRAM_WIDTH : 64;
    const size_t stride = gram ? cols * 3 / 2 : 132;
    const uint8_t *base = c->frame + (c->layout == GX_SPI_ST411 ? 8 : 0);
    /* Only the older comparison layouts have padding within each row. */
    for (size_t row = 0; row < rows; row++)
        for (size_t i = cols * 3 / 2; i < stride; i++)
            if (base[row * stride + i])
                return discard(c, -EPROTO);

    for (size_t row = 0; row < rows; row++) {
        for (size_t col = 0; col < cols; col += 4) {
            const uint8_t *p = base + row * stride + col / 4 * 6;
            size_t pos = usb ? col * 80 + row : row * cols + col;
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

int gx_reference_median(const uint16_t *a, const uint16_t *b, const uint16_t *c,
                        size_t count, uint16_t *out, size_t capacity)
{
    if (!a || !b || !c || !out || (count != GX_PIXELS && count != GX_GRAM_PIXELS))
        return -EINVAL;
    if (capacity < count)
        return -ENOSPC;
    for (size_t i = 0; i < count; i++)
        if (a[i] > 4095 || b[i] > 4095 || c[i] > 4095)
            return -ERANGE;
    for (size_t i = 0; i < count; i++) {
        uint16_t low = a[i] < b[i] ? a[i] : b[i];
        uint16_t high = a[i] > b[i] ? a[i] : b[i];
        out[i] = c[i] < low ? low : c[i] > high ? high : c[i];
    }
    return 0;
}

enum { MAX12 = 4095, BINS = 2 * MAX12 + 1 };

/* Both callers trim fewer than half the samples from either end. */
static int endpoints(const uint16_t *raw, const uint16_t *background,
                     size_t count, size_t tail, int *lo, int *hi)
{
    uint16_t hist[BINS] = {0};
    int rc = 0;
    for (size_t i = 0; i < count; i++) {
        if (raw[i] > MAX12 || background[i] > MAX12) {
            rc = -ERANGE;
            goto done;
        }
        hist[MAX12 + raw[i] - background[i]]++;
    }
    int left = 0, right = BINS - 1;
    size_t trim = tail;
    while (trim >= hist[left])
        trim -= hist[left++];
    trim = tail;
    while (trim >= hist[right])
        trim -= hist[right--];
    *lo = left;
    *hi = right;
done:
    explicit_bzero(hist, sizeof hist);
    return rc;
}

int gx_contact_span(const uint16_t *raw, const uint16_t *reference, size_t count)
{
    if (!raw || !reference || (count != GX_PIXELS && count != GX_GRAM_PIXELS))
        return -EINVAL;
    int lo, hi;
    int rc = endpoints(raw, reference, count, count / 10, &lo, &hi);
    return rc ? rc : hi - lo;
}

int gx_correct_bounded(const uint16_t *raw, const uint16_t *background,
                       size_t count, uint8_t *out, size_t capacity,
                       unsigned max_error)
{
    if (!raw || !background || !out || (count != GX_PIXELS && count != GX_GRAM_PIXELS) || max_error > 4095)
        return -EINVAL;
    if (capacity < count)
        return -ENOSPC;
    int lo, hi;
    int rc = endpoints(raw, background, count, count / 100, &lo, &hi);
    if (rc)
        return rc;
    /* Opposite errors on samples of one level can span 2 * max_error.
     * Saturate only at the extremes, keeping intermediate levels linear. */
    lo += 2 * (int)max_error;
    hi -= 2 * (int)max_error;
    /* Synthetic fixture noise floor, not a calibrated sensor threshold. */
    if (hi - lo < 16)
        return -ENODATA;
    for (size_t i = 0; i < count; i++) {
        int sample = MAX12 + raw[i] - background[i];
        out[i] = sample <= lo ? 0 : sample >= hi ? 255 :
            ((sample - lo) * 255 + (hi - lo) / 2) / (hi - lo);
    }
    return 0;
}
