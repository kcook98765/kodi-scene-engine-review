# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate KSE's original glTF scenes and add-on artwork."""
import argparse
import base64
from dataclasses import dataclass
import itertools
import json
import math
from pathlib import Path
import struct
import subprocess
import zlib

ROOT = Path(__file__).resolve().parents[1]


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


def png(width, height, pixel):
    scan = bytearray()
    for y in range(height):
        scan.append(0)
        scan.extend(itertools.chain.from_iterable(pixel(x, y) for x in range(width)))
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
            chunk(b'IDAT', zlib.compress(scan, 9)) + chunk(b'IEND', b''))


def blend(a, b, weight):
    return tuple(round(x + (y - x) * weight) for x, y in zip(a, b))


def tiles(low, high, size=64):
    return png(size, size, lambda x, y: blend(low, high, ((x // 8) ^ (y // 8)) % 2 * 0.65 +
                                             0.25 * (x / size)))


PALETTES = (((29, 44, 83), (14, 157, 157), (237, 192, 104)),
            ((49, 24, 49), (134, 51, 67), (241, 172, 83)),
            ((14, 47, 65), (107, 76, 117), (207, 208, 124)))


def poster(number):
    low, high, light = PALETTES[number]

    def pixel(x, y):
        u, v = x / 191, y / 271
        ridge = 0.45 + 0.12 * math.sin(u * 13 + number) + 0.05 * math.sin(u * 24)
        circle = (u - 0.48) ** 2 + ((v - 0.36) * 1.25) ** 2 < 0.10 ** 2
        border = min(u, 1 - u, v, 1 - v)
        if border < 0.035 or 0.062 < border < 0.070 or circle:
            return light
        if v > ridge:
            return blend(low, high, (1 - v) * 0.88 + 0.12)
        return blend(low, high, 0.12 + v * 0.85)

    return png(192, 272, pixel)


@dataclass
class Mesh:
    positions: list
    normals: list
    texcoords: list
    indices: list

    def append(self, corners, normal):
        index = len(self.positions)
        self.positions.extend(corners)
        self.normals.extend([normal] * len(corners))
        self.texcoords.extend(((0, 1), (1, 1), (1, 0), (0, 0))[:len(corners)])
        self.indices.extend(index + i for i in ((0, 1, 2, 0, 2, 3) if len(corners) == 4 else (0, 1, 2)))

    def box(self, center, dims):
        corners = [tuple(c + s * d / 2 for c, s, d in zip(center, signs, dims))
                   for signs in ((-1,-1,-1), (1,-1,-1), (1,1,-1), (-1,1,-1),
                                 (-1,-1,1), (1,-1,1), (1,1,1), (-1,1,1))]
        faces = ((4,5,6,7), (1,0,3,2), (0,4,7,3), (5,1,2,6), (3,7,6,2), (0,1,5,4))
        normals = ((0,0,1), (0,0,-1), (-1,0,0), (1,0,0), (0,1,0), (0,-1,0))
        for face, normal in zip(faces, normals):
            self.append([corners[i] for i in face], normal)
        return self

    def diamond(self):
        rim = ((0.75, 0, 0), (0, 0, 0.65), (-0.75, 0, 0), (0, 0, -0.65))
        for i, a in enumerate(rim):
            b = rim[(i + 1) % len(rim)]
            normal = (a[0] + b[0], 0.55, a[2] + b[2])
            self.append((a, b, (0, 1.22, 0)), normal)
            self.append((b, a, (0, -0.65, 0)), (normal[0], -normal[1], normal[2]))
        return self


def empty():
    return Mesh([], [], [], [])


class Gltf:
    def __init__(self):
        self.raw = bytearray()
        self.data = {key: [] for key in ('nodes', 'meshes', 'accessors', 'bufferViews',
                                         'materials', 'textures', 'images')}
        self.data.update(asset={'version': '2.0', 'generator': 'Kodi Scene Engine tools/assets.py'}, scene=0,
                         scenes=[{'nodes': []}])

    def add(self, key, value):
        result = len(self.data[key])
        self.data[key].append(value)
        return result

    def accessor(self, values, kind='f', shape='VEC3'):
        self.raw.extend(b'\0' * (-len(self.raw) % 4))
        offset = len(self.raw)
        flat = list(itertools.chain.from_iterable(values)) if shape != 'SCALAR' else values
        self.raw.extend(struct.pack('<' + kind * len(flat), *flat))
        view = self.add('bufferViews', {'buffer': 0, 'byteOffset': offset, 'byteLength': len(self.raw) - offset})
        info = {'bufferView': view, 'componentType': 5126 if kind == 'f' else 5123,
                'count': len(values), 'type': shape}
        if shape == 'VEC3':
            info['min'] = [min(coordinates) for coordinates in zip(*values)]
            info['max'] = [max(coordinates) for coordinates in zip(*values)]
        return self.add('accessors', info)

    def object(self, name, mesh, position, image, rotation=0):
        material = {'metallicFactor': 0, 'roughnessFactor': 1}
        if image:
            source = self.add('images', {'uri': 'data:image/png;base64,' + base64.b64encode(image).decode()})
            texture = self.add('textures', {'source': source})
            material['baseColorTexture'] = {'index': texture}
        material_id = self.add('materials', {'pbrMetallicRoughness': material})
        primitive = {'attributes': {'POSITION': self.accessor(mesh.positions),
                                    'NORMAL': self.accessor(mesh.normals),
                                    'TEXCOORD_0': self.accessor(mesh.texcoords, shape='VEC2')},
                     'indices': self.accessor(mesh.indices, kind='H', shape='SCALAR'), 'material': material_id}
        mesh_id = self.add('meshes', {'primitives': [primitive]})
        node = self.add('nodes', {'name': name, 'mesh': mesh_id, 'translation': position,
                                  'rotation': [0, math.sin(rotation/2), 0, math.cos(rotation/2)]})
        self.data['scenes'][0]['nodes'].append(node)

    def save(self, path):
        self.data['buffers'] = [{'byteLength': len(self.raw), 'uri': 'data:application/octet-stream;base64,' +
                                  base64.b64encode(self.raw).decode()}]
        path.write_text(json.dumps(self.data, indent=2) + '\n', encoding='utf-8')


def playground(path):
    scene = Gltf()
    scene.object('beacon', empty().box((0, 0, 0), (0.73, 1.55, 0.73)).box((0, 0.74, 0), (1, 0.2, 1)),
                 (-1.8, -0.08, -0.22), tiles((17, 86, 101), (104, 222, 210)), 0.26)
    arch = empty().box((-0.52, 0.02, 0), (0.27, 1.72, 0.48)).box((0.52, 0.02, 0), (0.27, 1.72, 0.48))
    arch.box((0, 0.83, 0), (1.32, 0.28, 0.52)).box((0, -0.75, 0), (1.27, 0.22, 0.52))
    scene.object('arch', arch, (0, 0, -0.32), tiles((53, 34, 84), (194, 132, 223)), -0.15)
    scene.object('gem', empty().diamond(), (1.8, 0.12, -0.15), tiles((122, 50, 30), (245, 183, 82)), 0.36)
    scene.object('decor_base', empty().box((0, 0, 0), (6.1, 0.26, 3.0)), (0, -1.08, -0.45),
                 tiles((11, 25, 49), (30, 62, 75)))
    scene.save(path)


def gallery(path):
    scene = Gltf()
    for i, position in enumerate(('left', 'center', 'right')):
        origin = ((i - 1) * 1.78, 0.35 if i == 1 else 0.17, -0.38 if i == 1 else -0.72)
        angle = (1 - i) * 0.18
        frame = empty().box((0, 0, -0.064), (1.44, 2.00, 0.14))
        scene.object('poster_' + position, empty().box((0, 0, 0), (1.26, 1.82, 0.028)),
                     origin, poster(i), angle)
        scene.object('decor_frame_' + position, frame, origin, tiles((87, 44, 20), (213, 170, 93)), angle)
    scene.object('decor_floor', empty().box((0, 0, 0), (9.1, 0.18, 5.0)), (0, -1.25, -1.38),
                 tiles((33, 15, 25), (69, 25, 43)))
    scene.object('decor_wall', empty().box((0, 0, 0), (8.3, 3.7, 0.12)), (0, 0.68, -1.94),
                 tiles((20, 22, 42), (35, 40, 65)))
    scene.save(path)


def brand(width, height, accent):
    def pixel(x, y):
        u, v = x / width - 0.5, y / height - 0.5
        angle = math.atan2(v, u)
        radius = math.hypot(u, v)
        edge = math.cos(math.pi / 6) / math.cos((angle + math.pi / 6) % (math.pi / 3) - math.pi / 6)
        if abs(radius - edge * 0.29) < .012 or abs(v + 0.56 * abs(u) - 0.038) < 0.009 and abs(u) < .19:
            return blend(accent, (255, 244, 219), 0.45)
        if radius < edge * 0.27:
            return blend((17, 28, 45), accent, 0.25 + 0.25 * (u + 0.45))
        return blend((7, 15, 32), (28, 49, 70), max(0, 0.95 - radius * 1.7))
    return png(width, height, pixel)


def main():
    args = argparse.ArgumentParser()
    args.add_argument('--ffmpeg', default='ffmpeg')
    args.add_argument('--fixture', type=Path, help='Write three original test posters to a scratch directory')
    options = args.parse_args()
    if options.fixture:
        options.fixture.mkdir(parents=True, exist_ok=True)
        for i in range(3):
            (options.fixture / f'poster-{i}.png').write_bytes(poster(i))
        return
    for name, generate in (('playground', playground), ('gallery', gallery)):
        generate(ROOT / 'assets' / f'{name}.gltf')
    for addon, color in zip(sorted((ROOT / 'addon').iterdir()),
                            ((47, 166, 165), (215, 131, 62), (133, 93, 201), (62, 147, 194))):
        (addon / 'icon.png').write_bytes(brand(256, 256, color))
        subprocess.run([options.ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-threads', '1',
                        '-filter_threads', '1', '-f', 'image2pipe', '-i', '-', '-frames:v', '1',
                        '-c:v', 'mjpeg', '-threads', '1', '-q:v', '3', str(addon / 'fanart.jpg')],
                       input=brand(1280, 720, color), check=True)


if __name__ == '__main__':
    main()
