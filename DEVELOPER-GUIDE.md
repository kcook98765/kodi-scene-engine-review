# Developer guide

## Build an app

Declare `xbmc.python` 3.1.1 and `script.module.kodiscene` 0.2.0 in the app's `addon.xml`. The SDK declares `game.kodiscene` 0.2.0 as a dependency. The two example Programs each have their own ID, app entry point and scene manifest.

```python
import xbmc
from kodiscene import Session, tag, transform

monitor = xbmc.Monitor()
with Session(scene_bytes) as scene:
    scene.launch('My scene')
    scene.wait_ready(monitor)
    batch = scene.submit(transform('beacon', 0, 0.3, 0, 0.2), tag('beacon', 7))
    scene.wait_result(monitor, batch)
    while not monitor.waitForAbort(0.08):
        state, selections = scene.poll()
        for event in selections:
            xbmc.log(f'Selected {event.name} ({event.tag})', xbmc.LOGINFO)
        if state != 'ready':
            break
```

Use `scene.texture(name, bytes)` to stage an image and obtain a command for `submit`. Use `scene.load(gltf_bytes)` as the first command in a batch to swap the scene. The load, changes and acknowledgement belong to the same transaction. Polling renews the lease. Exit the context to request a clean quit. Run behind a regular Kodi Program entry point and wait for the native acknowledgement before telling the user the changes succeeded.

## Read pose and implement points of interest

`scene.latest_pose()` queries the active session. After a normal `scene.poll()`, `scene.poll_pose()` returns the most recent unseen pose, if any. It coalesces changes, so intermediate poses are optional. Each snapshot has the session ID, positive scene `generation`, positive rendered `frame`, world `position`, normalized `forward`, `yaw` and `pitch`. A scene replacement advances the generation and invalidates the previous snapshot. Closing the session clears the live state.

The player viewpoint is the camera in this build. Coordinates are glTF scene units with +Y up. The zero-angle forward vector is −Z, positive yaw turns left around +Y and wraps into [−π, π], and pitch is zero. J and L rotate in place. Scene Playground associates two app-owned points with known scene coordinates, tests distance and the dot product against a facing cone, and uses confirmation for activation. The cone does not test occlusion.

## Author a scene

Use Blender's glTF 2.0 export or the original procedural generator in `tools/assets.py`. Use named mesh objects with ASCII letters, digits, underscores and hyphens, one opaque base colour material per mesh, triangle indices, float positions/normals/UV0, and self-contained textures. Export a GLB for private tests or embed all resources in `.gltf`. Flatten parent links while preserving world transforms. Apply modifiers and remove unused cameras, animations, skins and optional extensions. Name scenic geometry `decor_…` to skip it when selecting interactive objects. Export within the asset budgets in [SECURITY.md](SECURITY.md). The Blender 4.5 LTS fixture demonstrates two independent textured meshes, their editable material nodes and object transforms. [Blender export experiment](QUALIFICATION.md) · [Blender glTF export documentation](https://docs.blender.org/manual/en/latest/addons/scene_gltf2.html)

Original `.gltf` sources live under `assets/`, outside installable add-on roots. `tools/package.py` pins each program's scene ID, source URL when configured, license, byte count and SHA-256. A new scene is acquired using the Program's **Download scene** confirmation. The display pipeline has one perspective camera and basic shading. Full glTF rendering features and general Blender exports outside the supported subset await their own qualification.
