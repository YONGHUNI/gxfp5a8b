/* Test client only. Use the upstream small TLS 1.2 PSK profile with the
 * observed suite instead of CCM. No edits to handshake bytes or server policy. */
#include "configs/config-ccm-psk-tls1_2.h"
#undef MBEDTLS_SSL_CIPHERSUITES
#define MBEDTLS_SSL_CIPHERSUITES MBEDTLS_TLS_PSK_WITH_AES_128_CBC_SHA256
#define MBEDTLS_CIPHER_MODE_CBC
/* A Gram image occupies one 14260-byte plaintext record. */
#undef MBEDTLS_SSL_OUT_CONTENT_LEN
#define MBEDTLS_SSL_OUT_CONTENT_LEN 16384
