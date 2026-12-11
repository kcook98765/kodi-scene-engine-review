# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare Kodi's install and ZIP cache to a scratch feed, including the manifest-selected ELF."""
import hashlib
from pathlib import Path
import sys
from xml.etree import ElementTree
from zipfile import ZipFile


feed, addons_path = map(Path, sys.argv[1:])
for archive in sorted(feed.glob('*/*.zip')):
    identity = archive.parent.name
    with ZipFile(archive) as package:
        metadata = package.read(f'{identity}/addon.xml')
        if (addons_path / identity / 'addon.xml').read_bytes() != metadata:
            raise ValueError(f'Installed manifest differs for {identity}')
        addon = ElementTree.fromstring(metadata)
        game = addon.find("extension[@point='kodi.gameclient']")
        if game is not None:
            binary = game.attrib['library_linux']
            if Path(binary).name != binary:
                raise ValueError('Expected a manifest-selected library filename')
            elf = package.read(f'{identity}/{binary}')
            if not elf.startswith(b'\x7fELF') or (addons_path / identity / binary).read_bytes() != elf:
                raise ValueError(f'Installed ELF differs for {identity}')
            print(f'Installed {binary} SHA-256 {hashlib.sha256(elf).hexdigest()}')
    payload = archive.read_bytes()
    if (addons_path / 'packages' / archive.name).read_bytes() != payload:
        raise ValueError(f"Kodi's cached ZIP differs for {identity}")
    print(f'Installed from {archive.name} SHA-256 {hashlib.sha256(payload).hexdigest()}')
