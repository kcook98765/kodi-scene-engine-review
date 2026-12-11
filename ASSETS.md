# Asset notices

The procedural scenes, quilt textures, poster illustrations, `icon.png` and `fanart.jpg` are original KSE source and assets under GPL-2.0-or-later. Run `python3 tools/assets.py --ffmpeg ffmpeg` to regenerate the app assets from the editable generator. The test posters can be generated independently with `--fixture <scratch folder>`.

The source archive keeps the original scenes in `assets/`. Installable add-on packages carry icons, fanart and text scene manifests with the expected byte count and SHA-256. An explicitly configured private HTTPS origin serves the original files separately.

The gallery can display locally sourced artwork already associated with fixture movies in the Kodi library. The application obtains the reference through Kodi JSON-RPC and reads the image through Kodi VFS. Packages contain the original procedural fallback posters. Captures from a disposable test library may be shared privately after reviewing pixels and quiescing the test instance.
