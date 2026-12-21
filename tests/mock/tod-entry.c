#include <glib-object.h>
GType fpi_device_gxfp5a8b_get_type (void);
#include <gmodule.h>
/* Only the isolated TOD test module exports a loader entry point. */
G_MODULE_EXPORT GType fpi_tod_shared_driver_get_type (void);

G_MODULE_EXPORT GType
fpi_tod_shared_driver_get_type (void)
{
  return fpi_device_gxfp5a8b_get_type ();
}
