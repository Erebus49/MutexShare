#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
bash tools/setup.sh
JOBS="${JOBS:-4}" bash tools/build-yosys.sh
bash tools/build-plugin.sh
bash tools/build-large.sh
