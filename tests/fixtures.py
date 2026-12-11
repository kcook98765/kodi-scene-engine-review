# SPDX-License-Identifier: GPL-2.0-or-later
import base64
import copy
import json
import pathlib
import struct
import sys

root = pathlib.Path(sys.argv[1])
root.mkdir(parents=True, exist_ok=True)
source = pathlib.Path('assets/playground.gltf').read_bytes()
scene = json.loads(source)
(root / 'valid.gltf').write_bytes(source)


def variant(name, edit):
    data = copy.deepcopy(scene)
    edit(data)
    (root / name).write_text(json.dumps(data), encoding='utf-8')


variant('external.gltf', lambda d: d['buffers'][0].update(uri='assets.bin'))
variant('duplicate.gltf', lambda d: d['nodes'][1].update(name=d['nodes'][0]['name']))
variant('bounds.gltf', lambda d: d['accessors'][0].update(count=9999999))
variant('views.gltf', lambda d: d['bufferViews'][0].update(byteOffset=10**15))
variant('sparse.gltf', lambda d: d['accessors'][0].update(sparse={'count': 1}))
variant('remote.gltf', lambda d: d['images'][0].update(uri='https://example.invalid/poster.png'))
variant('invalidimage.gltf', lambda d: d['images'][0].update(uri='data:image/png;base64,QUJDRA=='))
variant('cycle.gltf', lambda d: d['nodes'][0].update(children=[0]))
variant('depth.gltf', lambda d: d['nodes'][0].update(translation=[1e10, 0, 0]))
variant('badpath.gltf', lambda d: d['nodes'][0].update(name='../b'))
variant('empty.gltf', lambda d: d['scenes'][0].update(nodes=[]))

data = copy.deepcopy(scene)
encoded = data['buffers'][0].pop('uri').split(',', 1)[1]
binary = base64.b64decode(encoded)
binary += b'\0' * (-len(binary) % 4)
manifest = json.dumps(data, separators=(',', ':')).encode()
manifest += b' ' * (-len(manifest) % 4)
length = 12 + 8 + len(manifest) + 8 + len(binary)
(root / 'valid.glb').write_bytes(struct.pack('<4sII', b'glTF', 2, length) +
                               struct.pack('<I4s', len(manifest), b'JSON') + manifest +
                               struct.pack('<I4s', len(binary), b'BIN\0') + binary)
