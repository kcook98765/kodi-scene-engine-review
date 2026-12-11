# SPDX-License-Identifier: GPL-2.0-or-later
"""Build deterministic private packages and their corresponding source archive."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
from urllib.parse import urlsplit
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
IDS = ('game.kodiscene', 'script.module.kodiscene', 'script.kodiscene.playground', 'script.kodiscene.gallery')


def source_files(root):
    return sorted(path for path in root.rglob('*') if path.is_file() and not path.is_symlink() and
                  not any(part.startswith('.') or part == '__pycache__' for part in path.relative_to(root).parts))


def write_zip(path, entries):
    names = set()
    with ZipFile(path, 'w', compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name, source in sorted(entries):
            if name in names or '\\' in name or '..' in name.split('/') or name.startswith('/'):
                raise ValueError(f'invalid or duplicate member {name}')
            names.add(name)
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            data = source if isinstance(source, bytes) else source.read_bytes()
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise OSError(f'invalid archive {path}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--native', type=Path, default=ROOT / 'build/game.kodiscene/game.kodiscene.so')
    parser.add_argument('--output', type=Path, default=ROOT / 'build/packages',
                        help='Empty output directory. Existing package sets are preserved.')
    parser.add_argument('--scene-origin', help='Coordinator-approved private HTTPS origin for original scene data')
    args = parser.parse_args()
    if args.scene_origin:
        url = urlsplit(args.scene_origin)
        if (url.scheme != 'https' or not re.fullmatch(r'[A-Za-z0-9.-]+(?::[0-9]{1,5})?', url.netloc) or
            not re.fullmatch(r'(?:/[A-Za-z0-9_-]+)*/?', url.path) or url.query or url.fragment or
            (url.port is not None and not 1 <= url.port <= 65535)):
            parser.error('Scene origin must be a plain HTTPS origin or fixed path prefix')
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        parser.error('Use an empty output directory to preserve existing packages')
    packages = []
    for addon in IDS:
        root = ROOT / 'addon' / addon
        manifest = ElementTree.parse(root / 'addon.xml').getroot()
        if manifest.get('id') != addon:
            raise ValueError(f'invalid add-on identity {addon}')
        version = manifest.attrib['version']
        suffix = '-linux-x86_64' if addon == IDS[0] else ''
        archive = args.output / f'{addon}-{version}{suffix}.zip'
        entries = [(f'{addon}/{source.relative_to(root).as_posix()}', source) for source in source_files(root)]
        if any(not name.endswith(('/icon.png', '/fanart.jpg')) and Path(name).suffix.lower() in
               {'.gltf', '.glb', '.bin', '.png', '.jpg', '.jpeg', '.webp', '.zip'} for name, _ in entries):
            raise ValueError(f'Unexpected bundled scene or sidecar in {addon}')
        entries.append((f'{addon}/assets.md', ROOT / 'ASSETS.md'))
        if addon in IDS[2:]:
            scene_id = addon.rsplit('.', 1)[1]
            scene = ROOT / 'assets' / f'{scene_id}.gltf'
            data = scene.read_bytes()
            url = args.scene_origin.rstrip('/') + '/' + scene.name if args.scene_origin else None
            manifest = dict(version=1, scene=scene_id, url=url, size=len(data),
                            sha256=hashlib.sha256(data).hexdigest(), license='GPL-2.0-or-later')
            entries.append((f'{addon}/resources/scene-source.json', (json.dumps(manifest) + '\n').encode('ascii')))
        if addon == IDS[0]:
            entries.append((f'{addon}/game.kodiscene.so', args.native))
            entries.append((f'{addon}/dependencies.md', ROOT / 'DEPENDENCIES.md'))
            for notice in source_files(ROOT / 'licenses'):
                entries.append((f'{addon}/licenses/{notice.name}', notice))
        write_zip(archive, entries)
        packages.append(archive)
    sources = args.output / 'kodi-scene-engine-source.zip'
    roots = [ROOT / name for name in ('addon', 'assets', 'cmake', 'game.kodiscene', 'native', 'third_party',
                                    'licenses', 'tools', 'experiments', 'tests', 'reports')]
    documentation = sorted(path for path in ROOT.glob('*.md') if path.is_file() and not path.is_symlink())
    files = [ROOT / 'LICENSE.txt', ROOT / 'CMakeLists.txt', *documentation,
             *(path for root in roots for path in source_files(root))]
    write_zip(sources, [(f'kodi-scene-engine/{source.relative_to(ROOT).as_posix()}', source) for source in files])
    packages.append(sources)
    (args.output / 'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n'
                                                  for path in packages), encoding='ascii')
    for path in packages:
        print(path)


if __name__ == '__main__':
    main()
