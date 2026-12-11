#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Source from an entry point before changing its working directory.
fixture=$(realpath -- "$(dirname -- "${BASH_SOURCE[0]}")")
repo=$(realpath -- "$fixture/../..")
work=$(realpath -m -- "${KSE_SEAT_WORK:-$repo/.work/virtual-seat-replay}")
case "$work" in
  "$repo/.work/"*) ;;
  *) printf 'KSE_SEAT_WORK must resolve to a dedicated directory under %s/.work\n' "$repo" >&2; exit 2 ;;
esac

required_dir() {
  local name=$1
  if [[ -z "${!name:-}" || ! -d "${!name}" ]]; then
    printf '%s must name an existing local directory\n' "$name" >&2
    return 2
  fi
  realpath -- "${!name}"
}
