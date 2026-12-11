# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
import math

import xbmc
import xbmcaddon
import xbmcgui

from kodiscene import Pose, Session, SessionError, tag, transform
from kodiscene.download import acquire_scene

ADDON = xbmcaddon.Addon('script.kodiscene.playground')
POINTS = {'left_kiosk': (-1, 0.12, 3), 'right_kiosk': (1, 0.12, 3)}


def points_of_interest(pose: Pose) -> tuple[set[str], str | None]:
    nearby: set[str] = set()
    facing: list[tuple[float, str]] = []
    for name, position in POINTS.items():
        direction = tuple(coordinate - origin for coordinate, origin in zip(position, pose.position))
        distance = math.hypot(*direction)
        if distance <= 4:
            nearby.add(name)
            alignment = sum(a * b for a, b in zip(direction, pose.forward))
            if alignment >= distance * math.cos(0.24):
                facing.append((alignment / distance if distance else 1, name))
    return nearby, max(facing)[1] if facing else None


def run():
    monitor = xbmc.Monitor()
    data = acquire_scene(ADDON, Path(__file__).parents[1] / 'scene-source.json', 'playground', monitor)
    if data is None:
        return
    with Session(data) as scene:
        scene.launch(ADDON.getAddonInfo('name'))
        scene.wait_ready(monitor)
        changes = (transform('beacon', 0, 0.22, 0, 0.4), tag('beacon', 101), tag('arch', 102))
        scene.wait_result(monitor, scene.submit(*changes))
        xbmc.log('KSE Playground interactive', xbmc.LOGDEBUG)
        nearby: set[str] = set()
        active = None
        while not monitor.waitForAbort(0.08):
            state, events = scene.poll()
            pose = scene.poll_pose()
            if pose is not None and pose.session == scene.identity and pose.generation == 1:
                current, facing = points_of_interest(pose)
                if current != nearby:
                    xbmc.log(f'KSE POI enter {sorted(current - nearby)} leave {sorted(nearby - current)}',
                             xbmc.LOGDEBUG)
                if facing != active:
                    xbmc.log(f'KSE POI active {facing or "none"} at frame {pose.frame}, '
                             f'position {pose.position}, yaw {pose.yaw:.2f}', xbmc.LOGDEBUG)
                nearby, active = current, facing
            for event in events:
                if active is not None:
                    xbmc.log(f'KSE POI activate {active}', xbmc.LOGDEBUG)
                    point = ADDON.getLocalizedString(32006 if active == 'left_kiosk' else 32007)
                    message = ADDON.getLocalizedString(32005).format(point)
                else:
                    message = ADDON.getLocalizedString(32000).format(event.name)
                xbmc.log(f'KSE Playground selection {event.name} {event.tag}', xbmc.LOGDEBUG)
                xbmcgui.Dialog().notification(ADDON.getAddonInfo('name'),
                                              message)
            if state != 'ready':
                break
    xbmc.log('KSE Playground done', xbmc.LOGDEBUG)


def main():
    try:
        run()
    except (OSError, SessionError) as error:
        xbmc.log(f'KSE Playground error: {error}', xbmc.LOGDEBUG)
        xbmcgui.Dialog().notification(ADDON.getAddonInfo('name'), ADDON.getLocalizedString(32001),
                                      xbmcgui.NOTIFICATION_ERROR)
