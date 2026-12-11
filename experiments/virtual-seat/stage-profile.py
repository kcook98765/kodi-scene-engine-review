# SPDX-License-Identifier: GPL-2.0-or-later
"""Seed a new disposable profile with the already qualified package bytes."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
from zipfile import ZipFile

PACKAGES = {
    'game.kodiscene-0.2.0.zip': '9dccf54bcc606d3f22d6735bea963b4dbb35311edc4bfe7152ee15ece73732e8',
    'script.module.kodiscene-0.2.0.zip': '1f2a80445362d793c549eb583c0ee10e107ba003fe0e017981d95e3aff31379f',
    'script.kodiscene.playground-0.2.1.zip': '2c28a2388d1e472f2b7126a70832e6c78e1e5a3566c91c46385e3aa5a973ae5a',
    'script.kodiscene.gallery-0.2.1.zip': 'd3aa3e70d9d194d4dbe8ac0a10e5fcb6b140601a75b135cbf618c38cf4d02a7c',
}
ELF = 'fce55863675d6ef31daaa97d9107f49feacda95f0ba9fcd4e8fcd70a4e9bcb9a'
KODI = 'b0c0287f2dc9bc483c2029f6c5676d251f7958d15b4157ffd347ada2aea45f7a'
REPOSITORY = 'repository.kodiscene.fixture'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verified_archive(path):
    if digest(path.read_bytes()) != PACKAGES[path.name]:
        raise ValueError(f'Unexpected bytes for {path.name}')


def assert_empty(profile):
    addons = profile / 'addons'
    local = {entry.name for entry in addons.iterdir()}
    if REPOSITORY not in local or local - {REPOSITORY, 'packages', 'temp'}:
        raise ValueError('Fresh install requires only the fixture repository in profile/addons')
    for name in ('temp', 'packages'):
        directory = addons / name
        if directory.exists() and (directory.is_symlink() or any(directory.iterdir())):
            raise ValueError(f'Fresh install requires an empty add-on {name} directory')
    print('Fresh add-on directories and package cache verified')


def seed_scenes(profile, assets):
    # Seed only the original authored assets after checking the exact manifests.
    for scene in ('playground', 'gallery'):
        identity = f'script.kodiscene.{scene}'
        manifest = json.loads((profile / 'addons' / identity / 'resources/scene-source.json').read_text())
        data = (assets / f'{scene}.gltf').read_bytes()
        if len(data) != manifest['size'] or digest(data) != manifest['sha256'] or manifest['url'] is not None:
            raise ValueError(f'Unexpected offline cache content for {identity}')
        cache = profile / 'userdata/addon_data' / identity / 'scene-cache'
        cache.mkdir(mode=0o700, parents=True)
        with (cache / 'scene.gltf').open('xb') as output:
            output.write(data)
        print(f'{scene}.gltf', manifest['sha256'])


def verify_install(profile, assets):
    feed = profile.parent / 'offline-feed'
    archives = sorted(feed.glob('*/*.zip'))
    expected = {(name.rsplit('-', 1)[0], name) for name in PACKAGES}
    if {(archive.parent.name, archive.name) for archive in archives} != expected:
        raise ValueError('Missing or unexpected archive in read-only offline feed')
    for archive in archives:
        verified_archive(archive)
    subprocess.run([sys.executable, '/experiments/verify-installed.py', str(feed),
                    str(profile / 'addons')], check=True)
    elf = profile / 'addons/game.kodiscene/game.kodiscene.so.0.2.0'
    if digest(elf.read_bytes()) != ELF:
        raise ValueError('Unexpected installed versioned ELF')
    seed_scenes(profile, assets)


def stage(profile, suite, app, feed, assets):
    kodi = app / 'lib/kodi/kodi.bin'
    if digest(kodi.read_bytes()) != KODI:
        raise ValueError('Pinned Kodi executable changed')
    print('Kodi 22.0-RC2 ELF', KODI, flush=True)
    if suite == 'install-both':
        for name in PACKAGES:
            verified_archive(feed / name)
        addons = profile / 'addons'
        addons.mkdir()
        helper = Path(__file__).resolve().parents[1] / 'stage-packages.py'
        subprocess.run([sys.executable, str(helper), str(feed), str(addons), 'install-populated'], check=True)
        assert_empty(profile)
        return
    for filename, checksum in PACKAGES.items():
        identity = filename.rsplit('-', 1)[0]
        if suite == 'diagnostic' and identity != 'game.kodiscene':
            continue
        origin = feed / filename
        verified_archive(origin)
        print(filename, checksum)
        with ZipFile(origin) as package:
            for entry in package.infolist():
                name = entry.filename.rstrip('/')
                path = PurePosixPath(name)
                if (not path.parts or path.as_posix() != name or path.parts[0] != identity
                        or '..' in path.parts or '\\' in name):
                    raise ValueError('Unexpected package member')
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if entry.is_dir():
                    continue
                if mode == stat.S_IFLNK:
                    expected = {'game.kodiscene.so': b'game.kodiscene.so.22.0',
                                'game.kodiscene.so.22.0': b'game.kodiscene.so.0.2.0'}
                    if (identity != 'game.kodiscene' or len(path.parts) != 2 or
                            entry.file_size > 24 or package.read(entry) != expected.get(path.name)):
                        raise ValueError('Unexpected package alias')
                    print('Omitted CPack alias', name)
                    continue
                if len(path.parts) < 2 or mode not in (0, stat.S_IFREG):
                    raise ValueError('Unexpected package entry type')
                target = profile.joinpath('addons', *path.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as output:
                    output.write(package.read(entry))
    elf = profile / 'addons/game.kodiscene/game.kodiscene.so.0.2.0'
    if digest(elf.read_bytes()) != ELF:
        raise ValueError('Unexpected staged versioned ELF')
    print('Versioned KSE ELF', ELF)

    if suite != 'diagnostic':
        seed_scenes(profile, assets)


if __name__ == '__main__':
    if sys.argv[1] == 'assert-empty':
        assert_empty(Path(sys.argv[2]))
    elif sys.argv[1] == 'verify-install':
        verify_install(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        stage(Path(sys.argv[1]), sys.argv[2], *map(Path, sys.argv[3:]))
