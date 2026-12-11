#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
umask 077
source "$(dirname -- "$0")/paths.sh"
src="$work/inputs/weston-13.0.0"
headers="$work/inputs/headers/usr"
toolkit=$(required_dir KSE_WESTON_ROOT)/usr
westonlib="$toolkit/lib/x86_64-linux-gnu"
zig=$(command -v -- "${KSE_ZIG:-zig}")
zig=$(realpath -- "$zig")
[[ "$("$zig" version)" == 0.15.2 ]] || { printf 'Required Zig version: 0.15.2\n' >&2; exit 2; }
hostlib=/usr/lib/x86_64-linux-gnu
output="$work/build"
[[ -f "$westonlib/weston/libexec_weston.so.0" && -x "$headers/bin/wayland-scanner" ]] || {
  printf 'Set KSE_WESTON_ROOT to the staged Weston runtime and run stage-inputs.sh first\n' >&2
  exit 2
}
mkdir -p "$output" "$output/links"
export ZIG_GLOBAL_CACHE_DIR="$work/zig-global" ZIG_LOCAL_CACHE_DIR="$work/zig-local"

for name in wayland-server wayland-client; do
  ln -sfn "$hostlib/lib$name.so.0" "$output/links/lib$name.so"
done
ln -sfn "$westonlib/libweston-13.so.0" "$output/links/libweston-13.so"
ln -sfn "$westonlib/weston/libexec_weston.so.0" "$output/links/libexec_weston.so"

# The compiled upstream test module only needs GNU libc declarations and the
# matching installed headers. Its complete source and protocol are unmodified.
printf '#define _GNU_SOURCE 1\n' > "$output/config.h"
scanner="$headers/bin/wayland-scanner"
protocol="$src/protocol/weston-test.xml"
"$scanner" server-header "$protocol" "$output/weston-test-server-protocol.h"
"$scanner" client-header "$protocol" "$output/weston-test-client-protocol.h"
"$scanner" private-code "$protocol" "$output/weston-test-protocol.c"

allowed=$(sed -n 's/^Cpus_allowed_list:[[:space:]]*//p' /proc/self/status)
cpus=$(python3 - "$allowed" <<'PY'
import itertools
import sys

ranges = [list(map(int, group.split("-"))) for group in sys.argv[1].split(",")]
cpus = itertools.chain.from_iterable(range(group[0], group[-1] + 1) for group in ranges)
print(",".join(map(str, itertools.islice(cpus, 4))))
PY
)
cc=(taskset -c "$cpus" "$zig" cc -target x86_64-linux-gnu.2.34 -O2
    -I"$output" -isystem "$headers/include" -isystem "$headers/include/libweston-13"
    -isystem "$headers/include/pixman-1" -L"$output/links")
"${cc[@]}" -fPIC -shared -I"$src" -I"$src/libweston" -I"$src/compositor" \
  "$src/tests/weston-test.c" "$output/weston-test-protocol.c" \
  -lweston-13 -lexec_weston -lwayland-server -lpthread -Wl,-z,defs -o "$output/test-plugin.so"
"${cc[@]}" -I"$src" "$fixture/launch-test-weston.c" -lexec_weston -o "$output/launch-test-weston"
"${cc[@]}" -D_POSIX_C_SOURCE=200809L -Wall -Wextra -Werror "$fixture/send-seat-key.c" \
  "$output/weston-test-protocol.c" -lwayland-client -o "$output/send-seat-key"
sha256sum "$output/test-plugin.so" "$output/launch-test-weston" "$output/send-seat-key"
