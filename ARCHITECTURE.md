# Architecture

## Kodi owns rendering and playback

`game.kodiscene` is one native `kodi.gameclient`. Its C++ add-on supplies `CAddonBase` and `CInstanceGame`, declares ABI 8.5.0, requests GLES 3 or desktop core GL 3.3 and opens `GAME_STREAM_HW_FRAMEBUFFER` with depth enabled. The 1920×1080 render target requests 30 callbacks per second. The host chooses timing and presentation.

Kodi makes the client context current during the reset callback, frames and orderly teardown. `Renderer` resolves GL through `HwGetProcAddress`, creates shaders, geometry and textures on that context, and draws to the host-owned framebuffer obtained on each frame. It submits the native handle, dimensions, aspect and rotation through the Game API. The engine destroys its GL resources while Kodi has the client context current. If Kodi skips the destroy callback after context loss, unload abandons GL names and releases CPU state. Kodi owns the context and framebuffer lifecycle. [Piers Game SDK](https://github.com/xbmc/xbmc/blob/7897462f7ca46d893510ded3104aa73a95c07375/xbmc/addons/kodi-dev-kit/include/kodi/addon-instance/Game.h) · [Piers frame and unload lifecycles](https://github.com/xbmc/xbmc/blob/7897462f7ca46d893510ded3104aa73a95c07375/xbmc/games/addons/GameClient.cpp)

The scene loader converts a bounded static glTF subset into named indexed meshes, UVs, normals and opaque base colour materials. A perspective camera, directional diffuse lighting and a depth attachment make geometry and occlusion visible. The `decor_` prefix excludes authored objects from selection. The engine receives keyboard and controller events through an explicit Game topology. Render work stays on Kodi's game thread. Input callbacks hand off bounded edge flags.

## Python owns app and library logic

Both Programs import the same SDK via `<requires>`. The SDK writes an immutable glTF or GLB payload into an owned Kodi add-on profile directory. It calls `xbmc.Player.play` with a `ListItem` tagged with `InfoTagGame.setGameClient('game.kodiscene')`. The Game add-on opens that path after checking its exact session and locks. Python remains active in its invocation during RetroPlayer playback. Kodi continues drawing between app updates. [Python player](https://github.com/xbmc/xbmc/blob/7897462f7ca46d893510ded3104aa73a95c07375/xbmc/interfaces/legacy/Player.cpp) · [Game tag API](https://github.com/xbmc/xbmc/blob/7897462f7ca46d893510ded3104aa73a95c07375/xbmc/interfaces/legacy/InfoTagGame.h)

`Session` exposes operations for scene replacement, transforms, texture assignment, app-defined tags, selections and quit. Python stages assets by slot, submits an atomic batch and reads acknowledgements and selection events. The mailbox has fixed filenames, bounded contents and profile-local permissions. [Security model](SECURITY.md)

The native camera is the current player viewpoint. The same session reply carries an optional read-only pose from the rendered frame, with a scene generation. The engine publishes changed snapshots at up to 10 Hz and the SDK coalesces them. Scene Playground owns nearby, facing-cone and activation decisions. Its facing test uses pose and distance only. [Pose convention and SDK](DEVELOPER-GUIDE.md)

The Programs acquire scene data only after explicit consent for a manifest-pinned HTTPS request. The Python SDK checks the bounded file, then atomically commits it to each app's cache. The native engine consumes only local bytes passed through the existing session. Installable add-ons contain scene manifests, and authored data lives in the source archive. [Acquisition and trust model](SECURITY.md)

Gallery owns `VideoLibrary.GetMovies`, associated movie IDs and artwork reads using Kodi VFS. Kodi’s `CImageFile` opens `image://` through its texture cache. Gallery limits this PoC to local references and sends only the resulting image bytes and an integer to the engine. [Kodi JSON-RPC contract](https://github.com/xbmc/xbmc/blob/7897462f7ca46d893510ded3104aa73a95c07375/xbmc/interfaces/json-rpc/schema/methods.json) · [Kodi ImageFile](https://github.com/xbmc/xbmc/blob/7897462f7ca46d893510ded3104aa73a95c07375/xbmc/filesystem/ImageFile.cpp)

## Alternatives evaluated

| Path | Decision |
| --- | --- |
| Direct Game API | Selected for this PoC. It uses the shortest supported lifetime and frame path and exposes the reason for context rejection. |
| Reusable native dependency | Keep the renderer and scene reader separable inside the source. Establish a second native consumer before adding a shared C ABI or a second runtime dependency. Kodi binary extension packaging alone does not expose library functions to Python. |
| `game.libretro` and a core | Supported upstream precedent for GL games and useful for comparison. The proxy ultimately uses RetroPlayer's same Game framebuffer backend. It would add an adapter without resolving the X11 backend or Python communication gates. |
| Declarative scenes | Adopted for meshes and images. A scene package suffices for static viewing and can be offered alone if the live mailbox is declined for official distribution. Interaction involving library IDs needs app logic and a return path. |
| Profile-local mailbox | Linux qualification path. Uses the same profile Kodi already grants both packages in-process, without an endpoint or extra process. First-party support and official repository acceptance remain separate questions. |

The runtime consists of Kodi, the native Game add-on, the SDK and the selected app. The lab, compiler, package tools, local inference and test harness are development tools.
