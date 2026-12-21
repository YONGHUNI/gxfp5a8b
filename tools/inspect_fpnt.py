"""Disassemble a single ACPI table from stdin and show FPNT scopes or GPIO references."""

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def _blocks(source, pattern):
    # iasl indents a matching closing brace like the Device or Scope line.
    lines = source.splitlines()
    for index, line in enumerate(lines):
        match = re.fullmatch(pattern, line)
        if not match:
            continue
        for end in range(index + 1, len(lines)):
            if lines[end].rstrip() == match[1] + "}":
                yield "\n".join(lines[index:end + 1])
                break


def fpnt_blocks(source):
    return _blocks(source, r"(\s*)(?:Device|Scope) \((?:[\\^\w.]*\.)?FPNT\)\s*")


def gpio_sources(source):
    """Show static references only. Never evaluate AML or read operation regions."""
    for number, line in enumerate(source.splitlines(), 1):
        code = line.partition("//")[0].strip()
        if re.search(r"\b(?:GFPI|GFPS)\b", code):
            yield f"{number}: {code}"
    yield from _blocks(source, r"(\s*)Method \((?:[\\^\w.]*\.)?GNUM, .*\).*")


def inspect_table(data, iasl="iasl", *, extract=fpnt_blocks):
    if (len(data) < 36 or data[:4] not in (b"DSDT", b"SSDT")
            or int.from_bytes(data[4:8], "little") != len(data)
            or sum(data) % 256):
        raise ValueError("Expected one complete DSDT or SSDT with valid checksum")
    with tempfile.TemporaryDirectory() as directory:
        table = Path(directory) / "table.aml"
        table.write_bytes(data)
        subprocess.run(
            [iasl, "-d", table.name], cwd=directory, check=True,
            capture_output=True, timeout=15,
        )
        source = table.with_suffix(".dsl").read_text(errors="replace")
        return list(extract(source))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpio-sources", action="store_true",
                        help="Show GFPI/GFPS references and GNUM definitions")
    args = parser.parse_args()
    if sys.stdin.isatty():
        sys.exit("Pipe a single DSDT or SSDT to stdin")
    try:
        data = sys.stdin.buffer.read()
        if not data:
            sys.exit("Empty input. Check the ACPI table reader.")
        blocks = inspect_table(data, extract=gpio_sources if args.gpio_sources else fpnt_blocks)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
    if not blocks:
        sys.exit("No matching ACPI declarations found in this table")
    print("\n".join(blocks))
