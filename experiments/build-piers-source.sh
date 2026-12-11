#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

run=${1:?Pass a new run name for .work/piers-source/}
[[ "$run" =~ ^[a-z0-9][a-z0-9-]*$ ]] || { printf 'Use a lowercase run name\n' >&2; exit 2; }
: "${KSE_JOBS:=4}" "${KSE_CPU_SET:=0-3}"
[[ "$KSE_JOBS" =~ ^[1-4]$ ]] || { printf 'Use between one and four build jobs\n' >&2; exit 2; }
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || { printf 'This replay targets Linux x86-64\n' >&2; exit 2; }

revision=7897462f7ca46d893510ded3104aa73a95c07375
kodi=$(realpath -e "${KSE_PIERS_SOURCE:-.work/upstream/xbmc-$revision}")
(cd "$kodi" && sha256sum -c --strict <<'PINS'
eb1ec478ba5366a15dff4fff9c7ac4192a15df88c337754984ba49c77110e9e9  version.txt
a0f5f2ed92ce3ed0d1a2fc8fa6e881f09a23e7ca8af4783b8f36867617fd9a92  cmake/addons/CMakeLists.txt
3073a46edf19341d50794a48a4b0ea1f91b5ab99e679c91aaa006f4ecbbb3ede  xbmc/addons/kodi-dev-kit/include/kodi/versions.h
PINS
)
cmake=$(realpath -e "$(command -v "${KSE_CMAKE:-cmake}")")
ninja=$(realpath -e "$(command -v "${KSE_NINJA:-ninja}")")
KSE_ZIG=$(realpath -e "${KSE_ZIG:-.work/tools/zig-x86_64-linux-0.15.2/zig}")
export KSE_ZIG KSE_NINJA="$ninja" CMAKE_BUILD_PARALLEL_LEVEL="$KSE_JOBS"
export ZIG_GLOBAL_CACHE_DIR="$PWD/.work/zig-global" ZIG_LOCAL_CACHE_DIR="$PWD/.work/zig-local"

mkdir -p .work/piers-source
work="$PWD/.work/piers-source/$run"
mkdir "$work"
mkdir -p "$work/defs/game.kodiscene"
printf 'game.kodiscene file://%s\n' "$PWD" > "$work/defs/game.kodiscene/game.kodiscene.txt"
printf 'linux\n' > "$work/defs/game.kodiscene/platforms.txt"
{
  printf 'Expected Piers source revision %s\n' "$revision"
  printf 'Source checkout %s\nCompiler CPU affinity %s, jobs %s\n' "$kodi" "$KSE_CPU_SET" "$KSE_JOBS"
  "$cmake" --version
  "$ninja" --version
  "$KSE_ZIG" version
} | tee "$work/tools.log"

taskset -c "$KSE_CPU_SET" "$cmake" -S "$kodi/cmake/addons" -B "$work/build" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/zig-linux-x86_64.cmake" \
  -DCORE_SOURCE_DIR="$kodi" -DADDONS_DEFINITION_DIR="$work/defs" -DADDONS_TO_BUILD=game.kodiscene \
  -DCMAKE_INSTALL_PREFIX="$work/install" -DPACKAGE_ZIP=ON -DPACKAGE_DIR="$work/packages" \
  2>&1 | tee "$work/configure.log"
taskset -c "$KSE_CPU_SET" "$cmake" --build "$work/build" --target package-addons \
  2>&1 | tee "$work/build.log"

shopt -s nullglob
archives=("$work/packages/game.kodiscene+linux/"*.zip)
(( ${#archives[@]} == 1 )) || { printf 'Expected one native CPack package\n' >&2; exit 1; }
(cd "$(dirname "${archives[0]}")" && sha256sum -- "$(basename "${archives[0]}")") | tee "$work/SHA256SUMS"
printf 'Piers source package %s\n' "${archives[0]}"
