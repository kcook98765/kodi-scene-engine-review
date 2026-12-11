# SPDX-License-Identifier: GPL-2.0-or-later
"""Stage only the manifest-verified KSE test packages into a new scratch profile."""
import hashlib
from pathlib import Path, PurePosixPath
import re
import stat
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

source, destination = map(Path, sys.argv[1:3])
scenario = sys.argv[3]
ids = ('game.kodiscene', 'script.module.kodiscene', 'script.kodiscene.playground', 'script.kodiscene.gallery')
selected = ids[:1] if scenario in {'diagnostic', 'diagnostic-menu', 'removal-probe', 'remove'} else ids
repository = scenario in {'install', 'install-populated'}
repo_id = 'repository.kodiscene.fixture'
feed = destination.parents[1] / 'offline-feed'
index = ElementTree.Element('addons')
manifest = {}
for line in (source / 'SHA256SUMS').read_text(encoding='ascii').splitlines():
    digest, name = line.split('  ', 1)
    if PurePosixPath(name).name != name:
        raise ValueError('Invalid artifact inventory')
    manifest[name] = digest
for addon in selected:
    matches = [name for name in manifest if name.startswith(addon + '-') and name.endswith('.zip')]
    if len(matches) != 1:
        raise ValueError(f'Missing unique package for {addon}')
    archive = source / matches[0]
    content = archive.read_bytes()
    if hashlib.sha256(content).hexdigest() != manifest[archive.name]:
        raise ValueError(f'Digest mismatch for {addon}')
    with ZipFile(archive) as package:
        metadata = ElementTree.fromstring(package.read(f'{addon}/addon.xml'))
        version = metadata.attrib['version']
        if (metadata.get('id') != addon or not re.fullmatch(r'\d+\.\d+\.\d+', version) or
                archive.name not in {f'{addon}-{version}.zip', f'{addon}-{version}-linux-x86_64.zip'}):
            raise ValueError(f'Unexpected test package metadata for {addon}')
        cpack = repository and addon == ids[0] and archive.name == f'{addon}-{version}.zip'
        elf = f'{addon}.so.{version}'
        aliases = {f'{addon}/{addon}.so': f'{addon}.so.22.0', f'{addon}/{addon}.so.22.0': elf}
        if cpack:
            extension = metadata.find("extension[@point='kodi.gameclient']")
            if extension is None or extension.get('library_linux') != elf:
                raise ValueError('Unexpected Piers CPack library filename')
        seen = set()
        for entry in package.infolist():
            name = entry.filename.rstrip('/')
            path = PurePosixPath(name)
            parts = path.parts
            if (not parts or parts[0] != addon or '..' in parts or '\\' in name or
                    path.as_posix() != name or name in seen):
                raise ValueError(f'Unexpected content for {addon}')
            seen.add(name)
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if entry.is_dir() and cpack and mode == stat.S_IFDIR and entry.file_size == 0:
                continue
            if mode == stat.S_IFLNK and cpack and name in aliases:
                expected = aliases[name].encode('ascii')
                if entry.file_size == len(expected) and package.read(entry) == expected:
                    continue
            if entry.is_dir() or len(parts) < 2 or mode not in (0, stat.S_IFREG):
                raise ValueError(f'Unexpected entry type for {addon}')
            if not repository:
                target = destination.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as out:
                    out.write(package.read(entry))
        if repository:
            if cpack and f'{addon}/{elf}' not in seen:
                raise ValueError('Missing versioned Piers ELF')
            index.append(metadata)
            target = feed / addon / f'{addon}-{version}.zip'
            target.parent.mkdir(parents=True)
            with target.open('xb') as out:
                out.write(content)
    print(archive.name, manifest[archive.name])

if repository:
    data = ElementTree.tostring(index, encoding='utf-8', xml_declaration=True)
    (feed / 'addons.xml').write_bytes(data)
    (feed / 'addons.xml.sha256').write_text(hashlib.sha256(data).hexdigest() + '\n', encoding='ascii')
    fixture = destination / repo_id
    fixture.mkdir()
    (fixture / 'addon.xml').write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<addon id="{repo_id}" name="KSE offline test fixture" version="1.0.0" provider-name="KSE">
  <extension point="xbmc.addon.repository">
    <dir>
      <info>file:///test/offline-feed/addons.xml</info>
      <checksum verify="sha256">/test/offline-feed/addons.xml.sha256</checksum>
      <datadir>/test/offline-feed</datadir>
    </dir>
  </extension>
  <extension point="xbmc.addon.metadata"><platform>linux</platform></extension>
</addon>
''', encoding='utf-8')
