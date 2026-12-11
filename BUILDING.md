# Building and testing

The verified build uses Linux x86-64, Zig 0.15.2 and the Kodi 22.0 RC2 SDK at `d686683a55d50e576dd282f53fb2bf9914931b38`. The independently signed standalone test build reports `20261206-7897462f7ca-dirty`. Its upstream source `7897462f7ca46d893510ded3104aa73a95c07375` has byte-identical SDK headers. Piers Game ABI is `8.5.0`.

## Reproduce the private Linux packages

Use a workspace with a permitted compiler download, Python 3, Bash, `taskset`, `tar`, `curl` and `sha256sum`. Keep builds at most four jobs. The artifact targets glibc 2.34 or newer. It resolves GL symbols through Kodi and needs a supported RetroPlayer graphics backend.

```sh
mkdir -p .work/upstream .work/tools
curl -fL https://codeload.github.com/xbmc/xbmc/tar.gz/d686683a55d50e576dd282f53fb2bf9914931b38 \
  -o .work/upstream/kodi-piers-rc2.tar.gz
printf '%s\n' '3e97709c21193f75213fe5b62604be10bfb1c6fe640cc7fc18117337c99dab42  .work/upstream/kodi-piers-rc2.tar.gz' \
  | sha256sum --check
tar -xzf .work/upstream/kodi-piers-rc2.tar.gz -C .work/upstream
curl -fL https://ziglang.org/download/0.15.2/zig-x86_64-linux-0.15.2.tar.xz -o .work/tools/zig.tar.xz
printf '%s\n' '02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239  .work/tools/zig.tar.xz' \
  | sha256sum --check
tar -xJf .work/tools/zig.tar.xz -C .work/tools
bash experiments/build-linux.sh
python3 tools/package.py --output build/private-replay
```

`KSE_KODI_SOURCE`, `KSE_ZIG`, `KSE_CPU_SET` and `KSE_OUTPUT` override the defaults. Use an affinity set with at most four available CPUs. The original qualification packages are not distributed in this source snapshot. Use an empty output directory for additional packages. Private ZIP timestamps and modes are fixed. Use `python3 tools/assets.py --ffmpeg ffmpeg` to regenerate the artwork and authored scenes. The normal build uses the included generated sources.

The default add-on ZIPs have no download origin and contain no scene payloads. Set `KSE_APPROVED_SCENE_ORIGIN` to the approved private HTTPS origin and package with `python3 tools/package.py --output build/private-origin --scene-origin "$KSE_APPROVED_SCENE_ORIGIN"`. Serve `assets/playground.gltf` and `assets/gallery.gltf` unchanged at the corresponding fixed HTTPS paths. The harness qualifies an isolated loopback origin using `openssl` and the original source fixtures.

## Replay the Piers binary source build

The top-level `CMakeLists.txt` and `game.kodiscene/addon.xml.in` support Kodi's source build. The wrapper drives upstream `cmake/addons`, generates and installs its SDK, and builds `package-addons` through one local `file://` definition. The local definition is created inside the run directory. The native ZIP, versioned ELF, tool versions, configure and build logs are retained there.

Start with CMake 3.28.3, Ninja 1.11.1 and Zig 0.15.2 or provide the paths to the existing staged tools using `KSE_CMAKE`, `KSE_NINJA` and `KSE_ZIG`. Use the full pinned Piers runtime source checkout. In a workspace that already has the trusted archive, verify it before extracting.

```sh
printf '%s\n' '4685234503b2234dc884e33855a672bc9d089b59bce1a6646b2a20f32dd9904c  .work/upstream/kodi-piers-standalone.tar.gz' |
  sha256sum -c
bash experiments/build-piers-source.sh new-source-build
```

The default source directory is `.work/upstream/xbmc-7897462f7ca46d893510ded3104aa73a95c07375`. `KSE_PIERS_SOURCE` selects another verified copy of that same checkout. Configure and compile jobs use `KSE_CPU_SET` and `KSE_JOBS` with a maximum of four build jobs. The output ZIP is under `.work/piers-source/new-source-build/packages/game.kodiscene+linux/`, separate from the sealed private archive. Compare generated manifests and versioned ELF bytes when replaying, since the CPack ZIP carries timestamps.

The direct installed-SDK path also passed with `cmake -S .`, `-DKodi_DIR` pointing to the SDK generated under the wrapper's `build/build/depends/lib/kodi`, `-DPACKAGE_ZIP=OFF` and `-DOVERRIDE_PATHS=1`. Set `CMAKE_INSTALL_PREFIX` to a scratch path before building and running `cmake --install`. The verified build used the same `cmake/zig-linux-x86_64.cmake` and Release configuration. [Qualification summary](QUALIFICATION.md)

## Test without a Kodi server

