/* Test-only virtual image device. All samples and templates live in RAM. */
#include <config.h>
#include "drivers_api.h"
#include "gx-capture.h"

typedef struct {
  FpImageDevice parent;
  gboolean large, other;
  guint shots, shift;
  gboolean check_quality, reject_all;
  guint retries, empty;
  int accepted;
  gboolean invalid_progress;
} TestSensor;
#ifndef GX_TOD_RUNNER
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

/* Only the virtual device preflights enrollment samples. The pinned NBIS
 * matcher returns zero below ten points. This is not a quality guarantee. */
static void
quality_ready (GObject *source, GAsyncResult *result, gpointer data)
{
  g_autoptr(FpImageDevice) dev = data;
  g_autoptr(GError) error = NULL;
  FpImage *image = FP_IMAGE (source);
  gboolean ok = fp_image_detect_minutiae_finish (image, result, &error);
  if (!ok && !(g_error_matches (error, G_IO_ERROR, G_IO_ERROR_FAILED) &&
               g_strcmp0 (error->message, "No minutiae found") == 0))
    {
      fpi_image_device_session_error (dev, g_steal_pointer (&error));
      return;
    }
  GPtrArray *points = ok ? fp_image_get_minutiae (image) : NULL;
  if (!points || points->len < 10)
    {
      if (!points || points->len == 0)
        ((TestSensor *) dev)->empty++;
      fpi_image_device_retry_scan (dev, FP_DEVICE_RETRY_GENERAL);
    }
  else
    fpi_image_device_image_captured (dev, g_object_ref (image));
  fpi_image_device_report_finger_status (dev, FALSE);
}

static gboolean
supply (gpointer data)
{
  FpImageDevice *dev = data;
  TestSensor *s = data;
  gboolean preflight = s->check_quality &&
    fpi_device_get_current_action (FP_DEVICE (s)) == FPI_DEVICE_ACTION_ENROLL;
  guint limit = fp_device_get_nr_enroll_stages (FP_DEVICE (s));
  if (preflight)
    limit = s->reject_all ? 3 : limit + 1;
  if (++s->shots > limit)
    {
      fpi_image_device_session_error (dev, g_error_new_literal (G_IO_ERROR, G_IO_ERROR_FAILED,
                                                              "Synthetic sample limit"));
      return G_SOURCE_REMOVE;
    }
  if (preflight)
    s->large = !s->reject_all && s->shots != 3;
  FpImage *image = sample (s);
  if (!image)
    {
      fpi_image_device_session_error (dev, g_error_new_literal (G_IO_ERROR, G_IO_ERROR_FAILED,
                                                              "Correction failed"));
      return G_SOURCE_REMOVE;
    }
  if (preflight && s->reject_all && s->shots == 2)
    memset (image->data, 128, GX_PIXELS);
  fpi_image_device_report_finger_status (dev, TRUE);
  if (preflight)
    {
      fp_image_detect_minutiae (image, NULL, quality_ready, g_object_ref (dev));
      g_object_unref (image);
      return G_SOURCE_REMOVE;
    }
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

#endif /* !GX_TOD_RUNNER */

#ifdef GX_TOD_FIXTURE
#include <gmodule.h>
G_MODULE_EXPORT GType fpi_tod_shared_driver_get_type (void);

G_MODULE_EXPORT GType
fpi_tod_shared_driver_get_type (void)
{
  return test_sensor_get_type ();
}
#else
#ifdef GX_TOD_RUNNER
#include "tod/tod-shared-loader.h"

static GType
load_fixture (void)
{
  const char *dir = g_getenv ("FP_TOD_DRIVERS_DIR");
  if (!dir || !*dir)
    return G_TYPE_INVALID;
  tod_shared_drivers_register ();
  g_autoptr(GArray) drivers = tod_shared_drivers_get ();
  if (drivers->len != 1)
    return G_TYPE_INVALID;
  GType type = g_array_index (drivers, GType, 0);
  if (!g_type_is_a (type, FP_TYPE_IMAGE_DEVICE) ||
      g_strcmp0 (g_type_name (type), "TestSensor"))
    return G_TYPE_INVALID;
  GTypeQuery info;
  g_type_query (type, &info);
  if (info.instance_size != sizeof (TestSensor))
    return G_TYPE_INVALID;
  g_autoptr(FpDeviceClass) cls = g_type_class_ref (type);
  if (cls->type != FP_DEVICE_TYPE_VIRTUAL || g_strcmp0 (cls->id, "synthetic-test"))
    return G_TYPE_INVALID;
  return type;
}
#endif

static void
progress (FpDevice *dev, int stage, FpPrint *print, gpointer data, GError *error)
{
  TestSensor *s = (TestSensor *) dev;
  if (g_error_matches (error, FP_DEVICE_RETRY, FP_DEVICE_RETRY_GENERAL))
    {
      s->retries++;
      if (print || stage != s->accepted)
        s->invalid_progress = TRUE;
      return;
    }
  if (!print || error || stage != s->accepted + 1)
    s->invalid_progress = TRUE;
  *(int *) data = s->accepted = stage;
}

static gboolean
exercise (TestSensor *s, gboolean large, GError **error)
{
  FpDevice *dev = FP_DEVICE (s);
  s->large = large;
  s->other = FALSE;
  s->shots = 0;
  s->shift = 0;
  s->accepted = 0;
  s->retries = s->empty = 0;
  s->invalid_progress = FALSE;
  int stages = 0;
  g_autoptr(FpPrint) enrolled = fp_device_enroll_sync (dev, fp_print_new (dev), NULL,
                                                       progress, &stages, error);
  if (s->reject_all)
    {
      gboolean stopped = !enrolled && !stages && s->retries == 3 &&
        !s->invalid_progress && s->empty == 1 &&
        g_error_matches (*error, G_IO_ERROR, G_IO_ERROR_FAILED) &&
        g_str_equal ((*error)->message, "Synthetic sample limit");
      if (stopped)
        g_clear_error (error);
      g_print ("Poor samples: %u retries, %d accepted\n", s->retries, stages);
      return stopped;
    }
  if (!enrolled || s->empty || stages != fp_device_get_nr_enroll_stages (dev) ||
      s->invalid_progress || s->retries != (s->check_quality ? 1u : 0u))
    return FALSE;
  g_print ("%s: %d stages, %u retries\n", large ? "256x256 control" : "80x64",
           stages, s->retries);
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
#ifdef GX_TOD_RUNNER
  GType type = load_fixture ();
  if (!type)
    {
      g_printerr ("Expected a single virtual TOD fixture\n");
      return 2;
    }
#else
  GType type = test_sensor_get_type ();
#endif
  g_autoptr(FpDevice) dev = g_object_new (type, "fpi-environ", "synthetic", NULL);
  gboolean ok = fp_device_open_sync (dev, NULL, &error);
  if (ok)
    {
      TestSensor *s = (TestSensor *) dev;
      /* Reproduce the unguarded small baseline before exercising retries. */
      ok = exercise (s, FALSE, &error);
      s->check_quality = TRUE;
      s->reject_all = TRUE;
      ok = ok && exercise (s, FALSE, &error);
      s->reject_all = FALSE;
      ok = ok && exercise (s, TRUE, &error);
      if (!fp_device_close_sync (dev, NULL, NULL))
        ok = FALSE;
    }
  if (!ok)
    g_printerr ("Offline comparison failed: %s\n", error ? error->message : "unexpected result");
#ifdef GX_TOD_RUNNER
  g_clear_object (&dev);
  tod_shared_drivers_unregister ();
#endif
  return ok ? 0 : 1;
}
#endif /* !GX_TOD_FIXTURE */
