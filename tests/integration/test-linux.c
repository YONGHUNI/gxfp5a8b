/* Ordinary temporary file, pipe IRQs and simulated SPI responses only.
 * Use real libgpiod settings/config, ppoll, GCancellable and cleanup. */
#include "gx-linux.h"
#include <errno.h>
#include <fcntl.h>
#include <glib/gstdio.h>
#include <gpiod.h>
#include <linux/spi/spidev.h>
#include <stdarg.h>
#include <sys/ioctl.h>
#include <unistd.h>

enum scenario {
    OK, CANCEL_BEFORE, BAD_MODE, BUSY, SHORT_WRITE, INTERRUPTED, CANCEL_DELAY,
    CANCEL_IRQ, TIMEOUT, WRONG_LINE, FALLING, READ_ERROR, SHORT_READ, CHIP_OK, RESET_INTERRUPTED
};

static struct {
    enum scenario scenario;
    int pipefd[2], spi, messages, bytes, chip_count, request_count;
    GCancellable *cancel;
    GThread *thread;
    uint64_t timestamp;
} mock;

struct gpiod_chip *gpiod_chip_open(const char *path)
{
    g_assert_cmpstr(path, ==, "mock-chip");
    mock.chip_count++;
    return (struct gpiod_chip *)&mock;
}

void gpiod_chip_close(struct gpiod_chip *chip)
{
    g_assert_true(chip == (struct gpiod_chip *)&mock);
    mock.chip_count--;
}

struct gpiod_line_request *
gpiod_chip_request_lines(struct gpiod_chip *chip, struct gpiod_request_config *cfg,
                         struct gpiod_line_config *lines)
{
    g_assert_nonnull(chip);
    g_assert_nonnull(cfg);
    g_assert_cmpuint(gpiod_line_config_get_num_configured_offsets(lines), ==, 1);
    struct gpiod_line_settings *s = gpiod_line_config_get_line_settings(lines, 48);
    g_assert_nonnull(s);
    g_assert_cmpint(gpiod_line_settings_get_direction(s), ==, GPIOD_LINE_DIRECTION_INPUT);
    g_assert_cmpint(gpiod_line_settings_get_edge_detection(s), ==, GPIOD_LINE_EDGE_RISING);
    g_assert_cmpint(gpiod_line_settings_get_event_clock(s), ==, GPIOD_LINE_CLOCK_MONOTONIC);
    gpiod_line_settings_free(s);
    if (mock.scenario == BUSY) {
        errno = EBUSY;
        return NULL;
    }
    mock.request_count++;
    return (struct gpiod_line_request *)&mock;
}

void gpiod_line_request_release(struct gpiod_line_request *request)
{
    g_assert_true(request == (struct gpiod_line_request *)&mock);
    mock.request_count--;
}

int gpiod_line_request_get_fd(struct gpiod_line_request *request)
{
    g_assert_nonnull(request);
    return mock.pipefd[0];
}

int gpiod_line_request_read_edge_events(struct gpiod_line_request *request,
                                       struct gpiod_edge_event_buffer *buffer, size_t max)
{
    char byte;
    g_assert_nonnull(request);
    g_assert_nonnull(buffer);
    g_assert_cmpuint(max, ==, 1);
    if (mock.scenario == READ_ERROR) {
        errno = EIO;
        return -1;
    }
    g_assert_cmpint(read(mock.pipefd[0], &byte, 1), ==, 1);
    mock.timestamp++;
    return 1;
}

struct gpiod_edge_event *
gpiod_edge_event_buffer_get_event(struct gpiod_edge_event_buffer *buffer, unsigned long index)
{
    g_assert_cmpuint(index, ==, 0);
    return (struct gpiod_edge_event *)buffer;
}

unsigned int gpiod_edge_event_get_line_offset(struct gpiod_edge_event *event)
{
    g_assert_nonnull(event);
    return mock.scenario == WRONG_LINE ? 49 : 48;
}

enum gpiod_edge_event_type gpiod_edge_event_get_event_type(struct gpiod_edge_event *event)
{
    g_assert_nonnull(event);
    return mock.scenario == FALLING ? GPIOD_EDGE_EVENT_FALLING_EDGE :
                                      GPIOD_EDGE_EVENT_RISING_EDGE;
}

