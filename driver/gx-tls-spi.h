#pragma once
#include "gx-transport.h"
#include "gx-tls.h"
#include <stdbool.h>

/* Offline mock transport only. The caller supplies one ready packet per
 * receive, excluding ACKs. Advance TLS separately and flush its entire flight
 * after each advance. No IRQ management, automatic retries or device setup. */
int gx_tls_receive(struct gx_tls *s, const struct gx_io *io);
int gx_tls_flush(struct gx_tls *s, const struct gx_io *io, bool batch);
