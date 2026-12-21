/* Test the actual registered type, without creating a hardware context. */
#include <config.h>
#ifdef GX_TOD_PROBE_TEST
#include "tod/tod-shared-loader.h"
#else
#include "fpi-context.h"
#endif
#include "fpi-device.h"

typedef struct {
  GMainLoop *loop;
  gboolean rejected;
} ProbeResult;

static void
probe_done (GObject *source, GAsyncResult *result, gpointer data)
{
  g_autoptr(GError) error = NULL;
  g_autoptr(GObject) device =
    g_async_initable_new_finish (G_ASYNC_INITABLE (source), result, &error);

  ProbeResult *probe = data;
  probe->rejected = !device && g_error_matches (error, FP_DEVICE_ERROR,
                                               FP_DEVICE_ERROR_NOT_SUPPORTED);
  g_main_loop_quit (probe->loop);
}

int
main (void)
{
  g_autoptr(GMainLoop) loop = g_main_loop_new (NULL, FALSE);
#ifdef GX_TOD_PROBE_TEST
  const char *dir = g_getenv ("FP_TOD_DRIVERS_DIR");
  if (!dir || !*dir)
    return 2;
  tod_shared_drivers_register ();
  g_autoptr(GArray) drivers = tod_shared_drivers_get ();
  if (g_getenv ("GX_EXPECT_EMPTY"))
    {
      int rc = drivers->len == 0 ? 0 : 1;
      tod_shared_drivers_unregister ();
      return rc;
    }
#else
  g_autoptr(GArray) drivers = fpi_get_driver_types ();
#endif

  if (drivers->len != 1)
    {
      g_printerr ("Expected one driver, got %u\n", drivers->len);
      return 1;
    }
  GType type = g_array_index (drivers, GType, 0);
  g_autoptr(FpDeviceClass) cls = g_type_class_ref (type);
  if (!cls || g_strcmp0 (cls->id, "gxfp5a8b") || cls->type != FP_DEVICE_TYPE_UDEV ||
      !cls->id_table || cls->id_table[0].udev_types != FPI_DEVICE_UDEV_SUBTYPE_SPIDEV ||
      g_strcmp0 (cls->id_table[0].spi_acpi_id, "GXFP5A8B") ||
      cls->id_table[1].udev_types != 0)
    {
      g_printerr ("Unexpected GXFP5A8B device registration\n");
      return 1;
    }
  ProbeResult result = {loop, FALSE};
  g_async_initable_new_async (type, G_PRIORITY_DEFAULT, NULL, probe_done, &result,
                              "fpi-udev-data-spidev", "/nonexistent/mock-spidev",
                              NULL);
  g_main_loop_run (loop);
#ifdef GX_TOD_PROBE_TEST
  g_clear_pointer (&cls, g_type_class_unref);
  tod_shared_drivers_unregister ();
#endif
  if (!result.rejected)
    g_printerr ("Mock device did not return NOT_SUPPORTED\n");
  return result.rejected ? 0 : 1;
}
