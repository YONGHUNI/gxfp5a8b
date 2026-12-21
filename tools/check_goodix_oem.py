"""Read metadata for two pinned Goodix OEM source layouts. Never load a plugin."""
import argparse
import io
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import zipfile

RULES = "lib/udev/rules.d/60-libfprint-2-tod1-goodix.rules"
LENOVO = "libfprint-tod-goodix-550a-0.0.9"


def usb_ids(rules):
    """Recognize only the one-line USB rules in the pinned packages."""
    ids = set()
    for line in rules.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r'SUBSYSTEM=="usb", ATTRS\{idVendor\}=="([\da-fA-F]{4})", '
                         r'ATTRS\{idProduct\}=="([\da-fA-F]{4})",', line)
        if not match:
            raise ValueError("Unrecognized active udev rule, review manually")
        ids.add(":".join(match.groups()).lower())
    if not ids:
        raise ValueError("No active USB rules")
    return sorted(ids)


def metadata(deb, archive, name):
    raw = subprocess.check_output(["ar", "p", deb, archive])
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        entry = tar.getmember("./" + name)
        if not entry.isfile() or entry.size > 65536:
            raise ValueError("Expected a small regular metadata file")
        return tar.extractfile(entry).read().decode()


def inspect_53xc(root):
    ids = usb_ids((root / RULES).read_text())
    aliases = (root / "debian/modaliases").read_text().splitlines()
    expected = {f"alias usb:v{v}p{p}* hwe libfprint-2-tod1-goodix"
                for v, p in (pair.upper().split(":") for pair in ids)}
    if set(aliases) != expected:
        raise ValueError("USB declarations disagree, review manually")
    return ids


def inspect_lenovo(root):
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(root / (LENOVO + ".zip")) as z:
        entry = z.getinfo(LENOVO + "/libfprint-2-tod-goodix_amd64.deb")
        if entry.file_size > 16 * 1024 * 1024:
            raise ValueError("Unexpected OEM archive size")
        deb = Path(tmp) / "package.deb"
        deb.write_bytes(z.read(entry))
        control = metadata(deb, "control.tar.xz", "control")
        ids = usb_ids(metadata(deb, "data.tar.xz", RULES))
    if "GF3258WN2" not in control or "Version: 0.0.9" not in control:
        raise ValueError("Unexpected Lenovo model or version")
    return ids


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("goodix_53xc", type=Path)
    parser.add_argument("lenovo_550a", type=Path)
    args = parser.parse_args()
    print("53xc udev and modaliases:", *inspect_53xc(args.goodix_53xc))
    print("Lenovo GF3258WN2 udev:", *inspect_lenovo(args.lenovo_550a))
