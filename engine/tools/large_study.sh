#!/usr/bin/env bash
# Use a new extraction for a changed implementation. Existing runs resume from cache.
set -euo pipefail
cd "$(dirname "$0")/.."
source ./env.sh
j="${JOBS:-4}"
[[ "$j" =~ ^[1-9][0-9]*$ ]] || exit 1
refjobs=$(( j / 4 ))
if (( refjobs == 0 )); then refjobs=1; fi
sha256sum -c --quiet lock/scale/method.sha256
python3 tools/large_scan.py -j "$j"
python3 tools/large_reference.py --group top100 -j "$refjobs"
python3 tools/large_map.py --group train -j "$j" --modes pack_native pack_partial pack_booth_native pack_tree_native pack_tree_partial pack_tree_guard
python3 tools/large_map.py --group top100 -j "$j" --modes pack_heap_tree_guard pack_heap_tree_native pack_heap_tree_partial
python3 tests/large_formal.py -j "$j"
python3 tests/large_cells.py
python3 tests/large_bits.py -j "$j"
python3 tools/large_report.py -j "$j"
python3 tools/large_map.py --group top100 -j "$j" --modes pack_heap pack_heap_tree
python3 tests/large_bits.py --controls -j "$j"
python3 tools/large_ablation.py -j "$j"
