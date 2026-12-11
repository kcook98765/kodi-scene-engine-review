#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
umask 077
ulimit -c 0
export LD_LIBRARY_PATH=/toolkit/usr/lib/x86_64-linux-gnu:/toolkit/usr/lib/x86_64-linux-gnu/weston
mkdir -m 1777 /tmp/.X11-unix
/toolkit/usr/bin/Xvfb "$DISPLAY" -screen 0 1920x1080x24 -nolisten tcp -noreset > x11.log 2>&1 &
xpid=$!
kpid=''
wcpid=''
recordpid=''
originpid=''
trap 'if [[ -n "$kpid" ]]; then kill "$kpid" 2>/dev/null || true; fi; if [[ -n "$wcpid" ]]; then kill "$wcpid" 2>/dev/null || true; fi; if [[ -n "$recordpid" ]]; then kill "$recordpid" 2>/dev/null || true; fi; if [[ -n "$originpid" ]]; then kill "$originpid" 2>/dev/null || true; fi; kill "$xpid" 2>/dev/null || true' EXIT
if [[ "$1" == download ]]; then
  env -u LD_LIBRARY_PATH python3 -u /experiments/scene-origin.py > scene-origin.log 2>&1 &
  originpid=$!
  for ((i=0; i<50; i++)); do
    if grep -q 'Fixture HTTPS ready' scene-origin.log; then break; fi
    if ! kill -0 "$originpid" 2>/dev/null; then cat scene-origin.log >&2; exit 1; fi
    sleep .1
  done
  grep -q 'Fixture HTTPS ready' scene-origin.log
fi
for ((i=0; i<40; i++)); do
  if xdpyinfo >/dev/null 2>&1; then break; fi
  sleep .15
done
xdpyinfo >/dev/null
backend=$2
if [[ "$backend" == wayland ]]; then
  export WAYLAND_DISPLAY=kse-private
  weston_lib=/toolkit/usr/lib/x86_64-linux-gnu
  export WESTON_MODULE_MAP="x11-backend.so=$weston_lib/libweston-13/x11-backend.so;kiosk-shell.so=$weston_lib/weston/kiosk-shell.so"
  /toolkit/usr/bin/weston --no-config --socket="$WAYLAND_DISPLAY" --idle-time=0 \
    --backend=x11 \
    --shell=kiosk --renderer=pixman --width=1920 --height=1080 \
    > wayland.log 2>&1 &
  wcpid=$!
  for ((i=0; i<40; i++)); do
    if [[ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]]; then break; fi
    sleep .15
  done
  [[ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]]
fi
libraries=/app/lib:/opt/mesa/lib:/opt/fdo/lib/x86_64-linux-gnu:/opt/fdo/lib/x86_64-linux-gnu/pulseaudio:/opt/fdo/lib
start_kodi() {
  env -u LD_LIBRARY_PATH PYTHONHOME=/opt/fdo \
    PYTHONPATH=/app/lib/python3.14/site-packages:/opt/fdo/lib/python3.14/site-packages \
    GCONV_PATH=/opt/fdo/lib/x86_64-linux-gnu/gconv LIBGL_DRIVERS_PATH=/opt/mesa/lib/dri \
    __EGL_VENDOR_LIBRARY_FILENAMES=/opt/mesa/share/glvnd/egl_vendor.d/50_mesa.json \
    PULSE_SERVER=none FONTCONFIG_PATH=/etc/fonts \
    /opt/fdo/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2 --library-path "$libraries" \
    /app/lib/kodi/kodi.bin --debug --windowing="$backend" --fullscreen > console.log 2>&1 &
  kpid=$!
}
wait_log() {
  local pattern=$1 max=${2:-30} after=${3:-0}
  for ((i=0; i<max*5; i++)); do
    if tail -n "+$((after + 1))" /test/profile/temp/kodi.log 2>/dev/null | grep -E "$pattern" >/dev/null; then return; fi
    if ! kill -0 "$kpid" 2>/dev/null; then break; fi
    sleep .2
  done
  printf 'Missing Kodi evidence: %s\n' "$pattern" >&2
  return 1
}
key() { /toolkit/usr/bin/xdotool key --clearmodifiers "$@"; }
await_kodi_exit() {
  for ((i=0; i<60; i++)); do
    if ! kill -0 "$kpid" 2>/dev/null; then
      wait "$kpid"
      kpid=''
      return
    fi
    sleep .15
  done
  printf 'Kodi did not quit after native input\n' >&2
  return 1
}
capture() {
  xwd -root -silent -out "$1.xwd"
  python3 /experiments/xwd-to-png.py "$1.xwd" "$1.png"
}
measure() {
  printf '%s %s ' "$1" "$(date -u +%FT%T.%3NZ)" >> measurements.txt
  ps -p "$kpid" -o pcpu=,rss=,time= >> measurements.txt
}
start_kodi
wait_log 'Window Init.*Home.xml' 40
sleep .5
if [[ "$backend" == wayland ]]; then
  window=$(/toolkit/usr/bin/xdotool search --onlyvisible --class weston | head -1)
  /toolkit/usr/bin/xdotool windowfocus "$window" mousemove 380 420 click 1
