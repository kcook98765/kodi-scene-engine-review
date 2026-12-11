# SPDX-License-Identifier: GPL-2.0-or-later
"""Load the Blender fixture and receive real Kodi Game API selections."""
from pathlib import Path
import time

import xbmc
import xbmcvfs

from kodiscene import Session, tag

if xbmcvfs.translatePath('special://home').rstrip('/') != '/test/profile':
    raise RuntimeError('This experiment requires the isolated scratch profile')


def complete_selections(scene, monitor):
    expected = {('Amber_Cube', 411), ('Blue_Sphere', 412)}
    deadline = time.monotonic() + 14
    while expected and time.monotonic() < deadline and not monitor.waitForAbort(0.05):
        lifecycle, events = scene.poll()
        if lifecycle != 'ready':
            break
        for event in events:
            expected.remove((event.name, event.tag))
            xbmc.log(f'KSE Blender selected {event.name} {event.tag}', xbmc.LOGINFO)
    if expected:
        raise RuntimeError('Blender fixture did not return both native selections')


def run():
    monitor = xbmc.Monitor()
    with Session(Path('/test/fixtures/blender.glb').read_bytes()) as scene:
        scene.launch('Blender GLB fixture')
        scene.wait_ready(monitor)
        scene.wait_result(monitor, scene.submit(tag('Amber_Cube', 411), tag('Blue_Sphere', 412)))
        xbmc.log('KSE Blender ready for confirmation', xbmc.LOGINFO)
        complete_selections(scene, monitor)
        while not monitor.waitForAbort(0.05):
            state, _ = scene.poll()
            if state != 'ready':
                break
    xbmc.log('KSE Blender done', xbmc.LOGINFO)


run()
