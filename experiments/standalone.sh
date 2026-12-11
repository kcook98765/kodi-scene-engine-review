#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD/.work/standalone"
run=${1:?Pass a new disposable directory under .work/standalone}
scenario=${2:-diagnostic}
backend=${3:-wayland}
case "$backend" in x11|wayland) ;; *) exit 2 ;; esac
[[ "$run" =~ ^[a-z0-9-]+$ ]]
case "$scenario" in diagnostic|diagnostic-menu|download|apps|apps-populated|import-probe|bridge|blender|install|install-populated|repeat|shutdown|removal-probe|remove|menu-probe|menu|walkthrough|pause|display-loss|recovery) ;; *) exit 2 ;; esac
umask 077
run="$root/$run"
mkdir "$run"
mkdir -p "$run/home" "$run/xdg" "$run/profile/addons" "$run/profile/userdata/keymaps"
if [[ "$scenario" == install || "$scenario" == install-populated ]]; then
  : "${KSE_PACKAGES:?Pass the manifest-verified ZIP package directory}"
fi
if [[ -n ${KSE_PACKAGES:-} ]]; then
  python3 experiments/stage-packages.py "$KSE_PACKAGES" "$run/profile/addons" "$scenario" > "$run/packages.txt"
else
  ids=(game.kodiscene)
  if [[ "$scenario" != diagnostic && "$scenario" != diagnostic-menu && "$scenario" != removal-probe && "$scenario" != remove ]]; then
    ids+=(script.module.kodiscene script.kodiscene.playground script.kodiscene.gallery)
  fi
  for id in "${ids[@]}"; do
    cp -a "addon/$id" "$run/profile/addons/$id"
  done
  cp build/game.kodiscene/game.kodiscene.so "$run/profile/addons/game.kodiscene/"
fi
if [[ "$scenario" == bridge ]]; then
  python3 tests/fixtures.py "$run/fixtures"
fi
if [[ "$scenario" == blender ]]; then
  : "${KSE_BLENDER_GLB:?Pass a Blender GLB fixture produced by experiments/blender-export.py}"
  mkdir "$run/fixtures"
  install -m 0600 -- "$KSE_BLENDER_GLB" "$run/fixtures/blender.glb"
fi
if [[ -n ${KSE_CACHED_SCENES_FROM:-} ]]; then
  [[ "$KSE_CACHED_SCENES_FROM" =~ ^[a-z0-9-]+$ ]]
  for scene in playground gallery; do
    cache="profile/userdata/addon_data/script.kodiscene.$scene/scene-cache/scene.gltf"
    previous="$root/$KSE_CACHED_SCENES_FROM/$cache"
    cmp "$previous" "assets/$scene.gltf"
    install -D -m 0600 -- "$previous" "$run/$cache"
    chmod 0700 -- "$(dirname "$run/$cache")"
  done
fi
if [[ "$scenario" == recovery ]]; then
  : "${KSE_RECOVERY_FROM:?Pass a completed disposable display-loss run name}"
  [[ "$KSE_RECOVERY_FROM" =~ ^[a-z0-9-]+$ ]]
  previous="$root/$KSE_RECOVERY_FROM/profile/userdata/addon_data/game.kodiscene/sessions"
  grep -q 'Exception in Wayland message pump, exiting' "$root/$KSE_RECOVERY_FROM/profile/temp/kodi.log"
  target="$run/profile/userdata/addon_data/game.kodiscene"
  mkdir -p "$target"
  cp -a "$previous" "$target/sessions"
fi
if [[ "$scenario" == apps-populated || "$scenario" == import-probe || "$scenario" == walkthrough || "$scenario" == menu || "$scenario" == download || "$scenario" == install-populated ]]; then
  python3 experiments/fixture-library.py "$run/home/fixture" --ffmpeg "${KSE_FFMPEG:-ffmpeg}"
