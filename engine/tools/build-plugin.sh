#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source ./env.sh
mkdir -p build
export CPLUS_INCLUDE_PATH="$MS_ROOT/deps/usr/include:$MS_ROOT/deps/usr/include/x86_64-linux-gnu"
export LIBRARY_PATH="$MS_ROOT/deps/usr/lib/x86_64-linux-gnu"
"$MS_ROOT/local/bin/yosys-config" --build build/mutex_share.so src/mutex_share.cc
"$MS_ROOT/local/bin/yosys" -Q -T -m ./build/mutex_share.so -p 'help mutex_share'
