#!/usr/bin/env bash
# Run from the flake devShell. Do not install the experimental build.
set -euo pipefail
cd "$(dirname "$0")"
: "${LIBFPRINT_SRC:?Run nix develop -c bash driver/check-build.sh}"
work=$(mktemp -d)
echo "Build directory: $work"
cp -R "$LIBFPRINT_SRC" "$work/src"
chmod u+w "$work/src" "$work/src/libfprint" "$work/src/libfprint/drivers"
cp gxfp5a8b.c gx-transport.c gx-transport.h gx-linux.c gx-linux.h "$work/src/libfprint/drivers/"
sed -i "/^drivers_info = {/a\    'gxfp5a8b': { 'spi': true, 'helper': ['udev'], 'optional': true }," "$work/src/meson.build"
sed -i "/^optional_deps = \[\]/a\    optional_deps += dependency('libgpiod', version: '>=2.0')" "$work/src/meson.build"
sed -i "/^driver_sources = {/a\    'gxfp5a8b' : files('drivers/gxfp5a8b.c', 'drivers/gx-transport.c', 'drivers/gx-linux.c')," "$work/src/libfprint/meson.build"
# This snapshot iterates a dictionary with one variable when GI is disabled.
chmod u+w "$work/src/tests"
sed -i "s/foreach driver_test: drivers_tests$/foreach driver_test : drivers_tests.keys()/" "$work/src/tests/meson.build"
cp test-probe.c test-linux.c test-capture.c test-enroll.c gx-capture.c gx-capture.h "$work/src/libfprint/"
chmod u+w "$work/src/libfprint/meson.build"
cat >> "$work/src/libfprint/meson.build" <<'MESON'

gx_probe_test = executable('test-gxfp5a8b-probe', 'test-probe.c',
    dependencies: libfprint_private_dep, link_with: libfprint_drivers)
test('gxfp5a8b-probe', gx_probe_test, suite: 'unit-tests', timeout: 10)

gx_capture_test = executable('test-gxfp5a8b-capture', 'test-capture.c', 'gx-capture.c',
    dependencies: libfprint_private_dep)
test('gxfp5a8b-capture', gx_capture_test, suite: 'unit-tests', timeout: 10)

# Keep public and private image-device state in one copy of libfprint.
# Linking the shared library and private archive duplicates GType registration.
gx_enroll_test = executable('test-gxfp5a8b-enroll', 'test-enroll.c', 'gx-capture.c',
    sources: [fp_enums, libfprint_sources],
    dependencies: deps, link_with: [libfprint_drivers, libfprint_private])
test('gxfp5a8b-enroll', gx_enroll_test, suite: 'unit-tests', timeout: 20,
    env: ['G_MESSAGES_DEBUG=all'])

gx_linux_test = executable('test-gxfp5a8b-linux',
    'test-linux.c', link_with: libfprint_drivers,
    include_directories: include_directories('drivers'),
    dependencies: [gio_dep, dependency('libgpiod', version: '>=2.0')],
    link_args: ['-Wl,--wrap=ioctl'])
test('gxfp5a8b-linux', gx_linux_test, suite: 'unit-tests', timeout: 10)
MESON
meson setup "$work/build" "$work/src" --wrap-mode=nodownload \
  -Ddrivers=gxfp5a8b -Dintrospection=false -Ddoc=false -Dinstalled-tests=false \
  -Dudev_rules=disabled -Dudev_hwdb=disabled
ninja -C "$work/build" -j 4
"$work/build/libfprint/fprint-list-supported-devices" | grep -F 'GXFP5A8B | - | Goodix GXFP5A8B'
meson test -C "$work/build" --suite unit-tests --print-errorlogs
