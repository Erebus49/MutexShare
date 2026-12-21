# Source from Bash to work on the local build. No system configuration changes.
export MS_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
export PATH="$MS_ROOT/local/bin:$MS_ROOT/deps/usr/bin:$PATH"
export LD_LIBRARY_PATH="$MS_ROOT/deps/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export BISON_PKGDATADIR="$MS_ROOT/deps/usr/share/bison"
export M4="$MS_ROOT/deps/usr/bin/m4"
