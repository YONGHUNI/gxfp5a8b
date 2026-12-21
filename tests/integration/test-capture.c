/* Synthetic patterns only. No hardware context, fingerprint or disk I/O. */
#include <config.h>
#include "fpi-image.h"
#include "gx-capture.h"

static void
test_preview (enum gx_layout layout)
{
  struct gx_capture capture = {0};
  guint8 frame[sizeof capture.frame] = {0};
  guint16 pixels[GX_GRAM_PIXELS];
  gboolean gram = layout == GX_SPI_GRAM;
  gboolean usb = layout == GX_USB_GM168;
  guint width = gram ? GX_GRAM_WIDTH : (usb ? 80 : 64);
  guint height = gram ? GX_GRAM_HEIGHT : (usb ? 64 : 80);
  guint count = width * height;
  gsize size = gx_frame_size (layout);
  guint8 *payload = frame + (layout == GX_SPI_ST411 ? 8 : 0);

  /* All 4096 sample values occur, including both endpoints. */
  for (guint i = 0; i < count; i += 4)
    {
      guint8 *p = payload + (gram ? i / 4 * 6 : i / 64 * 132 + (i % 64) / 4 * 6);
      guint a = i % 4096;
      p[0] = (a >> 8) | (((a + 1) & 15) << 4);
      p[1] = a & 255;
      p[2] = (a + 2) & 255;
      p[3] = (a + 1) >> 4;
      p[4] = (a + 3) >> 4;
      p[5] = ((a + 2) >> 8) | (((a + 3) & 15) << 4);
    }
  memset (frame, 0xa5, payload - frame);
  memset (payload + (gram ? count * 3 / 2 : GX_PAYLOAD), 0x5a, layout == GX_SPI_ST411 ? 5 : 4);
  g_assert_cmpint (gx_finger_down (&capture, layout), ==, 0);
  for (gsize pos = 0; pos < size; pos += 37)
    g_assert_cmpint (gx_capture_feed (&capture, frame + pos, MIN (37, size - pos)), ==, 0);
  g_assert_cmpint (gx_capture_finish (&capture, pixels, count), ==, 0);
  g_assert_cmpint (gx_finger_up (&capture), ==, 0);

  /* Preview scaling only. No claim about calibration or matching quality. */
  g_autoptr(FpImage) image = fp_image_new (width, height);
  for (guint i = 0; i < count; i++)
    image->data[i] = pixels[i] >> 4;
  gsize len;
  const guint8 *data = fp_image_get_data (image, &len);
  g_assert_cmpuint (len, ==, count);
  g_assert_cmpuint (fp_image_get_width (image), ==, width);
  g_assert_cmpuint (fp_image_get_height (image), ==, height);
  for (guint i = 0; i < count; i++)
    {
      guint expected = (usb ? i % width * 64 + i / width : i) % 4096;
      g_assert_cmpuint (pixels[i], ==, expected);
      g_assert_cmpuint (data[i], ==, expected >> 4);
    }
}

typedef struct {
  GMainLoop *loop;
  gboolean failed;
} Detection;

static void
detected (GObject *source, GAsyncResult *result, gpointer user_data)
{
  Detection *d = user_data;
  g_autoptr(GError) error = NULL;
  if (!fp_image_detect_minutiae_finish (FP_IMAGE (source), result, &error) &&
      !(g_error_matches (error, G_IO_ERROR, G_IO_ERROR_FAILED) &&
        g_strcmp0 (error->message, "No minutiae found") == 0))
    {
      g_printerr ("Feature extraction failed: %s\n", error ? error->message : "unknown");
      d->failed = TRUE;
    }
  g_main_loop_quit (d->loop);
}

/* A zero count is a normal measurement. Compare coordinate counts
 * against the exact reference instead of relying on count alone. */
static gboolean
measure (int seed, guint bound, guint8 *positions, guint *count, guint *error)
{
  guint16 raw[GX_PIXELS], background[GX_PIXELS];
  guint8 target[GX_PIXELS];
  g_autoptr(FpImage) image = fp_image_new (80, 64);
  g_autoptr(GMainLoop) loop = g_main_loop_new (NULL, FALSE);
  g_autoptr(GRand) rng = g_rand_new_with_seed (seed + 1);
  Detection d = {loop, FALSE};
  *error = *count = 0;
  memset (positions, 0, GX_PIXELS);
  for (int i = 0; i < GX_PIXELS; i++)
    {
      int x = i % 80, y = i / 80;
      int gap = y / 8 % 2 ? 24 : 48;
      gboolean dark = y % 8 < 4 && (x < gap || x >= gap + 10);
      target[i] = dark ? 0 : 255;
      background[i] = 1800 + 80 * (x % 7);
      raw[i] = background[i] + (dark ? -90 : 90);
      if (seed == 0)
        background[i] += (i * 17 % 11) - 5;
      else if (seed > 0)
        background[i] += g_rand_int_range (rng, -5, 6);
    }
  if (gx_correct_bounded (raw, background, GX_PIXELS, image->data, GX_PIXELS, bound))
    return FALSE;
  for (int i = 0; i < GX_PIXELS; i++)
    *error += ABS ((int) image->data[i] - target[i]);
  image->ppmm = 500.0 / 25.4;
  fp_image_detect_minutiae (image, NULL, detected, &d);
  g_main_loop_run (loop);
  if (d.failed)
    return FALSE;
  GPtrArray *points = fp_image_get_minutiae (image);
  *count = points ? points->len : 0;
  for (guint i = 0; i < *count; i++)
    {
      gint x, y;
      fp_minutia_get_coords (g_ptr_array_index (points, i), &x, &y);
      if (x < 0 || x >= 80 || y < 0 || y >= 64)
        return FALSE;
      positions[y * 80 + x]++;
    }
  return TRUE;
}

static gboolean
test_features (void)
{
  guint8 reference[GX_PIXELS], positions[GX_PIXELS];
  guint count, error;
  if (!measure (-1, 0, reference, &count, &error) || !count || error)
    return FALSE;
  g_print ("Exact reference: %u minutiae\n", count);
  for (guint bound = 0; bound <= 5; bound += 5)
    {
      guint matches = 0, missed = 0;
      for (int seed = 0; seed <= 16; seed++)
        {
          if (!measure (seed, bound, positions, &count, &error))
            return FALSE;
          gboolean same = memcmp (positions, reference, GX_PIXELS) == 0;
          if (seed == 0)
            g_print ("Bound %u, periodic: mean error %.3f, %u points\n",
                     bound, (double) error / GX_PIXELS, count);
          else
            {
              matches += same;
              missed += count == 0;
            }
          if (error >= 10 * GX_PIXELS || (bound && (error || !same)))
            return FALSE;
        }
      g_print ("Bound %u, random: %u/16 exact locations, %u empty\n",
               bound, matches, missed);
    }
  return TRUE;
}

int
main (void)
{
  test_preview (GX_USB_GM168);
  test_preview (GX_SPI_ST411);
  test_preview (GX_SPI_GRAM);
  if (!test_features ())
    {
      g_printerr ("Synthetic feature comparison failed\n");
      return 1;
    }
  return 0;
}
