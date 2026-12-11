#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
umask 077
ulimit -c 0
renderer=$1
suite=$2
cycles=$3
width=$4
height=$5
test ! -e /dev/uinput && test ! -d /dev/input
read -r host_namespace < namespaces.txt
fixture_namespace=$(readlink /proc/self/ns/net)
[[ "$host_namespace" != "host netns $fixture_namespace" ]]
printf 'fixture netns %s\n' "$fixture_namespace" >> namespaces.txt
mapfile -t interfaces < /proc/net/dev
for line in "${interfaces[@]:2}"; do [[ "$line" =~ ^[[:space:]]*lo: ]]; done
if [[ "$renderer" == software ]]; then
  export LIBGL_ALWAYS_SOFTWARE=1
  expected_renderer=llvmpipe
else
  expected_renderer='AMD Radeon'
fi

westonlib=/toolkit/usr/lib/x86_64-linux-gnu
export LD_LIBRARY_PATH="$westonlib:$westonlib/weston"
export WESTON_MODULE_MAP="headless-backend.so=$westonlib/libweston-13/headless-backend.so;gl-renderer.so=$westonlib/libweston-13/gl-renderer.so;kiosk-shell.so=$westonlib/weston/kiosk-shell.so;test-plugin.so=/fixture-bin/test-plugin.so"
/fixture-bin/launch-test-weston --no-config --socket=kse-test-seat --idle-time=0 \
  --backend=headless --shell=kiosk --renderer=gl --width="$width" --height="$height" \
  --modules=test-plugin.so > weston.log 2>&1 &
weston=$!
kodi=''
trap 'if [[ -n "$kodi" ]]; then kill "$kodi" 2>/dev/null || true; fi; if [[ -n $weston ]]; then kill "$weston" 2>/dev/null || true; fi' EXIT

for ((i=0; i<60; ++i)); do
  if [[ -S /test/xdg/kse-test-seat ]]; then break; fi
  kill -0 "$weston"
  sleep .1
done
[[ -S /test/xdg/kse-test-seat ]]
timeout 10s /fixture-bin/send-seat-key probe > input.txt
grep -Eq 'weston 13\.0\.0$' weston.log
grep -Eq "GL renderer: .*$expected_renderer" weston.log

env -u LD_LIBRARY_PATH PYTHONHOME=/opt/fdo \
  PYTHONPATH=/app/lib/python3.14/site-packages:/opt/fdo/lib/python3.14/site-packages \
  GCONV_PATH=/opt/fdo/lib/x86_64-linux-gnu/gconv LIBGL_DRIVERS_PATH=/opt/mesa/lib/dri \
  __EGL_VENDOR_LIBRARY_FILENAMES=/opt/mesa/share/glvnd/egl_vendor.d/50_mesa.json \
  PULSE_SERVER=none FONTCONFIG_PATH=/etc/fonts WAYLAND_DEBUG=client \
  /opt/fdo/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2 \
  --library-path /app/lib:/opt/mesa/lib:/opt/fdo/lib/x86_64-linux-gnu:/opt/fdo/lib/x86_64-linux-gnu/pulseaudio:/opt/fdo/lib \
  /app/lib/kodi/kodi.bin --debug --windowing=wayland --fullscreen > kodi-stdout.log 2> kodi-wayland.log &
kodi=$!
log=/test/profile/temp/kodi.log

wait_log() {
  local pattern=$1 seconds=${2:-12} after=${3:-0}
  for ((i=0; i<seconds*5; ++i)); do
    if [[ -f "$log" ]] && tail -n "+$((after + 1))" "$log" | grep -E "$pattern" >/dev/null; then return; fi
    if ! kill -0 "$kodi" 2>/dev/null; then break; fi
    sleep .2
  done
  printf 'Missing Kodi evidence: %s\n' "$pattern" >&2
  return 1
}

key() { timeout 10s /fixture-bin/send-seat-key "$@" >> input.txt; }

require_wire_key() {
  local code=$1 after=$2
  local pattern="wl_keyboard#[0-9]+\.key\([0-9]+, [0-9]+, $code," attempt
  local -a states
  for ((attempt=0; attempt<20; ++attempt)); do
    mapfile -t states < <(tail -n "+$((after + 1))" kodi-wayland.log |
      grep -Eo "$pattern [01]\)" | sed -E 's/^.* ([01])\)$/\1/')
    if [[ " ${states[*]} " == *" 1 0 "* ]]; then return; fi
    sleep .1
  done
  printf 'Missing ordered Wayland press/release for evdev key %s\n' "$code" >&2
  return 1
}

