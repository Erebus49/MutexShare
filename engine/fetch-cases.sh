#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
revision=6a75068034c4ce3b7b8b01d86b9361babff54ca2
if [[ ! -e cases ]]; then
    git init -q cases
    git -C cases remote add origin https://github.com/tianchen5246/MutexShare-Case-Set.git
    git -C cases fetch --depth=1 origin "$revision"
    git -C cases checkout -q --detach FETCH_HEAD
fi
if [[ -e cases/.git ]]; then test "$(git -C cases rev-parse HEAD)" = "$revision"; fi
sha256sum -c --quiet lock/inputs.sha256
