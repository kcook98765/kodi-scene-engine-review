# SPDX-License-Identifier: GPL-2.0-or-later
"""Extract Ubuntu diagnostic tools into the workspace using local APT metadata."""
import hashlib
from pathlib import Path
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parents[1] / '.work/standalone'
PACKAGES = ('ostree', 'xvfb', 'xdotool', 'weston')


def installed(package):
    result = subprocess.run(['dpkg-query', '-W', '-f=${db:Status-Status}', package],
                            capture_output=True, text=True)
    return result.stdout == 'installed'


def main():
    queued, visited = list(PACKAGES), set()
    downloads = ROOT / 'debs'
    downloads.mkdir(parents=True, exist_ok=True)
    tools = ROOT / 'tools'
    tools.mkdir(exist_ok=True)
    while queued:
        package = queued.pop(0)
        if package in visited or installed(package) and package not in PACKAGES:
            continue
        visited.add(package)
        rows = subprocess.check_output(['apt-cache', 'policy', package], text=True).splitlines()
        candidate = next(row.split(':', 1)[1].strip() for row in rows if 'Candidate:' in row)
        fields = dict(row.split(': ', 1) for row in
                      subprocess.check_output(['apt-cache', 'show', f'{package}={candidate}'],
                                              text=True).splitlines() if ': ' in row)
        archive = downloads / Path(fields['Filename']).name
        if not archive.exists():
            url = 'https://us.archive.ubuntu.com/ubuntu/' + fields['Filename']
            with urllib.request.urlopen(url, timeout=30) as response:
                data = response.read(128 * 1024 * 1024 + 1)
            if len(data) != int(fields['Size']) or hashlib.sha256(data).hexdigest() != fields['SHA256']:
                raise ValueError(f'archive integrity mismatch for {package}')
            archive.write_bytes(data)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != fields['SHA256']:
            raise ValueError(f'cached archive integrity mismatch for {package}')
        subprocess.run(['dpkg-deb', '-x', archive, tools], check=True)
        print(package, candidate, fields['SHA256'], flush=True)
        for field in ('Depends', 'Pre-Depends'):
            queued.extend(dep.split()[0] for dep in fields.get(field, '').split(',') if dep.strip())
        if sum(archive.stat().st_size for archive in downloads.glob('*.deb')) > 1024 ** 3:
            raise ValueError('diagnostic tool download budget exceeded')


if __name__ == '__main__':
    main()
