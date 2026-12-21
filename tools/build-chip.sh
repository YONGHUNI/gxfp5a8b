#!/usr/bin/env bash
# Build only. The guarded Python command is the sole supported entry point.
set -euo pipefail
cd "$(dirname "$0")/../driver"
mkdir -p .build
tmp=$(mktemp .build/gx-chip.XXXXXX)
trap 'rm -f "$tmp"' EXIT
cc -std=gnu11 -Wall -Wextra -Werror -O2 -ffunction-sections -Wl,--gc-sections \
   gx-transport.c gx-linux.c -I. ../tools/chip-entry.c -o "$tmp" \
   $(pkg-config --cflags --libs gio-2.0 'libgpiod >= 2')
mv -f "$tmp" .build/gx-chip
