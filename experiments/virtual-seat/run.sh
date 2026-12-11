#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
umask 077
source "$(dirname -- "$0")/paths.sh"
renderer=${1:?Expected software or radeon}
name=${2:?Expected a fresh run name}
suite=${3:-both}
[[ $# -le 3 && "$name" =~ ^[a-z0-9][a-z0-9-]{0,60}$ ]] || exit 2
case "$suite" in diagnostic|gallery|gallery-populated|both|install-both) ;; *) exit 2 ;; esac
cycles=1
if [[ "$suite" == both || "$suite" == install-both ]]; then cycles=${KSE_CYCLES:-2}; fi
[[ "$cycles" =~ ^[1-4]$ ]] || { printf 'KSE_CYCLES must be 1–4\n' >&2; exit 2; }
case "${KSE_OUTPUT:-1080p}" in
  720p) width=1280; height=720 ;;
  1080p) width=1920; height=1080 ;;
  *) printf 'KSE_OUTPUT must be 720p or 1080p\n' >&2; exit 2 ;;
esac

render_mount=()
case "$renderer" in
  software) ;;
  radeon)
    node=${KSE_RENDER_NODE:-/dev/dri/renderD128}
    if [[ ! "$node" =~ ^/dev/dri/renderD[0-9]+$ || ! -c "$node" || ! -r "$node" || ! -w "$node" ]]; then
      printf 'Radeon preflight blocked: %s must already be exposed and accessible\n' "$node" >&2
      exit 77
    fi
    render_mount=(--dev-bind "$node" "$node" --ro-bind /sys /sys)
    ;;
  *) exit 2 ;;
esac

weston_root=$(required_dir KSE_WESTON_ROOT)
kodi_app=$(required_dir KSE_KODI_APP)
platform=$(required_dir KSE_KODI_PLATFORM)
mesa=$(required_dir KSE_KODI_MESA)
feed=$(required_dir KSE_PACKAGE_FEED)
[[ -x "$work/build/send-seat-key" && -x "$work/build/launch-test-weston" && -f "$work/build/test-plugin.so" ]] || {
  printf 'Run build.sh before replay\n' >&2; exit 2
}
mkdir -p "$work/runs"
run="$work/runs/$name"
mkdir "$run"
mkdir -p "$run/home" "$run/xdg" "$run/profile/userdata/keymaps"
PYTHONDONTWRITEBYTECODE=1 python3 "$fixture/stage-profile.py" "$run/profile" "$suite" \
  "$kodi_app" "$feed" "$repo/assets" > "$run/packages.txt"
if [[ "$suite" == gallery-populated || "$suite" == both || "$suite" == install-both ]]; then
  PYTHONDONTWRITEBYTECODE=1 python3 "$repo/experiments/fixture-library.py" "$run/home/fixture" \
    --ffmpeg "${KSE_FFMPEG:-ffmpeg}"
fi
cat > "$run/profile/userdata/guisettings.xml" <<'XML'
<settings version="2">
  <setting id="services.esenabled">false</setting>
  <setting id="services.webserver">false</setting>
  <setting id="services.upnp">false</setting>
  <setting id="gamesgeneral.showosdhelp">false</setting>
  <viewstates />
  <general><settinglevel>2</settinglevel></general>
</settings>
XML
bootstrap=enable.py
install_mounts=()
if [[ "$suite" == install-both ]]; then
  bootstrap=enable-repository.py
  install_mounts=(--ro-bind "$run/offline-feed" /test/offline-feed
                  --ro-bind "$fixture/../verify-installed.py" /experiments/verify-installed.py
                  --ro-bind "$repo/assets/playground.gltf" /scene-fixture/playground.gltf
                  --ro-bind "$repo/assets/gallery.gltf" /scene-fixture/gallery.gltf)
fi
cat > "$run/profile/userdata/keymaps/virtual-seat.xml" <<XML
<keymap><global><keyboard>
  <f5>RunScript(/fixture/$bootstrap)</f5>
  <f6>RunAddon(game.kodiscene)</f6>
  <f7>RunAddon(script.kodiscene.playground)</f7>
  <f8>RunAddon(script.kodiscene.gallery)</f8>
  <f9>Quit</f9>
  <f10>ActivateWindow(MediaSettings,videolibrary.import)</f10>
XML
if [[ "$suite" == install-both ]]; then
  cat >> "$run/profile/userdata/keymaps/virtual-seat.xml" <<'XML'
  <home>InstallAddon(script.kodiscene.playground)</home>
  <end>InstallAddon(script.kodiscene.gallery)</end>
XML
fi
printf '</keyboard></global></keymap>\n' >> "$run/profile/userdata/keymaps/virtual-seat.xml"

printf 'host netns %s\n' "$(readlink /proc/self/ns/net)" > "$run/namespaces.txt"
# Bound even a stuck client and leave the per-run receipt on failure.
timeout --kill-after=10s 240s bwrap --unshare-all --die-with-parent --clearenv \
  --ro-bind /usr /usr --ro-bind /lib /lib --ro-bind /lib64 /lib64 --ro-bind /bin /bin \
  --ro-bind /etc/fonts /etc/fonts --ro-bind /etc/passwd /etc/passwd --ro-bind /etc/group /etc/group \
  --dev /dev --proc /proc --tmpfs /tmp "${render_mount[@]}" \
  --ro-bind "$weston_root" /toolkit --ro-bind "$kodi_app" /app \
  --ro-bind "$platform" /opt/fdo --ro-bind "$mesa" /opt/mesa \
  --ro-bind "$fixture" /fixture --ro-bind "$work/build" /fixture-bin --bind "$run" /test --chdir /test \
  "${install_mounts[@]}" \
  --setenv PATH /usr/bin:/bin --setenv HOME /test/home --setenv XDG_RUNTIME_DIR /test/xdg \
  --setenv LANG C.UTF-8 --setenv WAYLAND_DISPLAY kse-test-seat --setenv KSE_PRIVATE_SEAT_FIXTURE 1 \
  --setenv KODI_DATA /test/profile --setenv KODI_HOME /app/share/kodi --setenv KODI_BIN_HOME /app/lib/kodi \
  --setenv LP_NUM_THREADS 2 --setenv PYTHONDONTWRITEBYTECODE 1 \
  /bin/bash /fixture/run-inner.sh "$renderer" "$suite" "$cycles" "$width" "$height"
PYTHONDONTWRITEBYTECODE=1 python3 "$fixture/summarize.py" "$run" "$renderer" "$suite" "$cycles" "$width" "$height" \
  > "$run/result.json"
printf 'PASS %s %s (%s cycle(s), %sx%s)\n' "$renderer" "$suite" "$cycles" "$width" "$height" | tee "$run/result.txt"
