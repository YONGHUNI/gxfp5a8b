import pytest

from tools.inspect_fpnt import fpnt_blocks, inspect_table


def test_only_fpnt_with_nested_resources():
    source = r"""    Device (FPNT)
    {
        Method (_CRS, 0, NotSerialized)
        {
            Return (RBUF)
        }
    }
    Device (OTHR)
    {
    }
    Scope (\_SB.PCI0.SPI1.FPNT)
    {
        Name (TEST, One)
    }"""
    device, scope = fpnt_blocks(source)
    assert device.endswith("        }\n    }")
    assert "OTHR" not in device + scope
    assert "Name (TEST, One)" in scope


def test_unclosed_scope_does_not_dump_remaining_table():
    assert not list(fpnt_blocks("Device (FPNT)\n{\n    Name (TEST, One)"))


@pytest.mark.parametrize("data", [b"", b"DSDT\x24" + bytes(31), b"SSDT" + bytes(32)])
def test_invalid_table_rejected_before_disassembly(data):
    with pytest.raises(ValueError):
        inspect_table(data)


def test_gpio_sources_include_fields_and_mapping_only():
    from tools.inspect_fpnt import gpio_sources

    source = """    GFPS, 32,
    GFPI, 32,
    OTHER, 32,
    Method (GNUM, 1, NotSerialized)
    {
        Return (GNMB (Arg0))
    }
    Method (OTHR, 0, NotSerialized)
    {
        GPIN = GNUM (GFPI)
    }"""
    result = "\n".join(gpio_sources(source))
    assert "GFPS, 32" in result and "GFPI, 32" in result
    assert "Return (GNMB (Arg0))" in result
    assert "GPIN = GNUM (GFPI)" in result
    assert "OTHER" not in result and "OTHR" not in result