uint64_t gpiod_edge_event_get_timestamp_ns(struct gpiod_edge_event *event)
{
    g_assert_nonnull(event);
    return mock.timestamp;
}

static gpointer cancel_later(gpointer data)
{
    g_usleep(10000);
    g_cancellable_cancel(data);
    return NULL;
}

int __wrap_ioctl(int fd, unsigned long cmd, ...);

int __wrap_ioctl(int fd, unsigned long cmd, ...)
{
    va_list ap;
    va_start(ap, cmd);
    mock.spi = fd;
    if (cmd == SPI_IOC_RD_MODE32) {
        *va_arg(ap, uint32_t *) = mock.scenario == BAD_MODE ? SPI_MODE_3 : SPI_MODE_0;
        va_end(ap);
        return 0;
    }
    struct spi_ioc_transfer *t = va_arg(ap, struct spi_ioc_transfer *);
    va_end(ap);
    static const struct { const char *tx; unsigned length; const char *rx; unsigned size; } steps[] = {
        {"\xe5", 1, NULL, 0},
        {"\xf0\x3d\x00\x00\x0a\xa0\x06\x00\xa6\xa8\x03\x00\x00\x00\xff", 15, NULL, 0},
        {"\xf0\x3b\x00", 3, NULL, 0}, {"\xf1", 1, "\xa0\x06\x00\xa6", 4},
        {"\xf0\x3b\x04", 3, NULL, 0}, {"\xf1", 1, "\xb0\x03\x00\xa8\x03\x4c", 6},
        {"\xf0\x3b\x00", 3, NULL, 0}, {"\xf1", 1, "\xa0\x1e\x00\xbe", 4},
        {"\xf0\x3b\x04", 3, NULL, 0}, {"\xf1", 1, "\xa8\x1b\x00" "GF3268_GM168SEC_APP_20011\x00\x87", 30},
        {"\xf0\x00\xa8", 3, NULL, 0}, {"\xf1", 1, "\x00\xa1", 2},
        {"\xf0\x3d\x00\x00\x0a\xa0\x06\x00\xa6\xa2\x03\x00\x05\x14\xec", 15, NULL, 0},
        {"\xf0\x3b\x00", 3, NULL, 0}, {"\xf1", 1, "\xa0\x06\x00\xa6", 4},
        {"\xf0\x3b\x04", 3, NULL, 0}, {"\xf1", 1, "\xb0\x03\x00\xa2\x03\x52", 6},
        {"\xf0\x3b\x00", 3, NULL, 0}, {"\xf1", 1, "\xa0\x07\x00\xa7", 4},
        {"\xf0\x3b\x04", 3, NULL, 0}, {"\xf1", 1, "\xa2\x04\x00\x01\x00\x04\xff\x00", 8},
        {"\xf0\x3d\x00\x00\x0e\xa0\x09\x00\xa9\x82\x06\x00\x00\x00\x00\x04\x00\x1e\x00", 19, NULL, 0},
        {"\xf0\x3b\x00", 3, NULL, 0}, {"\xf1", 1, "\xa0\x06\x00\xa6", 4},
        {"\xf0\x3b\x04", 3, NULL, 0}, {"\xf1", 1, "\xb0\x03\x00\x82\x03\x72", 6},
        {"\xf0\x3b\x00", 3, NULL, 0}, {"\xf1", 1, "\xa0\x08\x00\xa8", 4},
        {"\xf0\x3b\x04", 3, NULL, 0}, {"\xf1", 1, "\x82\x05\x00\x0c\xa1\x00\x22\x54", 8}
    };
    int i = mock.messages++;
    g_assert_cmpuint(i, <, G_N_ELEMENTS(steps));
    int reading = steps[i].rx != NULL;
    g_assert_cmpuint(cmd, ==, reading ? SPI_IOC_MESSAGE(2) : SPI_IOC_MESSAGE(1));
    for (int j = 0; j <= reading; j++) {
        g_assert_cmpint(t[j].cs_change, ==, 0);
        g_assert_cmpint(t[j].bits_per_word, ==, 8);
        g_assert_cmpuint(t[j].speed_hz, ==, 1000000);
    }
    g_assert_cmpmem((void *)(uintptr_t)t[0].tx_buf, t[0].len, steps[i].tx, steps[i].length);
    int total = t[0].len;
    if (reading) {
        g_assert_cmpuint(t[1].len, ==, steps[i].size);
        memcpy((void *)(uintptr_t)t[1].rx_buf, steps[i].rx, steps[i].size);
        total += steps[i].size;
    }
    mock.bytes += total;
    if (i == 0 && mock.scenario == SHORT_WRITE)
        return 0;
    if (i == 0 && mock.scenario == CANCEL_DELAY)
        mock.thread = g_thread_new("cancel-delay", cancel_later, mock.cancel);
    if (i == 12 && mock.scenario == RESET_INTERRUPTED) {
        errno = EINTR;
        return -1;
    }
    if (i == 1 || i == 12 || i == 21) {
        if (mock.scenario == INTERRUPTED) {
            errno = EINTR;
            return -1;
        }
        if (mock.scenario == CANCEL_IRQ)
            mock.thread = g_thread_new("cancel-irq", cancel_later, mock.cancel);
        else if (mock.scenario != TIMEOUT) {
            mock.timestamp = (uint64_t)g_get_monotonic_time() * 1000 + 1000;
            g_assert_cmpint(write(mock.pipefd[1], "AR", 2), ==, 2);
        }
    }
    if (i == 3 && mock.scenario == SHORT_READ)
        return total - 1;
    return total;
}

