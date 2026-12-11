# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the exact installed KSE boundary from Kodi Python in a scratch profile."""
import os
from pathlib import Path
import time

import xbmc
import xbmcvfs

from kodiscene import Session, SessionError, tag, transform

if xbmcvfs.translatePath('special://home').rstrip('/') != '/test/profile':
    raise RuntimeError('This experiment requires the isolated scratch profile')


def evidence(message):
    xbmc.log('KSE bridge qualification ' + message, xbmc.LOGINFO)


def expect_rejected(scene, monitor, *commands):
    try:
        scene.wait_result(monitor, scene.submit(*commands))
    except SessionError as error:
        if str(error) == 'Kodi scene rejected the batch (rejected)':
            return
        raise
    raise AssertionError('Invalid KSE command was accepted')


def expect_confirm(scene, monitor, value):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and not monitor.waitForAbort(0.05):
        lifecycle, events = scene.poll()
        if lifecycle != 'ready':
            break
        for event in events:
            if (event.name, event.tag) != ('beacon', value):
                raise AssertionError('A rejected command mutated the selection')
            return
    raise RuntimeError('No native keyboard selection was received')


def expect_pose(scene, monitor, generation):
    for _ in range(40):
        pose = scene.latest_pose()
        if pose is not None and pose.session == scene.identity and pose.generation == generation:
            evidence(f'pose generation {generation}, rendered frame {pose.frame}')
            return
        if monitor.waitForAbort(0.05):
            break
    raise RuntimeError('No current pose was published for the expected scene generation')


def run():
    monitor = xbmc.Monitor()
    authored = Path('/test/fixtures/valid.gltf').read_bytes()
    glb = Path('/test/fixtures/valid.glb').read_bytes()
    with Session(authored) as scene:
        scene.launch('KSE test scene')
        scene.wait_ready(monitor)
        expect_pose(scene, monitor, 1)
        scene.wait_result(monitor, scene.submit(tag('beacon', 701), transform('beacon', 0.2, 0, 0, 0.2)))
        try:
            Session(authored)
        except SessionError as error:
            if 'Another scene app owns' not in str(error):
                raise
        else:
            raise AssertionError('Another app acquired the player lease')
        expect_rejected(scene, monitor, tag('beacon', 999), transform('missing', 0, 0, 0))
        expect_rejected(scene, monitor, tag('beacon', 998), scene.texture('beacon', b'invalid artwork'))
        evidence('ready for first confirm')
        expect_confirm(scene, monitor, 701)
        evidence('rollback and isolation verified')
        scene.wait_result(monitor, scene.submit(scene.load(glb), tag('beacon', 702)))
        expect_pose(scene, monitor, 2)
        evidence('ready for GLB confirm')
        expect_confirm(scene, monitor, 702)
        evidence('GLB scene replacement verified')
        os.close(scene.launcher)
        scene.launcher = None
        for _ in range(60):
            result = scene.result()
            if result is not None and result.lifecycle == 'expired':
                evidence('launcher loss expired its exact session')
                break
            if monitor.waitForAbort(0.05):
                return
        else:
            raise RuntimeError('Native engine held a dead launcher lease')
    evidence('done')


run()
