#pragma once

#include <gio/gio.h>

/* Blocking worker entry point. The caller verifies the device mapping and
 * owns the spidev binding. No reset, OTP access or TLS command is issued. */
int gx_linux_check_firmware(const char *spi_path, const char *chip_path,
                            unsigned int line, GCancellable *cancel);

/* Explicit diagnostic only. Includes one MCU reset after firmware/CPU checks. */
int gx_linux_check_chip(const char *spi_path, const char *chip_path,
                        unsigned int line, GCancellable *cancel);
