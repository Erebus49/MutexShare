#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source ./env.sh
export PKG_CONFIG_PATH="$MS_ROOT/deps/usr/lib/x86_64-linux-gnu/pkgconfig"
export PKG_CONFIG_SYSROOT_DIR="$MS_ROOT/deps"
export CPLUS_INCLUDE_PATH="$MS_ROOT/deps/usr/include:$MS_ROOT/deps/usr/include/x86_64-linux-gnu"
export LIBRARY_PATH="$MS_ROOT/deps/usr/lib/x86_64-linux-gnu"
case "$MS_ROOT" in *" "*) echo "Please build in a path without spaces" >&2; exit 1;; esac
opts=(CONFIG=gcc OPT_LEVEL="-O2 -g0" PREFIX="$MS_ROOT/local" TCL_VERSION=tcl8.6
      TCL_INCLUDE="$MS_ROOT/deps/usr/include/tcl8.6" ABCEXTERNAL="$MS_ROOT/deps/usr/bin/yosys-abc"
      LINKFLAGS="-Wl,-rpath,$MS_ROOT/deps/usr/lib/x86_64-linux-gnu -rdynamic")
mkdir -p build/core local
cd build/core
make -f "$MS_ROOT/yosys/Makefile" -j"${JOBS:-5}" "${opts[@]}" all
make -f "$MS_ROOT/yosys/Makefile" "${opts[@]}" install
"$MS_ROOT/local/bin/yosys" -V
