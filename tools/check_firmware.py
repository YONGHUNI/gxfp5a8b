"""Check LG Gram firmware under a temporary SPI binding. Default: E5/A8 only."""

import argparse
import ctypes
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from functools import partial
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import initialize_sensor as sensor

SPI = Path("/sys/bus/spi")
DEVICE = "spi-GXFP5A8B:00"
MODULE = Path("/sys/module/spidev")
BIN = Path("/run/current-system/sw/bin")


def check_hardware():
    import gpiod

    acpi = Path("/sys/bus/acpi/devices")
    gpio = Path("/sys/bus/gpio/devices/gpiochip0")
    dev = SPI / "devices" / DEVICE
    if not (dev / "firmware_node").samefile(acpi / "GXFP5A8B:00"):
        raise RuntimeError("Unexpected SPI firmware node")
    if not (gpio / "firmware_node").samefile(acpi / "INT34BB:00"):
        raise RuntimeError("Unexpected GPIO controller")
    if Path(sensor.DEVICE).exists():
        raise RuntimeError("SPI node already exists")
    with gpiod.Chip("/dev/gpiochip0") as chip:
        for line, direction in [(48, gpiod.line.Direction.INPUT),
                                (49, gpiod.line.Direction.OUTPUT)]:
            info = chip.get_line_info(line)
            if info.used or info.direction != direction:
                raise RuntimeError(f"GPIO {line} busy or direction changed")


def write_attr(path, value):
    path.write_text(value + "\n")


def verify_node():
    for _ in range(40):
        if Path(sensor.DEVICE).is_char_device():
            break
        time.sleep(0.05)
    else:
        raise TimeoutError("Missing spidev1.0 after bind")
    sensor.verify_device()
    node = Path("/sys/class/spidev/spidev1.0/dev").read_text().strip()
    major, minor = map(int, node.split(":"))
    if Path(sensor.DEVICE).stat().st_rdev != os.makedev(major, minor):
        raise RuntimeError("SPI device number mismatch")


@contextmanager
def temporary_binding():
    dev = SPI / "devices" / DEVICE
    driver = SPI / "drivers/spidev"
    override = dev / "driver_override"
    link = dev / "driver"
    if link.is_symlink() or override.read_text().strip():
        raise RuntimeError("Existing driver or override, refusing to replace it")
    loaded = False
    changed = False
    bound = False
    try:
        if not MODULE.exists():
            subprocess.run([BIN / "modprobe", "--first-time", "spidev"], check=True)
            loaded = True
        if link.is_symlink() or override.read_text().strip():
            raise RuntimeError("SPI binding changed during setup")
        write_attr(override, "spidev")
        changed = True
        write_attr(driver / "bind", DEVICE)
        bound = True
        verify_node()
        yield
    finally:
        try:
            if bound and link.is_symlink() and link.samefile(driver):
                write_attr(driver / "unbind", DEVICE)
        finally:
            if changed and override.read_text().strip() == "spidev":
                write_attr(override, "")
            if loaded and not any(p.is_symlink() and p.name != "module"
                                  for p in driver.iterdir()):
                subprocess.run([BIN / "rmmod", "spidev"], check=True)
        if link.is_symlink() or override.read_text().strip() or (loaded and MODULE.exists()):
            raise RuntimeError("SPI state not restored, inspect before any retry")
        print("Restored: unbound, override empty, original module state")


def sensor_args(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--c-chip", action="store_true",
                       help="C firmware and CPU checks, then one reset and chip ID read")
    modes.add_argument("--c-firmware", action="store_true",
                       help="Use the C backend for E5/A8 only")
    modes.add_argument("--local-server-hello", action="store_true",
                       help="Full init and one D0. Check OpenSSL response in RAM only, no TLS TX")
    modes.add_argument("--client-hello", action="store_true",
                       help="Full init, then one D0 and receive ClientHello only")
    modes.add_argument("--full-init", action="store_true",
                        help="Also read CPU version, reset MCU, check chip ID and OTP metadata")
    args = parser.parse_args(argv)
    mode = [] if args.full_init else ["--firmware-only"]
    if args.c_chip:
        return ["--c-chip"]
    if args.c_firmware:
        return ["--c-firmware"]
    if args.local_server_hello:
        mode = ["--local-server-hello"]
    elif args.client_hello:
        mode = ["--client-hello"]
    return mode + ["--gpio-chip", "/dev/gpiochip0", "--irq-line", "48"]


def load_c_firmware():
    # Resolve before changing the binding. Never fall back to Python on failure.
    library = sensor.ROOT / "driver/.build/gx-fw.so"
    call = ctypes.CDLL(str(library)).gx_firmware_once
    call.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    call.restype = ctypes.c_int

    def run():
        print("C: E5/A8, 1 MHz, GPIO 48", flush=True)
        rc = call(os.fsencode(sensor.DEVICE), b"/dev/gpiochip0", 48)
        if rc != 0:
            raise OSError(-rc, f"C firmware check failed: {os.strerror(-rc)}")
        print("C firmware matched:", sensor.EXPECTED_FIRMWARE)

    return run


def load_c_chip():
    worker = sensor.ROOT / "driver/.build/gx-chip"
    if worker.is_symlink() or not worker.is_file() or not os.access(worker, os.X_OK):
        raise RuntimeError("Build the C chip checker with driver/build-chip.sh first")

    def run():
        print("C: E5/A8, CPU check, one A2 reset, 82 chip check", flush=True)
        subprocess.run([worker, "--verified-reset-once"], check=True, timeout=12)

    return run


def main():
    options = sensor_args(sys.argv[1:])
    if os.geteuid() != 0:
        sys.exit("Run with sudo")
    if options == ["--c-chip"]:
        run = load_c_chip()
    elif options == ["--c-firmware"]:
        run = load_c_firmware()
    else:
        run = partial(sensor.main, options)
    check_hardware()
    # Defer terminal interrupts during setup and teardown, not during I/O.
    signals = {signal.SIGINT, signal.SIGHUP, signal.SIGTERM}
    for sig in signals:
        signal.signal(sig, signal.default_int_handler)
    old = signal.pthread_sigmask(signal.SIG_BLOCK, signals)
    try:
        with temporary_binding():
            try:
                signal.pthread_sigmask(signal.SIG_SETMASK, old)
                run()
            finally:
                signal.pthread_sigmask(signal.SIG_BLOCK, signals)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


if __name__ == "__main__":
    main()
