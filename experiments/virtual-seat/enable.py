# SPDX-License-Identifier: GPL-2.0-or-later
"""Enable only the pre-seeded add-ons in the virtual-seat fixture profile."""
import json
import xbmc
import xbmcvfs

if xbmcvfs.translatePath('special://home').rstrip('/') != '/test/profile':
    raise RuntimeError('Disposable virtual-seat profile required')


def request(method, **params):
    return json.loads(xbmc.executeJSONRPC(json.dumps({
        'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params,
    })))


for identity in ('game.kodiscene', 'script.module.kodiscene', 'script.kodiscene.playground', 'script.kodiscene.gallery'):
    if 'result' in request('Addons.GetAddonDetails', addonid=identity):
        if request('Addons.SetAddonEnabled', addonid=identity, enabled=True).get('result') != 'OK':
            raise RuntimeError(f'Could not enable {identity}')
xbmc.log('KSE virtual-seat fixture enabled', xbmc.LOGINFO)
