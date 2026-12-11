#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd "$(dirname "$0")/.."
: "${KSE_ZIG:=$PWD/.work/tools/zig-x86_64-linux-0.15.2/zig}"
: "${KSE_CPU_SET:=0-3}"
export ZIG_GLOBAL_CACHE_DIR="$PWD/.work/zig-global"
export ZIG_LOCAL_CACHE_DIR="$PWD/.work/zig-local"
mkdir -p .work/tests
trial=$(mktemp -d "$PWD/.work/tests/native.XXXXXXXX")
python3 tests/fixtures.py "$trial/fixtures"
flags=()
if [[ ${KSE_SANITIZERS:-0} == 1 ]]; then
  flags+=(-fsanitize=address,undefined -fno-omit-frame-pointer)
fi
taskset -c "$KSE_CPU_SET" "$KSE_ZIG" c++ -std=c++20 -O1 -g -Wall -Wextra \
  "${flags[@]}" -isystem third_party -I native tests/native.cpp native/scene.cpp native/session.cpp \
  -o "$trial/native-test"
"$trial/native-test" "$trial/fixtures"