fi
cat > "$run/profile/userdata/guisettings.xml" <<'SETTINGS'
<settings version="2">
  <setting id="services.esenabled">false</setting>
  <setting id="services.webserver">false</setting>
  <setting id="services.upnp">false</setting>
  <setting id="gamesgeneral.showosdhelp">false</setting>
</settings>
SETTINGS
cat > "$run/profile/userdata/keymaps/kse-test.xml" <<'KEYS'
<keymap><global><keyboard>
  <f1>InstallAddon(script.kodiscene.playground)</f1>
  <f2>InstallAddon(script.kodiscene.gallery)</f2>
  <f3>RunScript(/experiments/blender-qualification.py)</f3>
  <f4>ActivateWindow(Programs,addons://sources/executable/,return)</f4>
  <f5>RunScript(/experiments/enable-disposable.py)</f5>
  <f6>RunAddon(game.kodiscene)</f6>
  <f7>RunAddon(script.kodiscene.playground)</f7>
  <f8>RunAddon(script.kodiscene.gallery)</f8>
  <f9>Quit</f9>
  <f10>ActivateWindow(MediaSettings,videolibrary.import)</f10>
  <f11>RunScript(/experiments/bridge-qualification.py)</f11>
  <f12>ActivateWindow(AddonBrowser,addons://user/category.standalonegames,return)</f12>
  <f>UpdateAddonRepos</f>
  <g>ActivateWindow(Games,addons://sources/game/,return)</g>
</keyboard></global></keymap>
KEYS
capture_mount=()
if [[ "$scenario" == walkthrough ]]; then
  : "${KSE_CAPTURE_TOOLKIT:?Pass an existing FFmpeg tool tree with bin and lib directories}"
  capture_mount=(--ro-bind "$KSE_CAPTURE_TOOLKIT" /capture)
fi
repository_mount=()
if [[ "$scenario" == install || "$scenario" == install-populated ]]; then
  repository_mount=(--ro-bind "$run/offline-feed" /test/offline-feed)
fi
scene_mount=()
if [[ "$scenario" == download ]]; then
  mkdir "$run/tls"
  openssl req -x509 -newkey rsa:2048 -sha256 -days 2 -nodes -subj '/CN=127.0.0.1' \
    -addext 'subjectAltName=IP:127.0.0.1' -keyout "$run/tls/key.pem" -out "$run/tls/cert.pem" \
    > "$run/tls/setup.log" 2>&1
  scene_mount=(--ro-bind "$PWD/assets" /scene-fixture --setenv SSL_CERT_FILE /test/tls/cert.pem)
fi
exec bwrap --unshare-all --die-with-parent --clearenv \
  --ro-bind /usr /usr --ro-bind /lib /lib --ro-bind /lib64 /lib64 --ro-bind /bin /bin \
  --ro-bind /etc/fonts /etc/fonts --ro-bind /etc/passwd /etc/passwd --ro-bind /etc/group /etc/group \
  --dev /dev --proc /proc --tmpfs /tmp \
  --ro-bind "$root/tools" /toolkit --ro-bind "$root/checkout/app-current/files" /app \
  --ro-bind "$root/checkout/platform/files" /opt/fdo --ro-bind "$root/checkout/gl/files" /opt/mesa \
  --ro-bind "$PWD/experiments" /experiments --bind "$run" /test --chdir /test "${capture_mount[@]}" "${repository_mount[@]}" "${scene_mount[@]}" \
  --setenv PATH /usr/bin:/bin --setenv HOME /test/home --setenv XDG_RUNTIME_DIR /test/xdg \
  --setenv LANG C.UTF-8 --setenv DISPLAY :77 --setenv KODI_DATA /test/profile \
  --setenv KODI_HOME /app/share/kodi --setenv KODI_BIN_HOME /app/lib/kodi \
  --setenv LIBGL_ALWAYS_SOFTWARE 1 --setenv LP_NUM_THREADS 2 \
  /bin/bash /experiments/standalone-inner.sh "$scenario" "$backend"
