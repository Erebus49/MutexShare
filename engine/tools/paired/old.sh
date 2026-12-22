#!/bin/bash
set -euo pipefail
source "$(cd "$(dirname "$0")/../.." && pwd -P)/env.sh"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
exec python3 -B "$MS_ROOT/tools/paired/old.py" "$@"
