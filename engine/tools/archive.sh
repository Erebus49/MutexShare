#!/usr/bin/env bash
# Build a source-only archive. No machine configuration, local Git metadata,
# cached binary dependencies, upstream fixtures or previously compiled objects.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build artifacts
test "$(git -C yosys rev-parse HEAD)" = fee39a3284c90249e1d9684cf6944ffbbcbb8f90
test "$(git -C yosys/libs/cxxopts rev-parse HEAD)" = 4bf61f08697b110d9e3991864650a405b3dd515d
python3 - <<'PY'
from pathlib import Path
import subprocess, tarfile, tempfile, shutil
with tempfile.TemporaryDirectory(dir='build') as t:
    out=Path(t)/'yosys-mutex'
    out.mkdir()
    for name in ['src','tests','tools','reports','lock']:
        shutil.copytree(name,out/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in ['Makefile','README.md','V2.md','LARGE.md','env.sh','yosys-ms','.gitignore']:
        shutil.copy2(name,out/name)
    for repo in ['yosys','yosys/libs/cxxopts']:
        target=out/repo
        target.mkdir(parents=True,exist_ok=True)
        source=subprocess.check_output(['git','-C',repo,'archive','--format=tar','HEAD'])
        subprocess.run(['tar','-xf','-','-C',target],input=source,check=True)
        (target/'.gitcommit').write_bytes(subprocess.check_output(['git','-C',repo,'rev-parse','HEAD']))
    assert (out/'yosys/COPYING').exists() and (out/'yosys/libs/cxxopts/LICENSE').exists()
    assert (out/'yosys/libs/cxxopts/include/cxxopts.hpp').exists()
    with tarfile.open('artifacts/yosys-mutex-v0.52-v3-src.tar.gz','w:gz') as tf: tf.add(out,arcname=out.name)
PY
(cd artifacts && sha256sum *-src.tar.gz > SHA256SUMS)
