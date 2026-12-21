#!/usr/bin/env bash
# Test our registration stub and a separate virtual module against the pinned TOD loader in a temp tree.
set -euo pipefail
ulimit -c 0
cd "$(dirname "$0")/../driver"
: "${LIBFPRINT_TOD_SRC:?Run nix develop -c bash tests/check-tod.sh}"
work=$(mktemp -d)
echo "Build directory: $work"
cp -R "$LIBFPRINT_TOD_SRC" "$work/src"
src="$work/src/libfprint"
chmod u+w "$src" "$src/meson.build"
mkdir "$src/gx-test" "$src/gx-virtual" "$work/empty"
cp gxfp5a8b.c ../tests/mock/tod-entry.c "$src/gx-test/"
cp ../tests/integration/test-*.c gx-capture.c gx-capture.h "$src/"
cat >> "$src/meson.build" <<'MESON'

subdir('gx-test')
subdir('gx-virtual')
executable('test-gx-loaded', 'test-enroll.c', c_args: ['-DGX_TOD_RUNNER'],
    dependencies: libfprint_private_dep)
executable('test-gx-tod-enroll', 'test-enroll.c', 'gx-capture.c',
    dependencies: libfprint_private_dep)
gx_tod_probe = executable('test-gx-tod', 'test-probe.c',
    dependencies: libfprint_private_dep,
    c_args: ['-DGX_TOD_PROBE_TEST'])
MESON
cat > "$src/gx-test/meson.build" <<'MESON'
shared_module('gx-tod-probe', 'gxfp5a8b.c', 'tod-entry.c',
    c_args: ['-DGX_TOD_PROBE_TEST'],
    gnu_symbol_visibility: 'hidden',
    dependencies: libfprint_private_dep,
    install: false)
MESON
cat > "$src/gx-virtual/meson.build" <<'MESON'
shared_module('gx-virtual', '../test-enroll.c', '../gx-capture.c',
    c_args: ['-DGX_TOD_FIXTURE'],
    gnu_symbol_visibility: 'hidden',
    dependencies: libfprint_private_dep,
    install: false)
MESON
meson setup "$work/build" "$work/src" --wrap-mode=nodownload \
  -Dtod=true -Ddrivers=elanspi -Dintrospection=false -Ddoc=false \
  -Dinstalled-tests=false -Dudev_rules=disabled -Dudev_hwdb=disabled
ninja -C "$work/build" -j 4 libfprint/test-gx-tod libfprint/test-gx-tod-enroll \
    libfprint/gx-test/libgx-tod-probe.so libfprint/test-gx-loaded libfprint/gx-virtual/libgx-virtual.so
root="$work/build/libfprint"
probe="$root/test-gx-tod"
for module in "$root/gx-test/libgx-tod-probe.so" "$root/gx-virtual/libgx-virtual.so"; do
    exports=$(nm -D --defined-only --format=just-symbols "$module")
    if [[ $exports != fpi_tod_shared_driver_get_type ]]; then
        echo "Unexpected exports in $module" >&2
        exit 1
    fi
done
echo "PASS: only the TOD entry point is exported"
# Never instantiate FpContext or enumerate hardware. Use a fresh process per case.
env GX_EXPECT_EMPTY=1 FP_TOD_DRIVERS_DIR="$work/empty" timeout 10 "$probe"
echo "PASS: empty TOD directory"
env -u GX_EXPECT_EMPTY FP_TOD_DRIVERS_DIR="$root/gx-test" LD_BIND_NOW=1 timeout 10 "$probe"
echo "PASS: GXFP5A8B module loaded, mock device rejected"
env FP_TOD_DRIVERS_DIR="$work/empty" timeout 20 "$root/test-gx-tod-enroll"
echo "PASS: synthetic enrollment and comparison on TOD library"

# Only the isolated virtual module may run the enrollment scenario.
mkdir "$work/mixed"
ln -s "$root/gx-test/libgx-tod-probe.so" "$root/gx-virtual/libgx-virtual.so" "$work/mixed/"
for dir in "$work/empty" "$root/gx-test" "$work/mixed"; do
    rc=0
    env FP_TOD_DRIVERS_DIR="$dir" timeout 10 "$root/test-gx-loaded" || rc=$?
    if [[ $rc != 2 ]]; then
        echo "Unexpected fixture selection result: $rc" >&2
        exit 1
    fi
done
echo "PASS: rejected missing, non-virtual and mixed fixtures"
env FP_TOD_DRIVERS_DIR="$root/gx-virtual" LD_BIND_NOW=1 timeout 20 "$root/test-gx-loaded"
echo "PASS: enrollment and comparison through dynamically loaded virtual TOD device"
