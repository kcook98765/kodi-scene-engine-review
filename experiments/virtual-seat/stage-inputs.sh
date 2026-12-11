#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Fetch public build inputs only. Runtime tests run in a disconnected namespace.
set -euo pipefail
umask 077
source "$(dirname -- "$0")/paths.sh"
mkdir -p "$work"
cd "$work"
mkdir -p inputs/debs inputs/headers

fetch() {
  local relative=$1 checksum=$2 destination=$3
  if [[ ! -f "$destination" ]]; then
    curl -q --proto '=https' --proto-redir '=https' -fLsS --max-time 40 "https://archive.ubuntu.com/ubuntu/$relative" \
      -o "$destination.part"
    printf '%s  %s\n' "$checksum" "$destination.part" | sha256sum -c -
    mv -- "$destination.part" "$destination"
  fi
  printf '%s  %s\n' "$checksum" "$destination" | sha256sum -c -
}

fetch pool/universe/w/weston/weston_13.0.0.orig.tar.xz \
  52ff1d4aa2394a2e416c85a338b627ce97fa71d43eb762fd4aaf145d36fc795a \
  inputs/weston_13.0.0.orig.tar.xz
# Extract from verified archives each time; a stale tree in a previous staging
# directory must not silently replace the upstream test sources.
tar -xJf inputs/weston_13.0.0.orig.tar.xz -C inputs

# Ubuntu 24.04 release index. The host toolchain is unchanged.
while read -r checksum relative; do
  archive="inputs/debs/${relative##*/}"
  fetch "$relative" "$checksum" "$archive"
  dpkg-deb -x "$archive" inputs/headers
done <<'PINS'
9562788fd1d795f703bac4c50187b08071521d58c113b18d598df82e0ebe7ff6 pool/main/w/wayland/libwayland-bin_1.22.0-2.1build1_amd64.deb
7e03d8f017d364c7e08d3e294f53ec993e9ffd71e4975cbad11ad07f55047ebe pool/main/w/wayland/libwayland-dev_1.22.0-2.1build1_amd64.deb
e2e8dca700dfa69f8b5f80df5ba5db2090b0cd5cd497a4351e82f5ada5dc94e8 pool/main/p/pixman/libpixman-1-dev_0.42.2-1build1_amd64.deb
ded615d95e57458d48c65d85c4baf92b0c76f4d7859d47101b1ed46948da7d3f pool/universe/w/weston/libweston-13-dev_13.0.0-4build3_amd64.deb
e0b2b61efbadc516303d3bf27ee7b397cfbff120a178f938dd6570d5b53bc359 pool/main/libx/libxkbcommon/libxkbcommon-dev_1.6.0-1build1_amd64.deb
PINS