close_game() {
  local after=$1 app=${2:-} exit_marker
  local -a sessions
  exit_marker=$(wc -l < kodi-wayland.log)
  key ESC
  require_wire_key 1 "$exit_marker"
  wait_log 'KSE context destroyed after [1-9][0-9]* submitted frames' 12 "$after"
  wait_log 'KSE game unloaded' 12 "$after"
  if [[ -n "$app" ]]; then wait_log "KSE $app done" 12 "$after"; fi
  shopt -s nullglob dotglob
  sessions=(profile/userdata/addon_data/game.kodiscene/sessions/*)
  shopt -u nullglob dotglob
  if [[ "${#sessions[@]}" -gt 1 || ( "${#sessions[@]}" -eq 1 && "${sessions[0]##*/}" != owner.lock ) ]]; then
    printf 'KSE left session files after unload\n' >&2
    return 1
  fi
  # Record a point-in-time sample after each cleanup, in the same Kodi process.
  local rss
  rss=$(sed -n 's/^VmRSS:[[:space:]]*\([0-9]*\) kB/\1/p' "/proc/$kodi/status")
  printf '%s\t%s\n' "${app:-Diagnostic}" "$rss" >> cleanup.tsv
}

install_program() {
  local action=$1 identity=$2 code=$3 after wire_marker addon_pattern
  addon_pattern=${identity//./\\.}
  after=$(wc -l < "$log")
  wire_marker=$(wc -l < kodi-wayland.log)
  key "$action"
  wait_log "action is InstallAddon\\($addon_pattern\\)" 12 "$after"
  require_wire_key "$code" "$wire_marker"
  wait_log 'Window Init.*DialogConfirm.xml' 12 "$after"
  after=$(wc -l < "$log")
  key LEFT ENTER
  wait_log 'Window Deinit.*DialogConfirm.xml' 12 "$after"
  wait_log 'Window Init.*DialogConfirm.xml' 12 "$after"
  after=$(wc -l < "$log")
  key LEFT ENTER
  wait_log "CAddonMgr: $addon_pattern successfully loaded" 20 "$after"
  wait_log "Addon: \\[$addon_pattern\\] Origin: \\[repository\\.kodiscene\\.fixture\\]" 12 "$after"
  wait_log 'Window Deinit.*DialogConfirm.xml' 12 "$after"
}

install_packages() {
  local archive identity after
  python3 /fixture/stage-profile.py assert-empty /test/profile > before-install.txt
  key F5
  wait_log 'KSE installer preflight: targets absent; fixture is the only added repository' 15
  wait_log 'KSE installer: all four packages available from offline repository' 15
  after=$(wc -l < "$log")
  install_program HOME script.kodiscene.playground 102
  install_program END script.kodiscene.gallery 107
  for archive in /test/offline-feed/*/*.zip; do
    archive=${archive##*/}
    identity=${archive%-*}
    wait_log "Unpacking zip://.*packages%2f${archive//./\\.}/${identity//./\\.}/" 5 "$after"
  done
  python3 /fixture/stage-profile.py verify-install /test/profile /scene-fixture > installed.txt
}

wait_log 'Window Init.*Home.xml' 40
grep -Eq 'wl_seat#[0-9]+\.name\("test-seat"\)' kodi-wayland.log
grep -Eq 'wl_keyboard#[0-9]+\.enter\(' kodi-wayland.log
grep -Eq "wl_output#[0-9]+\.mode\([0-9]+, $width, $height, [0-9]+\)" kodi-wayland.log
wait_log "GL_RENDERER = .*$expected_renderer"
if [[ "$suite" == install-both ]]; then
  install_packages
else
  key F5
  wait_log 'KSE virtual-seat fixture enabled'
