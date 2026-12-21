#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "gx-linux.h"
#include "gx-transport.h"

#include <errno.h>
#include <fcntl.h>
#include <gpiod.h>
#include <linux/spi/spidev.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#define NS_PER_SEC UINT64_C(1000000000)

struct linux_io {
    int spi;
    int cancel_fd;
    GCancellable *cancel;
    unsigned int line;
    struct gpiod_line_request *request;
    struct gpiod_edge_event_buffer *events;
};

static uint64_t
now_ns(void *unused)
{
    struct timespec ts;
    (void)unused;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * NS_PER_SEC + ts.tv_nsec;
}

/* A single deadline survives signals. A simultaneous cancellation wins. */
static int
wait_until(struct linux_io *io, int irq_fd, uint64_t deadline)
{
    struct pollfd fds[] = {{io->cancel_fd, POLLIN, 0}, {irq_fd, POLLIN, 0}};
    for (;;) {
        if (g_cancellable_is_cancelled(io->cancel))
            return -ECANCELED;
        uint64_t now = now_ns(NULL);
        if (now >= deadline)
            return -ETIMEDOUT;
        uint64_t left = deadline - now;
        struct timespec timeout = {left / NS_PER_SEC, left % NS_PER_SEC};
        int rc = ppoll(fds, 2, &timeout, NULL);
        if (rc < 0 && errno == EINTR)
            continue;
        if (rc < 0)
            return -errno;
        if (fds[0].revents || g_cancellable_is_cancelled(io->cancel))
            return -ECANCELED;
        if (!rc)
            return -ETIMEDOUT;
        return fds[1].revents == POLLIN ? 0 : -EIO;
    }
}

static int
delay_ms(void *ctx, unsigned ms)
{
    int rc = wait_until(ctx, -1, now_ns(NULL) + (uint64_t)ms * 1000000);
    return rc == -ETIMEDOUT ? 0 : rc;
}

static int
edge(void *ctx, uint64_t deadline, uint64_t *stamp)
{
    struct linux_io *io = ctx;
    int fd = gpiod_line_request_get_fd(io->request);
    if (fd < 0)
        return -EIO;
    int rc = wait_until(io, fd, deadline);
    if (rc)
        return rc;
    rc = gpiod_line_request_read_edge_events(io->request, io->events, 1);
    if (rc != 1)
        return rc < 0 ? -errno : -EIO;
    struct gpiod_edge_event *ev = gpiod_edge_event_buffer_get_event(io->events, 0);
    if (!ev || gpiod_edge_event_get_line_offset(ev) != io->line ||
        gpiod_edge_event_get_event_type(ev) != GPIOD_EDGE_EVENT_RISING_EDGE)
        return -EPROTO;
    *stamp = gpiod_edge_event_get_timestamp_ns(ev);
    return 0;
}

static int
transfer(void *ctx, const uint8_t *tx, size_t n, uint8_t *rx, size_t size)
{
    struct linux_io *io = ctx;
    if (g_cancellable_is_cancelled(io->cancel))
        return -ECANCELED;
    if (!n || n > 64 || size > 64)
        return -EINVAL;
    struct spi_ioc_transfer parts[2] = {
        {.tx_buf = (uintptr_t)tx, .len = n, .speed_hz = 1000000, .bits_per_word = 8},
        {.rx_buf = (uintptr_t)rx, .len = size, .speed_hz = 1000000, .bits_per_word = 8},
    };
    /* Never replay a partially completed command, including after EINTR. */
    int rc = ioctl(io->spi, size ? SPI_IOC_MESSAGE(2) : SPI_IOC_MESSAGE(1), parts);
    if (rc < 0)
        return -errno;
    if ((size_t)rc != n + size)
        return -EIO;
    return g_cancellable_is_cancelled(io->cancel) ? -ECANCELED : 0;
}

static int
request_input(struct linux_io *io, const char *path)
{
    struct gpiod_chip *chip = gpiod_chip_open(path);
    if (!chip)
        return -errno;
    struct gpiod_line_settings *settings = gpiod_line_settings_new();
    struct gpiod_line_config *lines = gpiod_line_config_new();
    struct gpiod_request_config *config = gpiod_request_config_new();
    int rc = -ENOMEM;
    if (!settings || !lines || !config)
        goto out;
    gpiod_request_config_set_consumer(config, "gxfp5a8b-firmware");
    if (gpiod_line_settings_set_direction(settings, GPIOD_LINE_DIRECTION_INPUT) ||
        gpiod_line_settings_set_edge_detection(settings, GPIOD_LINE_EDGE_RISING) ||
        gpiod_line_settings_set_event_clock(settings, GPIOD_LINE_CLOCK_MONOTONIC) ||
        gpiod_line_config_add_line_settings(lines, &io->line, 1, settings)) {
        rc = -errno;
        goto out;
    }
    io->request = gpiod_chip_request_lines(chip, config, lines);
    rc = io->request ? 0 : -errno;
out:
    if (config)
        gpiod_request_config_free(config);
    if (lines)
        gpiod_line_config_free(lines);
    if (settings)
        gpiod_line_settings_free(settings);
    gpiod_chip_close(chip);
    return rc;
}

static int
run_check(const char *spi_path, const char *chip_path, unsigned int line,
          GCancellable *cancel, int (*check)(const struct gx_io *))
{
    if (!spi_path || !chip_path || !cancel)
        return -EINVAL;
    if (g_cancellable_is_cancelled(cancel))
        return -ECANCELED;
    struct linux_io io = {.spi = -1, .line = line, .cancel = cancel};
    const struct gx_io ops = {&io, transfer, now_ns, edge, delay_ms};
    io.cancel_fd = g_cancellable_get_fd(cancel);
    if (io.cancel_fd < 0)
        return -EMFILE;
    int rc;
    io.spi = open(spi_path, O_RDWR | O_CLOEXEC | O_NOFOLLOW);
    if (io.spi < 0) {
        rc = -errno;
        goto out;
    }
    /* Do not change the shared device mode. Require active-low, MSB-first
     * mode 0 and apply the validated speed and word size per transfer. */
    uint32_t mode = 0;
    if (ioctl(io.spi, SPI_IOC_RD_MODE32, &mode) < 0) {
        rc = -errno;
        goto out;
    }
    if (mode != SPI_MODE_0) {
        rc = -EPROTO;
        goto out;
    }
    io.events = gpiod_edge_event_buffer_new(1);
    if (!io.events) {
        rc = -errno;
        goto out;
    }
    rc = request_input(&io, chip_path);
    if (!rc)
        rc = check(&ops);
out:
    if (io.request)
        gpiod_line_request_release(io.request);
    if (io.events)
        gpiod_edge_event_buffer_free(io.events);
    if (io.spi >= 0)
        close(io.spi);
    g_cancellable_release_fd(cancel);
    return rc;
}

int
gx_linux_check_firmware(const char *spi_path, const char *chip_path,
                        unsigned int line, GCancellable *cancel)
{
    return run_check(spi_path, chip_path, line, cancel, gx_check_firmware);
}

int
gx_linux_check_chip(const char *spi_path, const char *chip_path,
                    unsigned int line, GCancellable *cancel)
{
    return run_check(spi_path, chip_path, line, cancel, gx_check_chip);
}
