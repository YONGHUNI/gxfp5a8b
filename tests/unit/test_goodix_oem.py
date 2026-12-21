import pytest

from research.check_goodix_oem import RULES, inspect_53xc, usb_ids


def rule(product):
    return ('SUBSYSTEM=="usb", ATTRS{idVendor}=="27c6", '
            f'ATTRS{{idProduct}}=="{product}", MODE="0660"')


def test_inactive_devices_and_duplicates():
    assert usb_ids("\n".join(["  # " + rule("533c"), rule("550a"), rule("550A")])) == [
        "27c6:550a"]


@pytest.mark.parametrize("extra", ['SUBSYSTEM=="spi", KERNEL=="GXFP5A8B"', 'SUBSYSTEM=="acpi"'])
def test_new_transport_requires_review(extra):
    with pytest.raises(ValueError, match="review"):
        usb_ids(rule("550a") + "\n" + extra)


def test_modaliases_must_agree(tmp_path):
    rules = tmp_path / RULES
    rules.parent.mkdir(parents=True)
    rules.write_text(rule("533c"))
    aliases = tmp_path / "debian/modaliases"
    aliases.parent.mkdir()
    aliases.write_text("alias usb:v27C6p533C* hwe libfprint-2-tod1-goodix\n")
    assert inspect_53xc(tmp_path) == ["27c6:533c"]
    aliases.write_text("")
    with pytest.raises(ValueError, match="disagree"):
        inspect_53xc(tmp_path)
