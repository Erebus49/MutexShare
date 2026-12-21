#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source env.sh
mkdir -p build
export CPLUS_INCLUDE_PATH="$MS_ROOT/deps/usr/include:$MS_ROOT/deps/usr/include/x86_64-linux-gnu"
export LIBRARY_PATH="$MS_ROOT/deps/usr/lib/x86_64-linux-gnu"
local/bin/yosys-config --build build/large_arith.so src/large_arith.cc
local/bin/yosys -QT -m ./build/large_arith.so -p "help pack_compressors"
