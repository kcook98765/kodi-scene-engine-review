# What the prototype has demonstrated

| Check | Result |
| --- | --- |
| Native installation | Stock Kodi 22 Piers RC2, Game ABI 8.5.0, installed all four exact packages in each of two new disposable Linux x86-64 profiles. Cached archives and installed regular file bytes were verified. |
| Hardware rendering | AMD Radeon 610M, Wayland/EGL, GLES 3.2. Both compositor modes (1920×1080 and 1280×720) ran a fixed 1920×1080 Game framebuffer. Native callbacks ran at about 33 ms intervals. Monitor FPS and end-to-end latency were not measured. |
| Engine reuse and input | One engine ran the native diagnostic and two repeated launches of each independent Python app per profile. Wayland press/release events reached the Game API through a test seat. All five Game contexts unloaded in each run and Kodi exited normally. Physical input devices were not tested. |
| Python position and heading | Playground received the current pose, reacted when the player turned toward nearby points of interest, and cleared them when walking away. |
| Kodi library interaction | Gallery used three original fixture movies and loaded their posters through Kodi's image VFS. The native selection returned the movie ID to Python. The demo displays the title without starting playback or modifying the library. |
| Assets and package boundaries | Two authored glTF scenes and a separate Blender GLB fixture were exercised. The four installable packages contain no glTF/GLB payloads. Explicit, checksum-verified download was tested on a disposable HTTPS origin; no production origin is configured. |
| Testing | Native parser and protocol checks, sanitizer checks, and 11 Python tests passed. The Piers script checker reported no problems and seven advisory warnings; this does not establish acceptance. |

![Three original sample library posters rendered on Radeon inside stock Kodi](reports/captures/radeon-populated-gallery.png)

**Verdict:** The private Linux/Wayland proof passed. Official suitability
is unresolved. See [the review questions](REVIEW.md) and
[build and testing instructions](BUILDING.md).
