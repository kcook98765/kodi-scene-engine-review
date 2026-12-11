# SPDX-License-Identifier: GPL-2.0-or-later
"""Check that the offline fixture is Kodi's only source of available packages."""
import json

import xbmc
import xbmcvfs

if xbmcvfs.translatePath('special://home').rstrip('/') != '/test/profile':
    raise RuntimeError('Disposable virtual-seat profile required')

REPOSITORY = 'repository.kodiscene.fixture'
TARGETS = {'game.kodiscene', 'script.module.kodiscene', 'script.kodiscene.playground',
           'script.kodiscene.gallery'}


def request(method, **params):
    response = json.loads(xbmc.executeJSONRPC(json.dumps({
        'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params,
    })))
    if 'result' not in response:
        raise RuntimeError(f'{method} failed: {response.get("error")}')
    return response['result']


def addons(**params):
    result = request('Addons.GetAddons', **params)
    return {entry['addonid'] for entry in result.get('addons', [])}


if TARGETS & addons(installed=True):
    raise RuntimeError('KSE add-on already registered before installation')
repos = addons(type='xbmc.addon.repository', installed=True)
if repos != {REPOSITORY, 'repository.xbmc.org'}:
    raise RuntimeError('Unexpected repositories in disposable Kodi')
# The bundled repository is required by Piers and remains registered. The
# fixture's disconnected namespace prevents it from fetching an index.
if request('Addons.SetAddonEnabled', addonid=REPOSITORY, enabled=True) != 'OK':
    raise RuntimeError('Could not enable the disposable fixture repository')
xbmc.log('KSE installer preflight: targets absent; fixture is the only added repository', xbmc.LOGINFO)
xbmc.executebuiltin('UpdateAddonRepos')
monitor = xbmc.Monitor()
for _ in range(60):
    if addons(installed=False) == TARGETS:
        xbmc.log('KSE installer: all four packages available from offline repository', xbmc.LOGINFO)
        break
    if monitor.waitForAbort(0.2):
        raise RuntimeError('Kodi shut down during repository refresh')
else:
    raise RuntimeError('Offline repository did not offer exactly the four KSE packages')
