# SPDX-License-Identifier: GPL-2.0-or-later
"""Acquire an original, package-pinned scene only after the app obtains consent."""
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from . import MAX_SCENE, SessionError, _DIRECTORY, _NOFOLLOW, _private


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_manifest(path, scene_id):
    with path.open('rb') as source:
        raw = source.read(2049)
    try:
        manifest = json.loads(raw)
        if (len(raw) > 2048 or not isinstance(manifest, dict) or
                set(manifest) != {'version', 'scene', 'url', 'size', 'sha256', 'license'} or
                manifest['version'] != 1 or manifest['scene'] != scene_id or
                manifest['license'] != 'GPL-2.0-or-later' or type(manifest['size']) is not int or
                not 0 < manifest['size'] <= MAX_SCENE or
                re.fullmatch(r'[a-f0-9]{64}', manifest['sha256']) is None):
            raise ValueError('invalid download manifest')
        if manifest['url'] is not None:
            url = urlsplit(manifest['url'])
            if (url.scheme != 'https' or not re.fullmatch(r'[A-Za-z0-9.-]+(?::[0-9]{1,5})?', url.netloc) or
                    not re.fullmatch(r'(?:/[A-Za-z0-9_-]+)*/' + re.escape(scene_id) + r'\.gltf', url.path) or
                    url.query or url.fragment or url.geturl() != manifest['url'] or
                    (url.port is not None and not 1 <= url.port <= 65535)):
                raise ValueError('invalid scene endpoint')
    except (TypeError, ValueError) as error:
        raise SessionError('Invalid pinned scene manifest') from error
    return manifest


def verify(data, manifest):
    if len(data) != manifest['size'] or hashlib.sha256(data).hexdigest() != manifest['sha256']:
        raise SessionError('Scene size or SHA-256 verification failed')
    try:
        gltf = json.loads(data)
        limits = {'scenes': 1, 'buffers': 1, 'nodes': 16, 'meshes': 16, 'images': 16,
                  'materials': 16, 'textures': 16, 'accessors': 128, 'bufferViews': 128,
                  'extensionsRequired': 0, 'extensionsUsed': 0, 'skins': 0, 'animations': 0}
        if (gltf['asset']['version'] != '2.0' or any(not isinstance(gltf.get(key, []), list) or
                len(gltf.get(key, [])) > count for key, count in limits.items()) or
                len(gltf['buffers']) != 1 or len(gltf['scenes']) != 1 or not gltf['nodes'] or
                not gltf['buffers'][0]['uri'].startswith('data:application/octet-stream;base64,') or
                any(not image['uri'].startswith(('data:image/png;base64,', 'data:image/jpeg;base64,'))
                    for image in gltf.get('images', [])) or
                any(type(field['count']) is not int or not 0 < field['count'] <= 98304
                    for field in gltf['accessors'])):
            raise ValueError('unsupported scene structure')
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as error:
        raise SessionError('Scene must be a bounded self-contained glTF 2.0 file') from error
    return data


def fetch(manifest, cancelled, progress):
    if cancelled():
        return None
    deadline = time.monotonic() + 30
    size = manifest['size']
    data = bytearray()
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(manifest['url'], timeout=6) as response:
            if (response.status != 200 or response.geturl() != manifest['url'] or
                    response.headers.get_all('Content-Length') != [str(size)] or
                    response.headers.get('Content-Encoding', 'identity') != 'identity'):
                raise SessionError('Unexpected scene download response')
            while len(data) < size:
                if cancelled():
                    return None
                if time.monotonic() >= deadline:
                    raise SessionError('Scene download exceeded its time limit')
                chunk = response.read1(min(65536, size - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                progress(len(data) * 100 // size)
    except (OSError, HTTPException, URLError) as error:
        raise SessionError('Scene HTTPS download failed') from error
    return None if cancelled() else verify(bytes(data), manifest)


def cached(directory, manifest):
    try:
        fd = os.open('scene.gltf', os.O_RDONLY | _NOFOLLOW, dir_fd=directory)
        with os.fdopen(fd, 'rb') as source:
            _private(source.fileno(), replaced=True)
            return verify(source.read(manifest['size'] + 1), manifest)
    except (FileNotFoundError, SessionError):
        return None


def store(directory, data):
    name = 'download-' + secrets.token_hex(16)
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
        os.replace(name, 'scene.gltf', src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        try:
            os.unlink(name, dir_fd=directory)
        except FileNotFoundError:
            pass


def acquire_scene(addon, manifest_path, scene_id, monitor):
    import xbmcgui
    import xbmcvfs

    manifest = read_manifest(manifest_path, scene_id)
    profile = Path(xbmcvfs.translatePath(addon.getAddonInfo('profile')))
    if not profile.is_absolute():
        raise SessionError('Scene cache requires a local Kodi profile')
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    parent = os.open(profile, _DIRECTORY)
    try:
        try:
            os.mkdir('scene-cache', 0o700, dir_fd=parent)
        except FileExistsError:
            pass
        directory = os.open('scene-cache', _DIRECTORY, dir_fd=parent)
    finally:
        os.close(parent)
    try:
        _private(directory, directory=True)
        data = cached(directory, manifest)
        if data is not None:
            return data
        heading = addon.getLocalizedString(32002)
        if manifest['url'] is None:
            xbmcgui.Dialog().notification(heading, addon.getLocalizedString(32004))
            return None
        message = addon.getLocalizedString(32003).format(addon.getAddonInfo('name'), manifest['url'],
                                                       manifest['license'], manifest['size'])
        if not xbmcgui.Dialog().yesno(heading, message):
            return None
        dialog = xbmcgui.DialogProgress()
        dialog.create(heading, addon.getAddonInfo('name'))
        try:
            data = fetch(manifest, lambda: monitor.abortRequested() or dialog.iscanceled(), dialog.update)
        finally:
            dialog.close()
        if data is not None:
            store(directory, data)
        return data
    finally:
        os.close(directory)
