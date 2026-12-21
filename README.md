# Goodix GXFP5A8B on Linux

Experimental SPI fingerprint reader research for the LG Gram 14Z990-GR5DK.
The goal is Linux fingerprint enrollment and verification alongside Windows Hello.
[한국어 연구 요약 및 미해결 문제](docs/SHARE_CONTEXT.md)

**This is an offline development snapshot. It cannot authenticate a user.**
The sensor sent a TLS ClientHello. An authenticated session on the physical
reader and physical fingerprint capture remain unverified. The experimental
libfprint probe intentionally rejects the device.

## Phase 2 progress

OpenSSL generated a TLS 1.2 ServerHello selecting 0x00AE from the physical
reader’s ClientHello. The response stayed in memory. The full handshake
was tested with an independent Mbed TLS client and synthetic credentials.
See the [roadmap](docs/ROADMAP.md) and [first response risk assessment](docs/TLS_FIRST_FLIGHT.md).

## Evidence

| Scope | Observations |
| --- | --- |
| Physical reader | SPI at 1 MHz, GPIO 48 interrupt, GF3268_GM168SEC_APP_20011, chip 0x220C. Python checked OTP response framing and observed ClientHello. C identification reached the chip ID. |
| Simulated transport | Python and C OpenSSL endpoints complete TLS 1.2 with synthetic credentials. Neither the test identity nor the test key size is confirmed for the reader. |
| Synthetic images | The [108×88 Gram profile](docs/GRAM_CAPTURE.md) and two legacy formats run offline. The physical image layout remains unverified. |
| Virtual libfprint device | Five enrollment stages complete. The 80×64 stripe pattern has insufficient minutiae even for a self-match. A separate 256×256 control distinguishes the two test patterns. These results do not measure biometric accuracy. |

See the [synthetic background calibration experiment](docs/CONTACT_CALIBRATION.md) for measured contrast under uniform drift and its limitations.

## Reproduce the offline tests

Use a Linux x86-64 machine with Nix flakes enabled. Nix may need network
access to fetch dependencies. Run as an ordinary user from the repository root.

```sh
nix develop -c python3 -m pytest -q tests/
nix develop -c bash driver/check-build.sh
```

The second command copies the pinned libfprint source to a temporary directory,
builds the experimental driver and runs unit tests without installing it.
The virtual enrollment test uses synthetic images in memory.

## Safety and scope

The test commands above require no sensor, administrator privileges or biometric
data. Other scripts include hardware diagnostics specific to one machine.
They can change SPI binding and reset the sensor. Review the
[hardware risk assessment](docs/CHIP_ID_RISK.md) before considering them.
Do not use this snapshot for login, PAM, sudo or production authentication.

Keep device-specific data, keys, traces, biometric samples and local logs out
of issues and pull requests. For compatibility reports, share only the model,
ACPI ID, firmware version and non-sensitive driver metadata.

## Source map

- `driver/gx-transport.c` and `driver/gx-linux.c` implement identification and the Linux backend.
- `driver/gx-hello.c`, `driver/gx-tls*.c` and `tools/goodix_tls*.py` cover offline TLS experiments.
- `driver/gx-capture.c` and `driver/test-enroll.c` exercise synthetic imaging and enrollment.
- `tests/` compares C and Python behavior and checks error handling.

This snapshot excludes local history, raw captures, kernel diagnostics and
superseded hardware probes. No project-wide license has been selected.
External dependencies retain their respective licenses. This project is
independent of LG and Goodix.
