# SPDX-License-Identifier: GPL-2.0-or-later
"""Write compact, path-independent evidence from a successful virtual-seat run."""
import hashlib
import json
from pathlib import Path
import re
import sys


def match(pattern, text):
    result = re.search(pattern, text, re.MULTILINE)
    if result is None:
        raise ValueError(f'Missing receipt: {pattern}')
    return result


def native_install(run, log, hashes, launches):
    receipt = (run / 'installed.txt').read_text()
    cached = dict(re.findall(r'^Installed from (\S+) SHA-256 ([a-f0-9]{64})$', receipt, re.MULTILINE))
    if len(cached) != 4 or cached != {name: digest for name, digest in hashes.items() if name.endswith('.zip')}:
        raise ValueError('Cached ZIP hashes do not match the preflight inventory')
    binary, digest = match(r'^Installed (\S+) SHA-256 ([a-f0-9]{64})$', receipt).groups()
    if binary != 'game.kodiscene.so.0.2.0':
        raise ValueError('Unexpected installed library name')
    relative = f'profile/addons/game.kodiscene/{binary}'
    if hashlib.sha256((run / relative).read_bytes()).hexdigest() != digest:
        raise ValueError('Installed ELF changed during replay')
    match(r'KSE installer preflight: targets absent; fixture is the only added repository', log)
    match(r'KSE installer: all four packages available from offline repository', log)
    loads = log.count(f'SECTION:LoadDLL(/test/{relative})')
    unloads = log.count(f'SECTION:UnloadDll(/test/{relative})')
    if loads != launches or unloads != launches:
        raise ValueError('Kodi did not load and unload the installed ELF for each launch')
    return {
        'cached_zip_sha256': cached, 'selected_elf_sha256': digest, 'game_loads': loads, 'game_unloads': unloads,
        'scene_cache_sha256': dict(re.findall(r'^(\S+\.gltf) ([a-f0-9]{64})$', receipt, re.MULTILINE)),
    }


def summarize(run, renderer, suite, cycles, width, height):
    logs = ['packages.txt', 'namespaces.txt', 'input.txt', 'weston.log',
            'profile/temp/kodi.log', 'kodi-wayland.log']
    log = (run / 'profile/temp/kodi.log').read_text()
    wire = (run / 'kodi-wayland.log').read_text()
    weston = (run / 'weston.log').read_text()
    package_lines = (run / 'packages.txt').read_text().splitlines()
    artifact_hashes = dict(line.rsplit(' ', 1) for line in package_lines
                           if re.search(r' [a-f0-9]{64}$', line))
    match(rf'wl_output#\d+\.mode\(\d+, {width}, {height}, \d+\)', wire)
    match(r'wl_seat#\d+\.name\("test-seat"\)', wire)
    match(r'wl_keyboard#\d+\.enter\(', wire)
    match(r'Stopping the application', log)

    apps = ['Diagnostic']
    if suite in ('both', 'install-both'):
        apps += ['Playground', 'Gallery'] * cycles
    elif suite != 'diagnostic':
        apps += ['Gallery']
    contexts = log.split('KSE context reset | ')[1:]
    if len(contexts) != len(apps) or log.count('KSE game unloaded') != len(apps):
        raise ValueError('Unexpected count of Game context resets or unloads')

    # The original coordinator harness has no after-unload RSS receipt.
    rss_file = run / 'cleanup.tsv'
    rss_samples = rss_file.read_text().splitlines() if rss_file.exists() else []
    if rss_samples:
        logs.append(rss_file.name)
        if [line.split('\t')[0] for line in rss_samples] != apps:
            raise ValueError('Unexpected cleanup sample order')
    sessions = []
    for index, (app, context) in enumerate(zip(apps, contexts)):
        gpu, gl, mode = context.splitlines()[0].split(' | ')
        frames = int(match(r'KSE context destroyed after (\d+) submitted frames', context)[1])
        target, rate = match(r'(\d+x\d+) (\d+) fps request', mode).groups()
        result = {'app': app, 'renderer': gpu, 'gl': gl, 'game_framebuffer': target,
                  'requested_fps': int(rate), 'submitted_frames': frames}
        if rss_samples:
            result['kodi_rss_after_cleanup_kib'] = int(rss_samples[index].split('\t')[1])
        timing = re.search(
            r'KSE 240 game frames, ms p50/p95/p99 \| callback gap ([\d. ]+) \| CPU submit ([\d. ]+)',
            context)
        if timing:
            result['callback_gap_ms_p50_p95_p99'] = list(map(float, timing[1].split()))
            result['cpu_submit_ms_p50_p95_p99'] = list(map(float, timing[2].split()))
        if app == 'Playground':
            result['poses'] = re.findall(r'KSE POI active (.+)', context)
            result['poi_activated'] = match(r'KSE POI activate (\w+)', context)[1]
            result['native_selection'] = match(r'KSE confirmed (\w+) tag (\d+)', context).groups()
            result['python_selection'] = match(r'KSE Playground selection (\w+) (\d+)', context).groups()
        if app == 'Gallery':
            result['vfs_artwork'] = re.findall(r'KSE Gallery applied artwork to (\w+) through Kodi image VFS', context)
            result['movie_count'] = int(match(r'KSE Gallery interactive, (\d+) movie IDs', context)[1])
            result['native_selection'] = match(r'KSE confirmed (\w+) tag (\d+)', context).groups()
            result['python_selection'] = match(r'KSE Gallery selection (\w+) (\d+)', context).groups()
        sessions.append(result)

    key_states = re.findall(r'wl_keyboard#\d+\.key\(\d+, \d+, (\d+), ([01])\)', wire)
    staging = 'checksum-pinned ZIP regular members'
    if suite == 'install-both':
        staging = 'Kodi Add-on Manager from read-only offline repository'
        logs.extend(('before-install.txt', 'installed.txt'))
    result = {
        'schema': 1, 'run': run.name, 'status': 'pass', 'mode': renderer, 'suite': suite,
        'cycles': cycles, 'staging': staging,
        'weston_output': [width, height],
        'kodi_build': match(r'Starting Kodi \((.+)\)\. Platform:', log)[1],
        'kodi_renderer': match(r'GL_RENDERER = (.+)', log)[1],
        'weston_renderer': match(r'GL renderer: (.+)', weston)[1],
        'wayland_keyboard_states': [[int(code), int(state)] for code, state in key_states],
        'sessions': sessions, 'files_sha256': {
            name: hashlib.sha256((run / name).read_bytes()).hexdigest() for name in logs
        }, 'artifacts_sha256': artifact_hashes,
    }
    if suite == 'install-both':
        result['native_install'] = native_install(run, log, artifact_hashes, len(apps))
    return result


if __name__ == '__main__':
    directory, renderer, suite, cycles, width, height = sys.argv[1:]
    data = summarize(Path(directory), renderer, suite, int(cycles), int(width), int(height))
    print(json.dumps(data, indent=2, sort_keys=True))
