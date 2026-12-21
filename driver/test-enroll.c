/* Test-only, unregistered image device. All samples and templates live in RAM. */
#include <config.h>
#include "drivers_api.h"
#include "gx-capture.h"

typedef struct {
  FpImageDevice parent;
  gboolean large, other;
  guint shots, shift;
} TestSensor;
typedef FpImageDeviceClass TestSensorClass;
GType test_sensor_get_type (void);
G_DEFINE_TYPE (TestSensor, test_sensor, FP_TYPE_IMAGE_DEVICE)

static FpImage *
sample (TestSensor *s)
{
  /* A larger positive control is independent of the comparison sensor size. */
  int width = s->large ? 256 : 80;
  int height = s->large ? 256 : 64;
  g_autoptr(FpImage) img = fp_image_new (width, height);
  guint16 bg[GX_PIXELS], raw[GX_PIXELS];
  g_autoptr(GRand) rng = g_rand_new_with_seed (s->other ? 117 : 42);
  int gaps[32];
  for (int j = 0; j < 32; j++)
    gaps[j] = g_rand_int_range (rng, 40, 196);
  for (int i = 0; i < width * height; i++)
    {
      int x = i % width, y = i / width;
      int gap = s->large ? gaps[y / 8] : (y / 8 % 2 ? 24 : 48);
      if (s->large)
        gap += (int) s->shift;
      if (s->other && !s->large)
        gap = 70 - gap;
      gboolean dark = y % 8 < 4 && (x < gap || x >= gap + (s->large ? 24 : 10));
      if (s->large)
        img->data[i] = dark ? 0 : 255;
      else
        {
          bg[i] = 1800 + 80 * (x % 7);
          raw[i] = bg[i] + (dark ? -90 : 90);
          bg[i] += g_rand_int_range (rng, -5, 6);
        }
    }
  if (!s->large && gx_correct_bounded (raw, bg, GX_PIXELS, img->data, GX_PIXELS, 5))
    return NULL;
  img->ppmm = 500.0 / 25.4;
  return g_steal_pointer (&img);
}

static gboolean
supply (gpointer data)
{
  FpImageDevice *dev = data;
  TestSensor *s = data;
  if (++s->shots > 5)
    {
      fpi_image_device_session_error (dev, g_error_new_literal (G_IO_ERROR, G_IO_ERROR_FAILED,
                                                              "Synthetic sample limit"));
      return G_SOURCE_REMOVE;
    }
  FpImage *image = sample (s);
  if (!image)
    {
      fpi_image_device_session_error (dev, g_error_new_literal (G_IO_ERROR, G_IO_ERROR_FAILED,
                                                              "Correction failed"));
      return G_SOURCE_REMOVE;
    }
  fpi_image_device_report_finger_status (dev, TRUE);
  fpi_image_device_image_captured (dev, image);
  fpi_image_device_report_finger_status (dev, FALSE);
  return G_SOURCE_REMOVE;
}

static void
change (FpImageDevice *dev, FpiImageDeviceState state)
{
  if (state == FPI_IMAGE_DEVICE_STATE_AWAIT_FINGER_ON)
    g_idle_add_full (G_PRIORITY_DEFAULT_IDLE, supply, g_object_ref (dev), g_object_unref);
}

static void open_test (FpImageDevice *dev) { fpi_image_device_open_complete (dev, NULL); }
static void close_test (FpImageDevice *dev) { fpi_image_device_close_complete (dev, NULL); }
static void test_sensor_init (TestSensor *s) { (void) s; }

static void
test_sensor_class_init (TestSensorClass *cls)
{
  FpDeviceClass *dc = FP_DEVICE_CLASS (cls);
  dc->id = "synthetic-test";
  dc->full_name = "Offline synthetic test";
  dc->type = FP_DEVICE_TYPE_VIRTUAL;
  cls->img_open = open_test;
  cls->img_close = close_test;
  cls->change_state = change;
}

static void
progress (FpDevice *dev, int stage, FpPrint *print, gpointer data, GError *error)
{
  (void) dev;
  if (print && !error)
    *(int *) data = stage;
}

static gboolean
exercise (TestSensor *s, gboolean large, GError **error)
{
  FpDevice *dev = FP_DEVICE (s);
  s->large = large;
  s->other = FALSE;
  s->shots = 0;
  s->shift = 0;
  int stages = 0;
  g_autoptr(FpPrint) enrolled = fp_device_enroll_sync (dev, fp_print_new (dev), NULL,
                                                       progress, &stages, error);
  if (!enrolled || stages != fp_device_get_nr_enroll_stages (dev))
    return FALSE;
  g_print ("%s: %d stages\n", large ? "256x256 control" : "80x64", stages);
  gboolean same = FALSE, different = FALSE;
  for (int i = 0; i < 2; i++)
    {
      s->shots = 0;
      s->other = i;
      gboolean *result = i ? &different : &same;
      if (!fp_device_verify_sync (dev, enrolled, NULL, NULL, NULL, result, NULL, error))
        return FALSE;
      g_print ("  %s: %s\n", i ? "different" : "same", *result ? "match" : "no match");
    }
  if (different || same != large)
    return FALSE;
  if (large)
    {
      gboolean shifted = FALSE;
      s->other = FALSE;
      s->shift = 2;
      s->shots = 0;
      if (!fp_device_verify_sync (dev, enrolled, NULL, NULL, NULL, &shifted, NULL, error))
        return FALSE;
      g_print ("  shifted gaps: %s\n", shifted ? "match" : "no match");
      return shifted;
    }
  return TRUE;
}

int
main (void)
{
  g_autoptr(GError) error = NULL;
  g_autoptr(FpDevice) dev = g_object_new (test_sensor_get_type (), "fpi-environ", "synthetic", NULL);
  gboolean ok = fp_device_open_sync (dev, NULL, &error);
  if (ok)
    {
      ok = exercise ((TestSensor *) dev, FALSE, &error) &&
           exercise ((TestSensor *) dev, TRUE, &error);
      if (!fp_device_close_sync (dev, NULL, NULL))
        ok = FALSE;
    }
  if (!ok)
    g_printerr ("Offline comparison failed: %s\n", error ? error->message : "unexpected result");
  return ok ? 0 : 1;
}
