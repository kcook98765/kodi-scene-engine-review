# SPDX-License-Identifier: GPL-2.0-or-later
"""Enable only KSE add-ons already staged into the bwrap harness's scratch profile."""
import json
import xbmc
import xbmcvfs

if xbmcvfs.translatePath('special://home').rstrip('/') != '/test/profile':
    raise RuntimeError('This test requires the isolated scratch profile')


def rpc(method, **params):
    return json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1,
                                                      'method': method, 'params': params})))


for identity in ('repository.kodiscene.fixture', 'game.kodiscene', 'script.module.kodiscene', 'script.kodiscene.playground',
                 'script.kodiscene.gallery'):
    before = rpc('Addons.GetAddonDetails', addonid=identity, properties=['enabled', 'version'])
    if 'result' not in before:
        continue
    after = rpc('Addons.SetAddonEnabled', addonid=identity, enabled=True)
    xbmc.log(f'KSE fixture enable {identity} {before.get("result")} {after}', xbmc.LOGINFO)

xbmc.log('KSE fixture bootstrap finished', xbmc.LOGINFO)