int main(void)
{
    static const struct { enum scenario scenario; int status, calls; } cases[] = {
        {OK, 0, 10}, {CANCEL_BEFORE, -ECANCELED, 0}, {BAD_MODE, -EPROTO, 0},
        {BUSY, -EBUSY, 0}, {SHORT_WRITE, -EIO, 1}, {INTERRUPTED, -EINTR, 2},
        {CANCEL_DELAY, -ECANCELED, 1}, {CANCEL_IRQ, -ECANCELED, 2},
        {TIMEOUT, -ETIMEDOUT, 2}, {WRONG_LINE, -EPROTO, 2}, {FALLING, -EPROTO, 2},
        {READ_ERROR, -EIO, 2}, {SHORT_READ, -EIO, 4},
        {CHIP_OK, 0, 30}, {RESET_INTERRUPTED, -EINTR, 13}
    };
    g_autofree char *path = NULL;
    int fd = g_file_open_tmp("gx-spi-XXXXXX", &path, NULL);
    g_assert_cmpint(fd, >=, 0);
    close(fd);
    for (size_t i = 0; i < G_N_ELEMENTS(cases); i++) {
        memset(&mock, 0, sizeof mock);
        mock.spi = -1;
        mock.scenario = cases[i].scenario;
        g_assert_cmpint(pipe(mock.pipefd), ==, 0);
        mock.cancel = g_cancellable_new();
        if (mock.scenario == CANCEL_BEFORE)
            g_cancellable_cancel(mock.cancel);
        int rc;
        if (mock.scenario == CHIP_OK || mock.scenario == RESET_INTERRUPTED)
            rc = gx_linux_check_chip(path, "mock-chip", 48, mock.cancel);
        else
            rc = gx_linux_check_firmware(path, "mock-chip", 48, mock.cancel);
        if (mock.thread)
            g_thread_join(mock.thread);
        g_assert_cmpint(rc, ==, cases[i].status);
        g_assert_cmpint(mock.messages, ==, cases[i].calls);
        g_assert_cmpint(mock.chip_count, ==, 0);
        g_assert_cmpint(mock.request_count, ==, 0);
        if (mock.spi >= 0) {
            g_assert_cmpint(fcntl(mock.spi, F_GETFD), ==, -1);
            g_assert_cmpint(errno, ==, EBADF);
        }
        if (mock.scenario == OK)
            g_assert_cmpint(mock.bytes, ==, 76);
        if (mock.scenario == CHIP_OK)
            g_assert_cmpint(mock.bytes, ==, 192);
        g_object_unref(mock.cancel);
        close(mock.pipefd[0]);
        close(mock.pipefd[1]);
    }
    g_unlink(path);
    return 0;
}
