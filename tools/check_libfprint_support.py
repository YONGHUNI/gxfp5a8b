"""Report literal device matches in upstream sources without loading drivers."""
import argparse
import os
from pathlib import Path
import re

TARGET = re.compile(r"GXFP5A8B|GM168SEC|GF3268", re.I)
SPI = re.compile(r'\.spi_acpi_id\s*=\s*"([^"]+)"')
BUS = re.compile(r'->type\s*=\s*FP_DEVICE_TYPE_([A-Z_]+)')


def inspect(root):
    drivers = root / "libfprint" / "drivers"
    version = re.search(r"version\s*:\s*'([^']+)'", (root / "meson.build").read_text())
    if not drivers.is_dir() or not version:
        raise ValueError("Expected a libfprint source tree")
    spi, matches, buses = set(), set(), set()
    for path in drivers.rglob("*"):
        if path.suffix not in (".c", ".h") or not path.is_file():
            continue
        source = path.read_text(encoding="utf-8", errors="replace")
        spi.update(SPI.findall(source))
        if TARGET.search(source):
            matches.add(path.relative_to(drivers).as_posix())
        if path.relative_to(drivers).parts[0] == "goodixmoc":
            buses.update(BUS.findall(source))
    if not (spi or matches or buses):
        raise ValueError("No recognizable driver declarations; review source layout")
    return version[1], sorted(spi), sorted(buses), sorted(matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", type=Path, nargs="*")
    args = parser.parse_args()
    roots = args.roots or [Path(os.environ[name]) for name in
                          ("LIBFPRINT_SRC", "LIBFPRINT_TOD_SRC") if os.getenv(name)]
    if not roots:
        parser.error("Provide source directories or use the project devShell")
    for root in roots:
        version, spi, buses, matches = inspect(root)
        print(f"libfprint {version}")
        print("  Literal SPI IDs:", ", ".join(spi) or "none found")
        print("  goodixmoc device types:", ", ".join(buses) or "unknown")
        print("  Target references:", ", ".join(matches) or "none found")
    print("Source hints only. External plugins and pairing behavior require separate review.")


if __name__ == "__main__":
    main()