```sh
bash tests/run-native.sh
KSE_SANITIZERS=1 bash tests/run-native.sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=addon/script.module.kodiscene/lib \
  python3 -m unittest discover -s tests -p 'test_*.py' -v
bash tests/check-python-types.sh
```

The type check uses mypy and Piers Kodistubs. Set `KSE_MYPY` to the executable in the existing checker environment. To check packaged files, independently extract the SDK and both Programs as sibling add-on directories and pass their parent directory to the script. The SDK is resolved from its own `lib` directory.

## Run on a disposable Kodi profile

Use an approved Piers native deployment for a disposable profile. Stage each verified package into an empty test profile's `addons/` directory while Kodi is stopped, with the add-on ID at the root of each extracted package. Launch the qualified Piers build on Linux x86-64 Wayland. GBM support for this add-on remains unqualified. Use the add-on manager to enable the engine and app dependencies, then use the built-in Games and Program add-on entry points. For an existing disposable target, follow the owning lab or device's provisioned install and lease route.

The local software diagnostics harness uses separate `HOME`, Kodi profile, display and network namespace. It runs the verified Flathub beta Kodi binary against separately pinned Freedesktop and Mesa payloads. The harness uses Xvfb, Weston nested within that private display, `xdotool`, `xwd` and `xdpyinfo`. On the qualified Ubuntu host, `python3 experiments/stage-ubuntu-tools.py` extracts missing diagnostic tools into the workspace from checksum-verified APT archives. `bash experiments/fetch-standalone.sh` obtains and verifies the pinned runtime artifacts. These helpers write into `.work/standalone`. A pruned Flathub commit requires a retained, independently verified copy. [Qualification summary](QUALIFICATION.md)

```sh
KSE_PACKAGES=build/packages bash experiments/standalone.sh new-diagnostic diagnostic-menu wayland
python3 tools/package.py --output .work/test-scene-packages --scene-origin https://127.0.0.1:18443
KSE_PACKAGES=.work/test-scene-packages KSE_FFMPEG=ffmpeg bash experiments/standalone.sh new-download download wayland
KSE_PACKAGES=build/packages KSE_CACHED_SCENES_FROM=new-download bash experiments/standalone.sh new-install install wayland
```

Choose a fresh directory name each time. `diagnostic-menu` selects the engine from Kodi's Games add-ons list. `download` imports original movie fixtures through Kodi's library UI, confirms app scene downloads and exercises live pose and artwork. Only the disposable profile trusts the test TLS leaf and the feed is reachable only inside that namespace. `install` uses Kodi's built-in installer and a read-only fixture repository. `KSE_CACHED_SCENES_FROM` carries only originally downloaded and digest-matched fixture caches into a new offline disposable profile. `diagnostic x11` is a negative experiment for the pinned Flathub build. [Qualification summary and screenshot](QUALIFICATION.md) · [Kodi repository specification](https://kodi.wiki/view/Add-on_repositories)

Use `install-populated` with the CPack ZIP, three separate Python ZIPs and their SHA-256 inventory to exercise the exact native installer, original movie library, artwork and native-to-Python selection together. The installer compares its cached archive and installed ELF to the fixture feed. [Qualification summary](QUALIFICATION.md)

## Replay Wayland Game keyboard and both Programs

The test-only Weston fixture targets the signed, stock Piers RC2 Linux x86-64 Wayland build. Set explicit paths to the locally staged Weston 13 runtime, verified Kodi/Platform/Mesa payloads, and original four-archive integrated fixture feed. The fixture verifies the archives and Kodi executable and prepares a new disconnected profile. Use `both` to stage exact regular ZIP members. Use `install-both` to start with an empty package cache and install through Kodi’s Add-on Manager from a read-only fixture repository, then run the same diagnostic and two apps. Both paths use the same versioned Game ELF and seed digest-checked scene caches with the origin still unset.

With the inputs exported as described in the fixture guide:

```sh
bash experiments/virtual-seat/stage-inputs.sh
bash experiments/virtual-seat/build.sh
bash experiments/virtual-seat/run.sh software replay-both-1080p both
KSE_OUTPUT=720p bash experiments/virtual-seat/run.sh software replay-both-720p both
KSE_RENDER_NODE=/dev/dri/renderD128 bash experiments/virtual-seat/run.sh radeon replay-radeon-both both
bash experiments/virtual-seat/run.sh software replay-install-both install-both
KSE_RENDER_NODE=/dev/dri/renderD128 bash experiments/virtual-seat/run.sh radeon replay-radeon-install install-both
```

The Radeon command requires an already exposed and authorized render node. It returns `77` when the node is unavailable. Repeat with fresh run names. Each successful run records a compact `result.json` with renderers, outputs, the fixed Game framebuffer, callback timings and both app results. `install-both` also writes `before-install.txt` and `installed.txt` and records the cached ZIP and loaded ELF hashes in JSON. [Required local paths and replay](experiments/virtual-seat/README.md) · [Qualification summary](QUALIFICATION.md)
