#!/usr/bin/env bash
# Local dependency installation for Ubuntu 26.04 amd64. Never invokes sudo.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p deps/pkgs build reports logs local
test "$(dpkg --print-architecture)" = amd64 || { echo 'Locked dependencies require Linux amd64' >&2; exit 1; }
sha256sum --quiet -c lock/yosys.sha256
if [[ ! -e yosys ]]; then tar -xzf vendor/yosys-0.52.tar.gz; fi
test "$(cat yosys/.gitcommit)" = fee39a3284c90249e1d9684cf6944ffbbcbb8f90
test "$(cat yosys/libs/cxxopts/.gitcommit)" = 4bf61f08697b110d9e3991864650a405b3dd515d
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
