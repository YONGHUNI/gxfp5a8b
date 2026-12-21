/* Experimental registration only. No sensor I/O during enumeration. */
#define FP_COMPONENT "gxfp5a8b"
#include "drivers_api.h"

struct _FpiDeviceGxfp5a8b
{
  FpImageDevice parent;
};

G_DECLARE_FINAL_TYPE (FpiDeviceGxfp5a8b, fpi_device_gxfp5a8b, FPI, DEVICE_GXFP5A8B, FpImageDevice)
G_DEFINE_TYPE (FpiDeviceGxfp5a8b, fpi_device_gxfp5a8b, FP_TYPE_IMAGE_DEVICE)

static const FpIdEntry ids[] = {
  { .udev_types = FPI_DEVICE_UDEV_SUBTYPE_SPIDEV, .spi_acpi_id = "GXFP5A8B" },
  { .udev_types = 0 }
};

static void
probe (FpDevice *device)
{
  /* Do not expose an unusable authentication device to fprintd. */
  fpi_device_probe_complete (device, NULL, NULL,
                             fpi_device_error_new (FP_DEVICE_ERROR_NOT_SUPPORTED));
}

static void
fpi_device_gxfp5a8b_init (FpiDeviceGxfp5a8b *self)
{
  (void) self;
}

static void
fpi_device_gxfp5a8b_class_init (FpiDeviceGxfp5a8bClass *klass)
{
  FpDeviceClass *device = FP_DEVICE_CLASS (klass);

  device->id = FP_COMPONENT;
  device->full_name = "Goodix GXFP5A8B (experimental)";
  device->type = FP_DEVICE_TYPE_UDEV;
  device->id_table = ids;
  device->scan_type = FP_SCAN_TYPE_PRESS;
  device->probe = probe;
}
