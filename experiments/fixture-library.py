# SPDX-License-Identifier: GPL-2.0-or-later
"""Prepare an original, tiny disposable Kodi library export and its local media."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def add(element, name, value):
    ET.SubElement(element, name).text = str(value)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('target', type=Path)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    args = parser.parse_args()
    target = args.target
    if target.exists():
        raise FileExistsError(target)
    movies = target / 'movies'
    movies.mkdir(parents=True)
    subprocess.run([sys.executable, str(ROOT / 'tools/assets.py'), '--fixture', str(target / 'artwork')],
                   check=True)
    library = ET.Element('videodb')
    add(library, 'version', 1)
    ET.SubElement(library, 'paths')
    # Reverse the fallback texture ordering and use distinct colours so transfer is visible.
    for index, (title, color) in enumerate((('Fixture Aurora', '0x49406a'),
                                            ('Fixture Current', '0x126674'),
                                            ('Fixture Ember', '0x8a4935'))):
        film = movies / f'{title}.mp4'
        subprocess.run([args.ffmpeg, '-hide_banner', '-loglevel', 'error', '-threads', '1',
                        '-f', 'lavfi', '-i', f'color=c={color}:s=64x64:r=2:d=1',
                        '-threads', '1', '-an', '-c:v', 'mpeg4', str(film)], check=True)
        fixture_art = movies / f'{title}_2024-poster.png'
        shutil.copyfile(target / 'artwork' / f'poster-{2 - index}.png', fixture_art)
        item = ET.SubElement(library, 'movie')
        add(item, 'title', title)
        add(item, 'premiered', '2024-01-01')
        add(item, 'filenameandpath', f'/test/home/fixture/movies/{film.name}')
        add(item, 'path', '/test/home/fixture/movies/')
        ET.SubElement(item, 'thumb', {'aspect': 'poster'}).text = f'/test/home/fixture/movies/{fixture_art.name}'
    ET.ElementTree(library).write(target / 'videodb.xml', encoding='UTF-8', xml_declaration=True)


if __name__ == '__main__':
    main()
