/* Narrow interface for the Python binding guard. No chip reset entry point. */
#include "gx-linux.h"

__attribute__((visibility("default")))
int gx_firmware_once(const char *spi, const char *chip, unsigned int line)
{
    g_autoptr(GCancellable) cancel = g_cancellable_new();
    return gx_linux_check_firmware(spi, chip, line, cancel);
}
