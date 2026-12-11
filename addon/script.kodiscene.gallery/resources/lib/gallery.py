# SPDX-License-Identifier: GPL-2.0-or-later
import json
from pathlib import Path
from urllib.parse import quote, unquote

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from kodiscene import MAX_IMAGE, Session, SessionError, tag
from kodiscene.download import acquire_scene

ADDON = xbmcaddon.Addon('script.kodiscene.gallery')
FRAMES = ('poster_left', 'poster_center', 'poster_right')


def movies():
    request = {'jsonrpc': '2.0', 'id': 1, 'method': 'VideoLibrary.GetMovies',
               'params': {'limits': {'start': 0, 'end': len(FRAMES)}, 'properties': ['art'],
                          'sort': {'method': 'label', 'order': 'ascending'}}}
    reply = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    return reply.get('result', {}).get('movies', [])[:len(FRAMES)]


def poster(value):
    if not isinstance(value, str) or not 0 < len(value) <= 2048:
        return None
    if value.startswith('image://'):
        encoded = value[len('image://'):].rstrip('/')
        local = unquote(encoded)
    else:
        local = value
        value = 'image://' + quote(local, safe='') + '/'
    if local.startswith('special://'):
        local = xbmcvfs.translatePath(local)
    if not local.startswith('/') or local.startswith('//') or '\0' in local:
        return None
    if local.lower().endswith(('.png', '.jpg', '.jpeg')):
        try:
            with xbmcvfs.File(value) as image:
                data = bytes(image.readBytes(MAX_IMAGE + 1))
            if 0 < len(data) <= MAX_IMAGE:
                return data
        except (OSError, ValueError, RuntimeError):
            pass
    return None


def run():
    monitor = xbmc.Monitor()
    data = acquire_scene(ADDON, Path(__file__).parents[1] / 'scene-source.json', 'gallery', monitor)
    if data is None:
        return
    records = movies()
    posters = [poster(movie.get('art', {}).get('poster')) for movie in records]
    labels = {}
    with Session(data) as scene:
        artwork = []
        tags = []
        for frame, movie, data in zip(FRAMES, records, posters):
            identifier = movie.get('movieid')
            if type(identifier) is not int or not 0 < identifier < 1 << 32:
                continue
            labels[identifier] = movie.get('label', '')
            tags.append(tag(frame, identifier))
            if data:
                artwork.append((frame, scene.texture(frame, data)))
        scene.launch(ADDON.getAddonInfo('name'))
        scene.wait_ready(monitor)
        if tags:
            scene.wait_result(monitor, scene.submit(*tags))
        for frame, texture in artwork:
            try:
                scene.wait_result(monitor, scene.submit(texture))
                xbmc.log(f'KSE Gallery applied artwork to {frame} through Kodi image VFS', xbmc.LOGDEBUG)
            except SessionError as error:
                xbmc.log(f'KSE Gallery retained the authored poster: {error}', xbmc.LOGDEBUG)
        xbmc.log(f'KSE Gallery interactive, {len(labels)} movie IDs', xbmc.LOGDEBUG)
        while not monitor.waitForAbort(0.08):
            state, events = scene.poll()
            for event in events:
                xbmc.log(f'KSE Gallery selection {event.name} {event.tag}', xbmc.LOGDEBUG)
                title = labels.get(event.tag) or ADDON.getLocalizedString(32000)
                xbmcgui.Dialog().notification(ADDON.getAddonInfo('name'), title)
            if state != 'ready':
                break
    xbmc.log('KSE Gallery done', xbmc.LOGDEBUG)


def main():
    try:
        run()
    except (OSError, ValueError, SessionError) as error:
        xbmc.log(f'KSE Gallery error: {error}', xbmc.LOGDEBUG)
        xbmcgui.Dialog().notification(ADDON.getAddonInfo('name'), ADDON.getLocalizedString(32001),
                                      xbmcgui.NOTIFICATION_ERROR)
