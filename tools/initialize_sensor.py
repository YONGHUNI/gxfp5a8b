#!/usr/bin/env python3
"""GXFP5A8B initialization and identification over SPI + GPIO IRQ.

Validated commands only:
  E5 -> A8 -> CPU version -> A2 -> 82 -> E5 -> A6

OTP contents are never printed or persisted.
Optional D0 observation never transmits a TLS response or writes firmware.
"""

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from tools.goodix_spi import read_address
from tools.goodix_spi_write import encode_spi_write
from tools.goodix_irq import GPIO_CHIP, IRQ_LINE, request_irq
from tools.goodix_otp import validate_otp_response
from tools.goodix_protocol import decode_gxfp5a8b_chip_id, encode_frame
from tools.goodix_session import exchange_two_irq
from tools.goodix_tls_probe import observe_client_hello, observe_local_hello


DEVICE = "/dev/spidev1.0"
EXPECTED_FIRMWARE = "GF3268_GM168SEC_APP_20011"

FIRMWARE_REQUEST = encode_spi_write(encode_frame(0xA8, bytes(2)))
RESET_REQUEST = encode_spi_write(encode_frame(0xA2, bytes.fromhex("05 14")))
CHIP_ID_REQUEST = encode_spi_write(encode_frame(0x82, bytes.fromhex("00 00 00 04 00")))
OTP_REQUEST = encode_spi_write(encode_frame(0xA6, bytes(2)))


def verify_device():
    expected = Path("/sys/bus/spi/devices/spi-GXFP5A8B:00")
    actual = Path("/sys/class/spidev/spidev1.0/device")

    if not actual.exists() or actual.resolve() != expected.resolve():
        raise RuntimeError("Unexpected SPI device mapping")

    driver = expected / "driver"

    if not driver.is_symlink() or driver.resolve().name != "spidev":
        raise RuntimeError("GXFP5A8B is not bound to spidev")


def wakeup(spi):
    spi.duplex(b"\xE5")
    time.sleep(0.075)


def command(spi, name, opcode, request, *, chip, line):
    print(f"TX: {name} (0x{opcode:02X})")

    with request_irq(chip=chip, line=line) as irq:
        response, status, interval_ms = exchange_two_irq(
            spi,
            irq,
            request,
            opcode,
            irq_line=line,
            ack_timeout=1.0,
            response_timeout=2.0,
        )

    print(f"  ACK status: 0x{status:02X}")
    print(f"  IRQ interval: {interval_ms:.3f} ms")

    return response


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--local-server-hello", action="store_true",
                       help="Full init and one D0. Check OpenSSL response in RAM only, no TLS TX")
    modes.add_argument("--client-hello", action="store_true",
                       help="After initialization send D0 once and stop at ClientHello")
    modes.add_argument("--firmware-only", action="store_true",
                        help="Stop after E5 and A8, before CPU read, reset and OTP")
    parser.add_argument("--gpio-chip", default=GPIO_CHIP)
    parser.add_argument("--irq-line", type=int, default=IRQ_LINE,
                        help="Confirmed GPIO chip offset, not a Linux IRQ number")
    args = parser.parse_args(argv)
    if args.irq_line < 0:
        parser.error("--irq-line must be non-negative")
    verify_device()

    sys.path.insert(0, str(ROOT.parent / "goodix-fingerprint-spi-linux" / "tools"))
    from spidev_raw import Spi

    spi = Spi(
        DEVICE,
        mode=0,
        speed=1_000_000,
        bits=8,
    )

    def send(name, opcode, request):
        return command(spi, name, opcode, request,
                       chip=args.gpio_chip, line=args.irq_line)

    try:
        print("SPI:", spi.info())

        # 1. WakeUp
        print("\n[1] WakeUp")
        wakeup(spi)

        # 2. Firmware
        print("\n[2] Firmware")
        response = send(
            "Firmware", 0xA8, FIRMWARE_REQUEST
        )

        firmware = (
            response.payload.rstrip(b"\x00").decode("ascii")
        )

        if firmware != EXPECTED_FIRMWARE:
            raise RuntimeError("Unexpected firmware version")

        print("  Firmware:", firmware)

        if args.firmware_only:
            return

        # 3. CPU version
        print("\n[3] CPU version")

        cpu = read_address(spi, 0x00A8, 2)

        if cpu != bytes.fromhex("00 A1"):
            raise RuntimeError("Unexpected CPU version")

        print("  CPU version:", cpu.hex(" "))

        # 4. MCU Reset
        print("\n[4] MCU Reset")
        response = send(
            "Reset", 0xA2, RESET_REQUEST
        )

        if response.payload != bytes.fromhex("01 00 04"):
            raise RuntimeError("Unexpected Reset completion")

        print("  Reset status: 0x40001")

        # 5. Chip ID
        print("\n[5] Chip ID")
        response = send(
            "Chip ID", 0x82, CHIP_ID_REQUEST
        )

        raw = response.payload

        if raw != bytes.fromhex("0C A1 00 22"):
            raise RuntimeError("Unexpected Chip ID response")

        chip_id = decode_gxfp5a8b_chip_id(raw)

        if chip_id != 0x220C:
            raise RuntimeError("Unexpected Chip ID")

        print(f"  Chip ID: 0x{chip_id:04X}")

        # 6. WakeUp before OTP
        print("\n[6] WakeUp before OTP")
        wakeup(spi)

        # 7. OTP metadata only
        print("\n[7] OTP")
        response = send(
            "OTP", 0xA6, OTP_REQUEST
        )

        size = validate_otp_response(response)

        print(f"  OTP length: {size} bytes")
        print("  Milan frame checksum: valid")
        print("  OTP contents: REDACTED")

        print("\nPASS: GXFP5A8B initialization and identification")

        if args.client_hello or args.local_server_hello:
            print("\n[8] TLS start (0xD0), no TLS reply")
            with request_irq(chip=args.gpio_chip, line=args.irq_line) as irq:
                observe = observe_local_hello if args.local_server_hello else observe_client_hello
                hello = observe(spi, irq, line=args.irq_line)
            if args.local_server_hello:
                print("Local OpenSSL selected 0x00AE. No TLS reply sent. Not authenticated.")
            print(f"  ClientHello legacy_version: 0x{hello.legacy_version:04X}")
            print("  Offered suites:", " ".join(f"0x{x:04X}" for x in hello.cipher_suites))
            print("  PSK-AES128-CBC-SHA256 offered:", hello.offers_tested_cipher)

    finally:
        spi.close()


if __name__ == "__main__":
    main()
