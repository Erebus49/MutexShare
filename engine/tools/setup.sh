#!/usr/bin/env bash
# Local dependency installation for Ubuntu 26.04 amd64. Never invokes sudo.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p deps/pkgs build reports logs local
test "$(dpkg --print-architecture)" = amd64 || { echo 'Locked dependencies require Linux amd64' >&2; exit 1; }
clone_at() {
    local repo="$1" url="$2" ref="$3"
    if [[ ! -e "$repo/.git" && -s "$repo/.gitcommit" && "$(cat "$repo/.gitcommit")" == "$ref" ]]; then
        return
    fi
    if [[ ! -e "$repo" ]]; then
        git init -q -b codex/upstream "$repo"
        git -C "$repo" remote add origin "$url"
        git -C "$repo" fetch --depth=1 origin "$ref"
        git -C "$repo" checkout --detach FETCH_HEAD
    fi
    if [[ "$(git -C "$repo" rev-parse HEAD)" != "$ref" ]]; then
        echo "$repo has a different revision. Existing work left untouched." >&2
        exit 1
    fi
}
clone_at yosys https://github.com/YosysHQ/yosys.git fee39a3284c90249e1d9684cf6944ffbbcbb8f90
clone_at cases https://github.com/tianchen5246/MutexShare-Case-Set.git 6a75068034c4ce3b7b8b01d86b9361babff54ca2
if [[ ! -f yosys/libs/cxxopts/include/cxxopts.hpp ]]; then
    git -C yosys submodule update --init --depth 1 libs/cxxopts
fi
if [[ -e yosys/libs/cxxopts/.git ]]; then
    cxx_rev=$(git -C yosys/libs/cxxopts rev-parse HEAD)
else
    cxx_rev=$(cat yosys/libs/cxxopts/.gitcommit)
fi
test "$cxx_rev" = 4bf61f08697b110d9e3991864650a405b3dd515d
(
    root=$PWD
    cd deps/pkgs
    if ! sha256sum -c --quiet "$root/lock/packages.sha256" 2>/dev/null; then
        mapfile -t packages < "$root/lock/ubuntu-26.04-amd64.txt"
        apt-get download "${packages[@]}"
    fi
    sha256sum -c --quiet "$root/lock/packages.sha256"
    while read -r hash package; do dpkg-deb -x "$package" "$root/deps"; done < "$root/lock/packages.sha256"
)
if [[ ! -e deps/usr/x86_64-linux-gnu ]]; then ln -s lib/x86_64-linux-gnu deps/usr/x86_64-linux-gnu; fi
pc=deps/usr/lib/x86_64-linux-gnu/pkgconfig/tcl.pc
if [[ ! -e "$pc" ]]; then ln -s tcl8.6.pc "$pc"; fi
# If the locked Tcl binary needs newer glibc, use the local Tcl 8.6 ABI.
tcl=deps/usr/lib/x86_64-linux-gnu/libtcl8.6.so
if [[ -f /usr/lib/x86_64-linux-gnu/libtcl8.6.so && ! -L "$tcl" ]] &&
   ldd "$tcl" 2>&1 | grep 'GLIBC_.*not found' >/dev/null; then
    mv "$tcl" "$tcl.locked"
    ln -s /usr/lib/x86_64-linux-gnu/libtcl8.6.so "$tcl"
fi
echo "Sources and dependencies ready in $PWD"
