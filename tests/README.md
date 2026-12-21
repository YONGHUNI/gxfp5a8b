# Offline checks

Run from the repository root in the pinned Nix devShell. No device or root privileges are required. Nix may fetch build dependencies.

```sh
nix develop -c python3 -m pytest -q -ra
nix develop -c bash tests/check-build.sh
nix develop -c bash tests/check-tod.sh
```

- [unit](unit/) covers message formats, error handling and image decoding. Run the separate metadata mock with PowerShell 7 using `pwsh -NoProfile -File tests/unit/test_windows_pairing_info.ps1`.
- [integration](integration/) exercises sessions over a simulated transport and includes the C programs used by both build checks.
- [mock](mock/) contains the simulated SPI bus, synthetic Mbed TLS peer and TOD test entry point. Without `GX_MBEDTLS_SRC` the interop cases skip. Check the pytest summary before reporting results.

The two build scripts use temporary libfprint source trees. They do not install drivers, change PAM or enroll a real fingerprint. See [TOD verification](../docs/TOD_TEST.md).
