#pragma once

#include <stddef.h>
#include <stdint.h>

struct gx_packet {
    const uint8_t *data;
    size_t len;
};

struct gx_hello {
    uint16_t legacy_version;
    uint16_t suite_count;
    uint8_t offers_psk_aes128_cbc_sha256;
};

/* Inspect the first ClientHello only. No authentication or extension parsing.
 * Pass complete unpadded Goodix packets without ACKs. Negative errno on error,
 * including -EAGAIN for incomplete input. Output is cleared on failure. */
int gx_inspect_hello(const struct gx_packet *packets, size_t count,
                     struct gx_hello *out);
