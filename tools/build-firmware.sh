#!/usr/bin/env bash
# Build as a normal user in the devShell. No device I/O.
set -euo pipefail
cd "$(dirname "$0")/../driver"
mkdir -p .build
tmp=$(mktemp .build/gx-fw.XXXXXX)
trap 'rm -f "$tmp"' EXIT
cc -std=gnu11 -Wall -Wextra -Werror -O2 -fPIC -shared -Wl,-z,defs \
   -ffunction-sections -Wl,--gc-sections -fvisibility=hidden \
   gx-transport.c gx-linux.c -I. ../tools/firmware-entry.c -o "$tmp" \
   $(pkg-config --cflags --libs gio-2.0 'libgpiod >= 2')
mv -f "$tmp" .build/gx-fw.so
