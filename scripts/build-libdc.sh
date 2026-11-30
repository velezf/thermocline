#!/usr/bin/env bash
# Build Subsurface's libdivecomputer fork into vendor/libdc-install (gitignored).
# macOS needs: brew install autoconf automake libtool pkg-config
# Linux needs: autoconf automake libtool pkg-config build-essential
set -euo pipefail

# Pinned commit of https://github.com/subsurface/libdc (branch Subsurface-DS9).
LIBDC_COMMIT="dbf9fc7e512dbba981a613bd277c12b40ad4ae48"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/vendor/libdc"
PREFIX="$ROOT/vendor/libdc-install"

if [ ! -d "$SRC/.git" ]; then
  git clone https://github.com/subsurface/libdc.git "$SRC"
fi
git -C "$SRC" fetch --quiet origin "$LIBDC_COMMIT" || true
git -C "$SRC" checkout --quiet "$LIBDC_COMMIT"

cd "$SRC"
autoreconf --install
./configure --prefix="$PREFIX" --disable-examples --without-libusb --without-hidapi --without-bluez
make -j"$( (command -v nproc >/dev/null && nproc) || sysctl -n hw.ncpu)"
make install

# Test each name: macOS builds only the .dylib and Linux only the .so, so `ls` of both
# would always fail one and, under pipefail, end the script silently.
lib=""
for candidate in "$PREFIX/lib/libdivecomputer.dylib" "$PREFIX/lib/libdivecomputer.so"; do
  if [ -f "$candidate" ]; then lib="$candidate"; break; fi
done
if [ -z "$lib" ]; then
  echo "build finished but no libdivecomputer shared library in $PREFIX/lib" >&2
  exit 1
fi
echo "libdivecomputer ready: $lib"
