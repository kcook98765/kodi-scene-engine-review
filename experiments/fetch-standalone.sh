#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD/.work/standalone"
mkdir -p "$root/checkout" "$root/gnupg"
chmod 700 "$root/gnupg"
export GNUPGHOME="$root/gnupg"
export LD_LIBRARY_PATH="$root/tools/usr/lib/x86_64-linux-gnu"
ost="$root/tools/usr/bin/ostree"
app=615232999ba213caf77fa40f3960625ba997c951bd02741839ae9ff579f6e077
platform=92659297ffdb4f9f14dd1562bd919b48160b0dc42c99653dcfc0688096af41df
gl=badc1097c419e73781cf098413ffa8e7bf7db3528572c11712265b9193921842
if [[ ! -e "$root/repo/config" ]]; then
  curl -fL --max-time 20 https://dl.flathub.org/repo/flathub.gpg -o "$root/flathub.gpg"
  (
    cd "$root"
    printf '%s\n' '8bdc20abc4e19c0796460beb5bfe0e7aa4138716999e19c6f2dbdd78cc41aeaa  flathub.gpg' | sha256sum --check
  )
  "$ost" --repo="$root/repo" init --mode=archive
  "$ost" --repo="$root/repo" remote add --gpg-import="$root/flathub.gpg" --set=gpg-verify=true --set=gpg-verify-summary=true beta https://dl.flathub.org/beta-repo/
  "$ost" --repo="$root/repo" remote add --gpg-import="$root/flathub.gpg" --set=gpg-verify=true --set=gpg-verify-summary=true stable https://dl.flathub.org/repo/
fi
for component in \
    "app-current beta app/tv.kodi.Kodi/x86_64/beta $app" \
    "platform stable runtime/org.freedesktop.Platform/x86_64/26.08 $platform" \
    "gl stable runtime/org.freedesktop.Platform.GL.default/x86_64/26.08 $gl"; do
  read -r role remote ref commit <<< "$component"
  if [[ ! -d "$root/checkout/$role" ]]; then
    timeout 650s "$ost" --repo="$root/repo" pull --depth=0 \
      --http-header=User-Agent=Kodi-Lab-reviewed-OSTree "$remote" "$ref@$commit"
    "$ost" --repo="$root/repo" checkout --user-mode "$commit" "$root/checkout/$role"
  fi
  "$ost" --repo="$root/repo" show --gpg-verify-remote="$remote" "$commit"
done
"$ost" --repo="$root/repo" fsck
(
  cd "$root/checkout"
  sha256sum --check <<'DIGESTS'
b0c0287f2dc9bc483c2029f6c5676d251f7958d15b4157ffd347ada2aea45f7a  app-current/files/lib/kodi/kodi.bin
0ab22b227c5658600cb197ea0463e6735355d0adcd92303ba7d89c6a367758fc  platform/metadata
8802a8c0a93df4c521a62b9be924574c2c40bc8c03e48075387c795d308d781b  gl/metadata
DIGESTS
)
