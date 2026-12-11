# Questions for Kodi maintainers

This is a request for early design feedback, not an official submission.
One native C++ Game add-on uses the Piers Game API and Kodi-owned graphics
context. A pure-Python SDK lets separately packaged apps load a scene, move
objects, receive position and heading, and handle selections.

1. Is a standalone reusable Game add-on a reasonable use of RetroPlayer?
   Can Python add-ons and their shared module depend on it across the binary
   and script repository lanes? Is a Linux/Wayland-only start viable, and
   are there platform or packaging expectations we should design around now?
2. The experiment uses a bounded mailbox in the engine's local add-on
   profile for Python commands and native events. This is not a Kodi
   messaging API. Is it acceptable, or is there a better supported route?
3. Can an app offer an explicit, user-confirmed HTTPS download of
   checksum-pinned glTF data rather than bundling it? What source,
   hosting or asset-review rules should apply?

The running engine has no network listener, no arbitrary code execution
interface, and no dependency on an external service. Keyboard delivery was
verified through an isolated test compositor; TV remotes and gamepads remain
open. The tested X11/GLES build rejected the Game framebuffer. Windows,
Android, Linux Arm and GBM have not been qualified.

[Architecture](ARCHITECTURE.md) · [Verified results](QUALIFICATION.md) ·
[Kodi add-on rules](https://kodi.wiki/view/Add-on_rules) ·
[Kodi submission guidance](https://kodi.wiki/view/Submitting_Add-ons)
