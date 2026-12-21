import pytest

from research.check_libfprint_support import inspect


def test_device_hint_is_separate_from_usb_match(tmp_path):
    (tmp_path / "meson.build").write_text("project('libfprint', version: '1.2')")
    drivers = tmp_path / "libfprint" / "drivers"
    (drivers / "goodixmoc").mkdir(parents=True)
    (drivers / "goodixmoc/goodix.c").write_text("dev->type = FP_DEVICE_TYPE_USB;")
    (drivers / "other.h").write_text('.spi_acpi_id = "ELAN7001"')
    assert inspect(tmp_path) == ("1.2", ["ELAN7001"], ["USB"], [])
    (drivers / "new.c").write_text('.spi_acpi_id =\n "GXFP5A8B"')
    (drivers / "hint.h").write_text("/* GF3268 */")
    assert inspect(tmp_path) == ("1.2", ["ELAN7001", "GXFP5A8B"], ["USB"],
                                 ["hint.h", "new.c"])


def test_empty_driver_tree_is_inconclusive(tmp_path):
    (tmp_path / "meson.build").write_text("project('libfprint', version: '1.2')")
    (tmp_path / "libfprint/drivers").mkdir(parents=True)
    with pytest.raises(ValueError, match="layout"):
        inspect(tmp_path)
