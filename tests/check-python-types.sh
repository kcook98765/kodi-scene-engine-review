#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd "$(dirname "$0")/.."

addons=$(realpath -e "${1:-addon}")
sdk="$addons/script.module.kodiscene/lib"
mypy=${KSE_MYPY:-mypy}
options=(--explicit-package-bases --check-untyped-defs --no-incremental --cache-dir /dev/null)

MYPYPATH="$sdk" "$mypy" "${options[@]}" "$sdk"
for id in script.kodiscene.playground script.kodiscene.gallery; do
  app="$addons/$id"
  MYPYPATH="$sdk:$app" "$mypy" "${options[@]}" "$app"
done