fi
key F6
wait_log 'KSE first frame submitted' 20
wait_log "KSE context reset.*$expected_renderer"
wait_log 'KSE diagnostic switched from triangle to textured cube'
wire_marker=$(wc -l < kodi-wayland.log)
key UP ENTER
wait_log 'KSE input selected cube camera 0.00 5.65'
wait_log 'KSE confirmed cube tag 0'
require_wire_key 103 "$wire_marker"
require_wire_key 28 "$wire_marker"
close_game 0

import_movies() {
  key F10
  wait_log 'Window Init.*SettingsCategory.xml'
  sleep .5
  key ENTER
  wait_log 'Window Init.*FileBrowser.xml'
  key DOWN ENTER
  sleep .35
  key DOWN ENTER
  sleep .35
  key LEFT ENTER
  wait_log 'Starting import \(export version'
  wait_log 'Window Deinit.*FileBrowser.xml'
  sleep .8
  key ESC
  sleep .5
}

playground() {
  local marker wire_marker movement_marker
  marker=$(wc -l < "$log")
  key F7
  wait_log 'KSE Playground interactive' 20 "$marker"
  wait_log "KSE context reset.*$expected_renderer" 12 "$marker"
  wait_log "KSE POI enter \['left_kiosk', 'right_kiosk'\] leave \[\]" 12 "$marker"
  sleep .55
  wire_marker=$(wc -l < kodi-wayland.log)
  key J
  wait_log 'KSE POI active left_kiosk .*position \(0.0, 0.12, 6.0\), yaw 0.35' 12 "$marker"
  key L
  sleep .2
  key L
  wait_log 'KSE POI active right_kiosk .*position \(0.0, 0.12, 6.0\), yaw -0.35' 12 "$marker"
  key ENTER
  wait_log 'KSE confirmed beacon tag 101' 12 "$marker"
  wait_log 'KSE POI activate right_kiosk' 12 "$marker"
  wait_log 'KSE Playground selection beacon 101' 12 "$marker"
  movement_marker=$(wc -l < "$log")
  for ((down=0; down<8; ++down)); do
    key DOWN
    sleep .18
  done
  wait_log "KSE POI enter \[\] leave \['left_kiosk', 'right_kiosk'\]" 12 "$movement_marker"
  wait_log 'KSE POI active none .*position \(-0\.[1-9][0-9]*, 0\.12, 6\.[89][0-9]*\), yaw -0\.35' 12 "$movement_marker"
  for code in 36 38 28 108; do require_wire_key "$code" "$wire_marker"; done
  wait_log 'KSE 240 game frames' 20 "$marker"
  close_game "$marker" Playground
}

gallery() {
  local movies=$1 selected=$2 marker wire_marker
  marker=$(wc -l < "$log")
  key F8
  wait_log "KSE Gallery interactive, $movies movie IDs" 20 "$marker"
  wait_log "KSE context reset.*$expected_renderer" 12 "$marker"
  if [[ "$movies" == 3 ]]; then
    for poster in left center right; do
      wait_log "KSE Gallery applied artwork to poster_$poster through Kodi image VFS" 5 "$marker"
    done
  fi
  # The app can report readiness while Kodi is closing its transient busy dialog.
  sleep .55
  wire_marker=$(wc -l < kodi-wayland.log)
  key RIGHT
  wait_log 'KSE input selected poster_center camera' 12 "$marker"
  key ENTER
  wait_log "KSE confirmed poster_center tag $selected" 12 "$marker"
  wait_log "KSE Gallery selection poster_center $selected" 12 "$marker"
  require_wire_key 106 "$wire_marker"
  require_wire_key 28 "$wire_marker"
  if [[ "$movies" == 3 ]]; then wait_log 'KSE 240 game frames' 20 "$marker"; fi
  close_game "$marker" Gallery
}

case "$suite" in
  gallery) gallery 0 0 ;;
  gallery-populated) import_movies; gallery 3 2 ;;
  both|install-both)
    import_movies
    for ((cycle=0; cycle<cycles; ++cycle)); do
      playground
      gallery 3 2
    done
    ;;
esac

key F9
wait_log 'Stopping the application'
for ((i=0; i<60; ++i)); do
  if ! kill -0 "$kodi" 2>/dev/null; then break; fi
  sleep .15
done
if kill -0 "$kodi" 2>/dev/null; then printf 'Kodi did not exit\n' >&2; exit 1; fi
wait "$kodi"
kodi=''
kill -TERM "$weston"
wait "$weston"
weston=''
