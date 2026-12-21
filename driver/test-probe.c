/* Test the actual registered type, without creating a hardware context. */
#include <config.h>
#include "fpi-context.h"
#include "fpi-device.h"

static void
probe_done (GObject *source, GAsyncResult *result, gpointer data)
{
  g_autoptr(GError) error = NULL;
  g_autoptr(GObject) device =
    g_async_initable_new_finish (G_ASYNC_INITABLE (source), result, &error);

  g_assert_null (device);
  g_assert_error (error, FP_DEVICE_ERROR, FP_DEVICE_ERROR_NOT_SUPPORTED);
  g_main_loop_quit (data);
}

int
main (void)
{
  g_autoptr(GMainLoop) loop = g_main_loop_new (NULL, FALSE);
  g_autoptr(GArray) drivers = fpi_get_driver_types ();

  g_assert_cmpuint (drivers->len, ==, 1);
  GType type = g_array_index (drivers, GType, 0);
  g_autoptr(FpDeviceClass) cls = g_type_class_ref (type);
  g_assert_cmpstr (cls->id, ==, "gxfp5a8b");
  g_assert_cmpint (cls->type, ==, FP_DEVICE_TYPE_UDEV);
  g_assert_cmpint (cls->id_table[0].udev_types, ==, FPI_DEVICE_UDEV_SUBTYPE_SPIDEV);
  g_assert_cmpstr (cls->id_table[0].spi_acpi_id, ==, "GXFP5A8B");
  g_assert_cmpint (cls->id_table[1].udev_types, ==, 0);
  g_async_initable_new_async (type, G_PRIORITY_DEFAULT, NULL, probe_done, loop,
                              "fpi-udev-data-spidev", "/nonexistent/mock-spidev",
                              NULL);
  g_main_loop_run (loop);
  return 0;
}
