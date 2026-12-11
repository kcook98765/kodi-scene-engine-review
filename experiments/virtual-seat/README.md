# Disposable Wayland keyboard replay for Piers

This Linux x86-64 test fixture runs stock signed Piers RC2 on Weston 13 headless EGL. The pinned Weston test module creates a keyboard seat. The small authored driver sends allowlisted evdev keys through version 1 of Weston's internal test protocol. Weston owns focus and sends ordinary Wayland keyboard events to Kodi. The runner checks actual Kodi wire receipts and the resulting Game and Python logs. The module exposes other internal test requests and belongs inside this disposable namespace only. [Weston test protocol](https://wayland.app/protocols/weston-test)

## Local inputs

| Input | Required content |
| --- | --- |
| `KSE_WESTON_ROOT` | Already staged Ubuntu Noble amd64 Weston and runtime libraries, with `usr/` below this directory. Verified with Ubuntu's `13.0.0-4build3` Weston packages. |
| `KSE_KODI_APP` | Verified Flathub beta application payload's `files/` tree containing `lib/kodi/kodi.bin`. The fixture checks the exact RC2 executable. |
| `KSE_KODI_PLATFORM`, `KSE_KODI_MESA` | Matching verified Freedesktop Platform and Mesa GL payloads, both pointing at their respective `files/` trees. |
| `KSE_PACKAGE_FEED` | Original integrated source-build CPack `0.2.0` ZIP, separate SDK `0.2.0` ZIP, and frozen `0.2.1` Playground and Gallery ZIPs. The exact hashes are in `stage-profile.py`. Use retained copies of these archives. Rebuilding CPack can change its ZIP timestamps. |
| `KSE_ZIG`, `KSE_FFMPEG` | Zig 0.15.2 (path or command), and FFmpeg for the populated suites (defaults to `ffmpeg`). |
| `KSE_SEAT_WORK` | Optional dedicated directory below the repository's `.work/`. Default `.work/virtual-seat-replay`. Use fresh names within it and keep staging/building serial for each work directory. |

The verified host was Ubuntu Noble amd64 with Bash, Python 3, Bubblewrap with already permitted unprivileged namespaces, the Wayland client/server SONAMEs, XKB data, fontconfig, coreutils and `taskset`. Staging also needs `tar`, `dpkg-deb` and, for missing cached archives, `curl`. The earlier standalone helpers stage the Weston and signed Kodi runtime payloads. The fixture reuses these verified local trees. It downloads only the pinned Ubuntu archives needed to build the test module; it does not install packages. Pin provenance includes the Ubuntu Noble signed release index and the Ubuntu Weston source manifest. [Building and staging](../../BUILDING.md) · [Historical receipts](../../QUALIFICATION.md)

Example from the repository root with locally staged inputs:

```bash
export KSE_WESTON_ROOT="$PWD/.work/standalone/tools"
export KSE_KODI_APP="$PWD/.work/standalone/checkout/app-current/files"
export KSE_KODI_PLATFORM="$PWD/.work/standalone/checkout/platform/files"
export KSE_KODI_MESA="$PWD/.work/standalone/checkout/gl/files"
export KSE_PACKAGE_FEED="$PWD/.work/piers-source/integrated-03/fixture-feed"
export KSE_ZIG="$PWD/.work/tools/zig-x86_64-linux-0.15.2/zig"
export KSE_FFMPEG=ffmpeg
seat="$PWD/experiments/virtual-seat"

bash "$seat/stage-inputs.sh"
bash "$seat/build.sh"
bash "$seat/run.sh" software software-both-1080p both
KSE_OUTPUT=720p bash "$seat/run.sh" software software-both-720p both
KSE_RENDER_NODE=/dev/dri/renderD128 bash "$seat/run.sh" radeon radeon-both-1080p both

bash "$seat/run.sh" software software-install-both install-both
KSE_RENDER_NODE=/dev/dri/renderD128 bash "$seat/run.sh" radeon radeon-install-both install-both
```

Use fresh run names for subsequent invocations. The scripts can run from any directory. Keep the examples' exported inputs absolute when changing directories. Each successful preflight creates a fresh profile with explicit disabled EventServer, webserver and UPnP. The namespace has just loopback, a private Wayland socket and no input nodes or host display sockets. Radeon mode binds only the named render node and needs its existing authorization. Missing or inaccessible nodes return `77` before creating a run. The runner requires the expected renderer in Weston, Kodi's GUI and each Game context. Every launch is time-bounded. `KSE_CYCLES` selects 1–4 pairs in `both` and `install-both` (default two). `diagnostic`, `gallery` (empty library) and `gallery-populated` provide narrower runs.

The `both` suite stages the verified ZIPs' regular members, including the manifest-selected native ELF. It omits the two CPack aliases. The `install-both` suite starts with the fixture repository manifest and an empty add-on package cache. Kodi registers its required bundled repository inside the disconnected namespace. The fixture repository is the only added repository and supplies all four offered packages. Wayland Home and End invoke Kodi's Add-on Manager for the two Programs, and Wayland Left and Enter confirm its modal prompts. Kodi installs the shared SDK and Game dependencies from the read-only local repository. The replay requires four unpack receipts, the exact cached ZIPs, matching manifests, the selected ELF and the subsequent DLL load and unload path on every launch.

Both suites seed digest-verified assets into the private Program caches and import three original fixture movies through Piers' Media Settings. For `install-both`, scene caching occurs after install verification. The Program manifests retain an unset scene origin. [Installer evidence](../../QUALIFICATION.md#native-install-and-input-in-one-kodi-process)

On success, the run has `result.txt`, `result.json` and the referenced raw logs. The JSON records received keyboard states, scene results, renderers, file hashes, timing samples and RSS after each unload. The 720p and 1080p options change the compositor output mode reported to Kodi. KSE requests a 1920×1080 framebuffer in both modes. Timing describes Game callbacks and CPU submission. The fixture has no instrumentation for presented frames, physical-device latency or display latency.
