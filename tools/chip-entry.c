/* Invoked by the binding guard only, after verifying SPI and GPIO mapping. */
#include "gx-linux.h"
#include <stdio.h>
#include <string.h>

int main(int argc, char **argv)
{
    if (argc != 2 || strcmp(argv[1], "--verified-reset-once") != 0)
        return 2;
    g_autoptr(GCancellable) cancel = g_cancellable_new();
    int rc = gx_linux_check_chip("/dev/spidev1.0", "/dev/gpiochip0", 48, cancel);
    if (rc) {
        fprintf(stderr, "C chip check failed (%d): %s. Do not retry.\n",
                rc, g_strerror(-rc));
        return 1;
    }
    puts("C matched: GF3268_GM168SEC_APP_20011, CPU 00 A1, reset 01 00 04, chip 0x220C");
    return 0;
}
