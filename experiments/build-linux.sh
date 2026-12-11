#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd "$(dirname "$0")/.."
: "${KSE_KODI_SOURCE:=$PWD/.work/upstream/xbmc-d686683a55d50e576dd282f53fb2bf9914931b38}"
: "${KSE_ZIG:=$PWD/.work/tools/zig-x86_64-linux-0.15.2/zig}"
: "${KSE_CPU_SET:=0-3}"
: "${KSE_OUTPUT:=$PWD/build/game.kodiscene/game.kodiscene.so}"
export ZIG_GLOBAL_CACHE_DIR="$PWD/.work/zig-global"
export ZIG_LOCAL_CACHE_DIR="$PWD/.work/zig-local"
headers="$KSE_KODI_SOURCE/xbmc/addons/kodi-dev-kit/include"
mkdir -p "$(dirname "$KSE_OUTPUT")"
exec taskset -c "$KSE_CPU_SET" "$KSE_ZIG" c++ -target x86_64-linux-gnu.2.34 -O2 \
    -std=c++20 -fPIC -fvisibility=hidden -fstack-protector-strong -D_FORTIFY_SOURCE=2 \
    -ffile-prefix-map="$PWD"=/usr/src/kodi-scene-engine \
    -ffile-prefix-map="$KSE_KODI_SOURCE"=/usr/src/kodi-piers \
    -shared -Wl,-z,defs,-z,now,-z,relro,-z,noexecstack,--strip-debug,--version-script=native/exports.map \
    -DBUILD_KODI_ADDON -DADDON_INSTANCE_VERSION_GAME_USED \
    -isystem "$headers" -isystem third_party -Wall -Wextra \
    native/game.cpp native/renderer.cpp native/scene.cpp native/session.cpp -o "$KSE_OUTPUT"