fi
capture home
key F5
wait_log 'KSE fixture bootstrap finished' 15
measure home
import_fixture() {
  key F10
  sleep .8
  /toolkit/usr/bin/xdotool mousemove 140 964 click 1
  sleep .3
  key Escape F10
  sleep .8
  key Return
  wait_log 'Window Init.*FileBrowser.xml' 10
  key Down Return
  sleep .4
  key Down Return
  sleep .4
  capture import-folder
  /toolkit/usr/bin/xdotool mousemove 1450 251 click 1
  wait_log 'Starting import' 10
  sleep .7
  key Escape
}
case "$1" in
  download)
    import_fixture
    mark=$(wc -l < /test/profile/temp/kodi.log)
    key F4
    sleep .6
    key Right Return
    wait_log 'Window Init.*DialogConfirm.xml' 15 "$mark"
    sleep .35
    capture download-consent
    ! grep -q 'GET ' scene-origin.log
    key Return
    wait_log 'Window Deinit.*DialogConfirm.xml' 10
    sleep .45
    ! grep -q 'GET ' scene-origin.log
    touch scene-bad
    mark=$(wc -l < /test/profile/temp/kodi.log)
    key Return
    wait_log 'Window Init.*DialogConfirm.xml' 15 "$mark"
    sleep .35
    key Left Return
    wait_log 'KSE Playground error: Scene size or SHA-256 verification failed' 15
    [[ ! -e profile/userdata/addon_data/script.kodiscene.playground/scene-cache/scene.gltf ]]
    mv scene-bad scene-bad-tested
    sleep .5
    mark=$(wc -l < /test/profile/temp/kodi.log)
    key Return
    wait_log 'Window Init.*DialogConfirm.xml' 15 "$mark"
    sleep .35
    key Left Return
    wait_log 'KSE Playground interactive' 25 "$mark"
    cmp /scene-fixture/playground.gltf profile/userdata/addon_data/script.kodiscene.playground/scene-cache/scene.gltf
    wait_log 'KSE POI enter .*left_kiosk.*right_kiosk' 10
    key j
    wait_log 'KSE POI active left_kiosk' 10
    key l
    sleep .18
    key l
    wait_log 'KSE POI active right_kiosk' 10
    key Return
    wait_log 'KSE POI activate right_kiosk' 10
    sleep .25
    capture poi-right
    walking=$(wc -l < /test/profile/temp/kodi.log)
    for ((i=0; i<8; ++i)); do key Down; sleep .15; done
    wait_log 'KSE POI enter .*leave .*right_kiosk' 10 "$walking"
    wait_log 'KSE POI active none' 10 "$walking"
    key Escape
    wait_log 'KSE Playground done' 10
    [[ $(grep -c 'GET /playground.gltf ' scene-origin.log) == 2 ]]
    mark=$(wc -l < /test/profile/temp/kodi.log)
    sleep .6
    key Return
    wait_log 'KSE Playground interactive' 15 "$mark"
    sleep .5
    key Escape
    wait_log 'KSE Playground done' 10 "$mark"
    [[ $(grep -c 'GET /playground.gltf ' scene-origin.log) == 2 ]]
    sleep .75
    mark=$(wc -l < /test/profile/temp/kodi.log)
    key Right Return
    wait_log 'Window Init.*DialogConfirm.xml' 15 "$mark"
    sleep .35
    key Left Return
    wait_log 'KSE Gallery interactive, 3 movie IDs' 25
    [[ $(grep -c 'KSE Gallery applied artwork to .* through Kodi image VFS' /test/profile/temp/kodi.log) == 3 ]]
    [[ $(grep -c 'GET /gallery.gltf ' scene-origin.log) == 1 ]]
    cmp /scene-fixture/gallery.gltf profile/userdata/addon_data/script.kodiscene.gallery/scene-cache/scene.gltf
    sleep .5
    key Right Return
    wait_log 'KSE Gallery selection poster_center 2' 10
    sleep .3
    capture gallery-download
    key Escape
    wait_log 'KSE Gallery done' 10
    ;;
  import-probe)
    import_fixture
    ;;
  menu-probe)
    key F4
    wait_log 'addons://sources/executable' 15
    sleep .8
    capture program-addons
    key Escape
    sleep .45
    ;;
  removal-probe|remove)
    key F12
    wait_log 'Window Init.*AddonBrowser.xml' 10
    sleep .5
    capture game-addon-list
    key Down i
    sleep .5
    capture game-addon-info
    if [[ "$1" == remove ]]; then
      /toolkit/usr/bin/xdotool mousemove 1698 920 click 1
      wait_log 'Window Init.*DialogConfirm.xml' 10
      sleep .4
      capture confirm-removal
      key Left Return
      for ((i=0; i<50; i++)); do
        if [[ ! -e /test/profile/addons/game.kodiscene ]]; then break; fi
        sleep .15
      done
      [[ ! -e /test/profile/addons/game.kodiscene ]]
    fi
    sleep .45
    key Escape
    sleep .45
    key Escape
    sleep .45
    ;;
  bridge)
    key F11
    wait_log 'KSE bridge qualification ready for first confirm' 20
    key Return
    wait_log 'KSE bridge qualification ready for GLB confirm' 15
    key Return
    wait_log 'KSE bridge qualification done' 15
    key F7
    wait_log 'KSE Playground interactive' 15
    key Escape
    wait_log 'KSE Playground done' 15
    ;;
  blender)
    key F3
    wait_log 'KSE Blender ready for confirmation' 20
    key Return
    wait_log 'KSE Blender selected (Amber_Cube 411|Blue_Sphere 412)' 10
    key Right Return
    wait_log 'KSE Blender selected Amber_Cube 411' 10
    wait_log 'KSE Blender selected Blue_Sphere 412' 10
    capture blender
    key Escape
    wait_log 'KSE Blender done' 10
    ;;
  install|install-populated)
    key f
    sleep 2
    key F1
    wait_log 'Window Init.*DialogConfirm.xml' 12
    sleep .3
    capture install-confirm
    key Left Return
    wait_log 'CAddonMgr: script.kodiscene.playground successfully loaded' 20
    sleep .6
    key F2
    sleep .5
    key Left Return
    wait_log 'CAddonMgr: script.kodiscene.gallery successfully loaded' 20
    python3 /experiments/verify-installed.py /test/offline-feed /test/profile/addons > installed.txt
    sleep .6
    movies=0
    selected=0
    if [[ "$1" == install-populated ]]; then
      import_fixture
      movies=3
      selected=2
    fi
    key F4
    sleep .7
    key Right Return
    wait_log 'KSE Playground interactive' 15
    sleep .5
    key Return
    wait_log 'KSE Playground selection beacon 101' 10
    key Escape
    wait_log 'KSE Playground done' 10
    sleep 1
    key Right Return
    wait_log "KSE Gallery interactive, $movies movie IDs" 15
    if [[ "$1" == install-populated ]]; then
      [[ $(grep -c 'KSE Gallery applied artwork to .* through Kodi image VFS' /test/profile/temp/kodi.log) == 3 ]]
    fi
    sleep .5
    key Right Return
    wait_log "KSE confirmed poster_center tag $selected" 10
    wait_log "KSE Gallery selection poster_center $selected" 10
    sleep .35
    capture installed-gallery
    key Escape
    wait_log 'KSE Gallery done' 10
    ;;
  repeat)
    sessions=/test/profile/userdata/addon_data/game.kodiscene/sessions
    printf 'cycle open_file_descriptors rss_KiB\n' > repeat-cleanup.txt
    printf '0 %s %s\n' "$(find "/proc/$kpid/fd" -mindepth 1 -maxdepth 1 | wc -l)" "$(ps -p "$kpid" -o rss=)" >> repeat-cleanup.txt
    for ((cycle=1; cycle<=12; cycle++)); do
      mark=$(wc -l < /test/profile/temp/kodi.log)
      app=Playground
      if ((cycle % 2)); then
        key F7
      else
        app=Gallery
        key F8
      fi
      wait_log "KSE $app interactive" 15 "$mark"
      sleep .45
      key Return
      wait_log "KSE $app selection" 10 "$mark"
      key Escape
      wait_log "KSE $app done" 10 "$mark"
      [[ $(find "$sessions" -mindepth 1 -maxdepth 1 -printf '%f\n') == owner.lock ]]
      sleep .5
      printf '%s %s %s\n' "$cycle" "$(find "/proc/$kpid/fd" -mindepth 1 -maxdepth 1 | wc -l)" "$(ps -p "$kpid" -o rss=)" >> repeat-cleanup.txt
    done
    [[ $(grep -c 'KSE context destroyed' /test/profile/temp/kodi.log) == 12 ]]
    [[ $(grep -c 'KSE game unloaded' /test/profile/temp/kodi.log) == 12 ]]
    ;;
  recovery)
    key F7
    wait_log 'KSE Playground interactive' 20
    key Return
    wait_log 'KSE Playground selection beacon 101' 10
    key Escape
    wait_log 'KSE Playground done' 10
    sessions=/test/profile/userdata/addon_data/game.kodiscene/sessions
    [[ $(find "$sessions" -mindepth 1 -maxdepth 1 -printf '%f\n') == owner.lock ]]
    ;;
  pause)
    key F7
    wait_log 'KSE Playground interactive' 20
    key m
    wait_log 'Window Init.*GameOSD.xml' 10
    sleep 7
    key m
    wait_log 'Window Deinit.*GameOSD.xml' 10
    key Return
    wait_log 'KSE Playground selection beacon 101' 12
    key Escape
    wait_log 'KSE Playground done' 10
    ;;
  display-loss)
    [[ "$backend" == wayland ]]
    key F7
    wait_log 'KSE Playground interactive' 20
    kill -TERM "$wcpid"
    wait "$wcpid"
    wcpid=''
    for ((i=0; i<70; i++)); do
      if ! kill -0 "$kpid" 2>/dev/null; then
        code=0
        wait "$kpid" || code=$?
        printf 'Kodi exited with status %s after disposable compositor disconnect\n' "$code"
        kpid=''
        exit
      fi
      sleep .15
    done
    printf 'Kodi kept running after disposable compositor disconnect\n' >&2
    exit 1
    ;;
  shutdown)
    key F7
    wait_log 'KSE Playground interactive' 20
    key F9
    wait_log 'KSE context destroyed' 15
    wait_log 'KSE game unloaded' 15
    await_kodi_exit
    exit
    ;;
  diagnostic|diagnostic-menu)
    if [[ "$1" == diagnostic-menu ]]; then
      key g
      wait_log 'Window Init.*MyGames.xml' 12
      sleep .55
      key Down
      sleep .25
      capture games-menu
      key Return
    else
      key F6
    fi
    if [[ "$backend" == x11 ]]; then
      wait_log 'KSE: Piers rejected both GLES 3 and desktop GL 3.3 Game contexts' 15
      [[ $(grep -c 'First hardware frame submitted' /test/profile/temp/kodi.log || true) == 0 ]]
      key Escape
      sleep .55
      key F9
      await_kodi_exit
      exit
    fi
    wait_log 'KSE first frame submitted' 15
    if grep -q 'Window Init (GameOSD.xml)' /test/profile/temp/kodi.log; then
      key m
      sleep .25
      key m
      sleep .3
    fi
    capture triangle
    wait_log 'KSE diagnostic switched' 10
    sleep .4
    capture cube-a
    sleep 1
    capture cube-b
    measure cube
    key Up Return
    wait_log 'KSE confirmed cube' 10
    sleep 7
    key Escape
    wait_log 'KSE game unloaded' 10
    measure post-cube
    if [[ "$1" == diagnostic-menu ]]; then key Return; else key F6; fi
    sleep 2
    key Escape
    sleep 1
    [[ $(grep -c 'KSE game unloaded' /test/profile/temp/kodi.log) == 2 ]]
    ;;
  apps|apps-populated|menu|walkthrough)
    if [[ "$1" != apps ]]; then import_fixture; fi
    if [[ "$1" == walkthrough ]]; then
      env LD_LIBRARY_PATH=/capture/lib/x86_64-linux-gnu:/capture/lib/x86_64-linux-gnu/blas:/capture/lib/x86_64-linux-gnu/lapack \
        /capture/bin/ffmpeg -hide_banner -loglevel warning -f x11grab -draw_mouse 0 -framerate 24 \
        -video_size 1920x1080 -i "$DISPLAY" -t 17 -an -vf scale=1280:720 -filter_threads 1 \
        -threads 2 -c:v libx264 -preset veryfast -crf 21 -pix_fmt yuv420p -movflags +faststart \
        walkthrough.mp4 > capture.log 2>&1 &
      recordpid=$!
      sleep .5
    fi
    if [[ "$1" == menu || "$1" == walkthrough ]]; then
      key F4
      sleep .7
      key Right Return
    else
      key F7
    fi
    wait_log 'KSE Playground interactive' 25
    measure playground
    sleep .5
    key Right Up Return
    wait_log 'KSE Playground selection' 10
    capture playground
    if [[ "$1" == walkthrough ]]; then sleep 1.7; fi
    key Escape
    wait_log 'KSE Playground done' 10
    sleep 2
    if [[ "$1" == menu || "$1" == walkthrough ]]; then
      key Right Return
    else
      key F8
    fi
    if [[ "$1" != apps ]]; then
      wait_log 'KSE Gallery interactive, 3 movie IDs' 25
      [[ $(grep -c 'KSE Gallery applied artwork to .* through Kodi image VFS' /test/profile/temp/kodi.log) == 3 ]]
    else
      wait_log 'KSE Gallery interactive, 0 movie IDs' 25
    fi
    measure gallery
    sleep .5
    key Right Return
    if [[ "$1" != apps ]]; then
      wait_log 'KSE Gallery selection poster_center [1-9][0-9]*' 10
    else
      wait_log 'KSE Gallery selection poster_center 0' 10
    fi
    sleep .35
    capture gallery
    if [[ "$1" != apps ]]; then sleep 8; fi
    key Escape
    wait_log 'KSE Gallery done' 10
    measure post-gallery
    if [[ "$1" == walkthrough ]]; then
      wait "$recordpid"
      recordpid=''
    fi
    ;;
esac
key F9
await_kodi_exit
