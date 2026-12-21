#pragma once
#include <stddef.h>
#include <stdint.h>

/* Offline comparison profiles, not confirmed GXFP5A8B formats. Inputs are
 * synthetic plaintext. The caller supplies finger events and frame boundary. */
enum gx_layout { GX_USB_GM168, GX_SPI_ST411, GX_SPI_GRAM };
enum gx_phase { GX_IDLE, GX_RECEIVING, GX_WAIT_UP };
enum { GX_PIXELS = 80 * 64, GX_PAYLOAD = 80 * 132 };
enum { GX_GRAM_WIDTH = 108, GX_GRAM_HEIGHT = 88,
       GX_GRAM_PIXELS = GX_GRAM_WIDTH * GX_GRAM_HEIGHT,
       GX_GRAM_FRAME = GX_GRAM_PIXELS * 3 / 2 + 4 };
size_t gx_frame_size(enum gx_layout layout);
struct gx_capture {
    enum gx_phase phase;
    enum gx_layout layout;
    size_t used;
    uint8_t frame[GX_GRAM_FRAME];
};

/* Zero-initialize before use. Cancel also clears partial frames. */
void gx_capture_cancel(struct gx_capture *c);
int gx_finger_down(struct gx_capture *c, enum gx_layout layout);
int gx_capture_feed(struct gx_capture *c, const uint8_t *data, size_t size);
/* Returns row-major 12-bit values, 80x64 USB, 64x80 ST411, 108x88 Gram.
 * Profiles skip opaque framing bytes, without validating integrity.
 * On failure the output is untouched. */
int gx_capture_finish(struct gx_capture *c, uint16_t *pixels, size_t capacity);
int gx_finger_up(struct gx_capture *c);

/* Offline contrast experiment. Inputs are 12-bit, in the same orientation.
 * The three buffers must not overlap. Leave output untouched on failure. */
int gx_correct_preview(const uint16_t *raw, const uint16_t *background,
                       size_t count, uint8_t *out, size_t capacity);

/* Optional offline experiment. Inset each stretch endpoint by twice the
 * known absolute reference error in 12-bit counts. Zero preserves baseline. */
int gx_correct_bounded(const uint16_t *raw, const uint16_t *background,
                       size_t count, uint8_t *out, size_t capacity,
                       unsigned max_error);

/* Offline only. Three independently acquired empty frames of one layout.
 * Caller owns the reference, must clear it on session end and must not
 * overlap output with inputs. Errors leave output untouched. */
int gx_reference_median(const uint16_t *a, const uint16_t *b, const uint16_t *c,
                        size_t count, uint16_t *out, size_t capacity);

/* Return the span of signed raw-reference differences after trimming 10%
 * per tail, in 12-bit counts (0..8190), or negative errno. This measures
 * spatial variation, not identity or liveness. No device threshold implied. */
int gx_contact_span(const uint16_t *raw, const uint16_t *reference, size_t count);
