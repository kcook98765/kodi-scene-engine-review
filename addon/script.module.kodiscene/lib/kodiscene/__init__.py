# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure-Python API for the private Piers scene session."""
import fcntl
import math
import os
from dataclasses import dataclass
from pathlib import Path
import re
import secrets
import stat
import time

GAME = 'game.kodiscene'
MAX_SCENE = 4 * 1024 * 1024
MAX_IMAGE = 2 * 1024 * 1024
MAX_FRAME = 4096
MAX_SEQUENCE = (1 << 32) - 2
_NAME = re.compile(r'[A-Za-z0-9_-]{1,32}\Z')
_ID = re.compile(r'[0-9a-f]{32}\Z')
_MEMBERS = re.compile(r'(?:scene\.kse|scene-(?:[0-9]|1[0-5])\.asset|tex-(?:[0-9]|1[0-5])\.img|command(?:\.tmp)?|state(?:\.tmp)?|(?:engine|launcher)\.lock)\Z')
_NOFOLLOW = os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | _NOFOLLOW


class SessionError(RuntimeError):
    """Kodi declined the load or an owned scene session became unavailable."""


@dataclass(frozen=True)
class Event:
    sequence: int
    name: str
    tag: int


@dataclass(frozen=True)
class Pose:
    session: str | None
    generation: int
    frame: int
    position: tuple[float, float, float]
    forward: tuple[float, float, float]
    yaw: float
    pitch: float


@dataclass(frozen=True)
class Result:
    sequence: int
    status: str
    lifecycle: str
    events: tuple
    pose: Pose | None = None


def _private(fd, directory=False, replaced=False):
    mode = os.fstat(fd)
    links = (0, 1) if replaced else (1,)
    valid = stat.S_ISDIR(mode.st_mode) if directory else stat.S_ISREG(mode.st_mode) and mode.st_nlink in links
    if not valid or mode.st_uid != os.geteuid() or mode.st_mode & 0o077:
        raise SessionError('Session entry is not private and owned by Kodi')
    return mode


def _name(value):
    if not isinstance(value, str) or _NAME.fullmatch(value) is None:
        raise ValueError('Object names must contain 1–32 letters, digits, underscores or hyphens')
    return value


def _integer(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError('Integer outside the supported range')
    return value


def _number(value, bound):
    if type(value) not in (int, float) or abs(value) > bound or not math.isfinite(value):
        raise ValueError('Number outside the supported range')
    return format(value, '.9g')


def transform(name, x, y, z, yaw=0):
    """Translate a named object relative to its authored position and rotate it in radians."""
    offset = ' '.join(_number(value, 50) for value in (x, y, z))
    return f'transform {_name(name)} {offset} {_number(yaw, 7)}'


def tag(name, identifier):
    return f'tag {_name(name)} {_integer(identifier, (1 << 32) - 1)}'


def _decode(data, session=None):
    if not data.endswith(b'\n') or len(data) > MAX_FRAME:
        raise SessionError('Invalid session response framing')
    try:
        header, *lines = data.decode('ascii').splitlines()
        version, ack, status, lifecycle = header.split(' ')
        if (version != 'KSE1' or not ack.isdecimal() or len(ack) > 10 or
                status not in {'ok', 'rejected', 'invalid', 'sequence'} or
                lifecycle not in {'ready', 'closed', 'expired', 'load-failed'} or len(lines) > 17):
            raise ValueError('invalid response header')
        pose = None
        if lines and lines[0].startswith('pose '):
            _, generation, frame, x, y, z, fx, fy, fz, yaw, pitch = lines.pop(0).split(' ')
            if (lifecycle != 'ready' or not all(value.isdecimal() and len(value) <= 10
                                                for value in (generation, frame))):
                raise ValueError('invalid pose header')
            generation = _integer(int(generation) - 1, 16) + 1
            frame = _integer(int(frame) - 1, (1 << 32) - 2) + 1
            values = (x, y, z, fx, fy, fz, yaw, pitch)
            if any(not value or len(value) > 24 for value in values):
                raise ValueError('invalid pose number')
            x, y, z, fx, fy, fz, yaw, pitch = map(float, values)
            if (not all(math.isfinite(value) for value in (x, y, z, fx, fy, fz, yaw, pitch)) or
                    max(abs(x), abs(y), abs(z)) > 1000 or abs(yaw) > math.pi or pitch != 0 or fy != 0 or
                    not math.isclose(fx, -math.sin(yaw), abs_tol=1e-5) or
                    not math.isclose(fz, -math.cos(yaw), abs_tol=1e-5)):
                raise ValueError('invalid pose coordinates')
            length = math.hypot(fx, fz)
            pose = Pose(session, generation, frame, (x, y, z), (fx / length, 0, fz / length), yaw, pitch)
        if len(lines) > 16:
            raise ValueError('invalid selection history')
        events = []
        for line in lines:
            sequence, name, value = line.split(' ')
            if not all(field.isdecimal() and len(field) <= 10 for field in (sequence, value)):
                raise ValueError('invalid event number')
            events.append(Event(_integer(int(sequence), (1 << 32) - 1), _name(name),
                                _integer(int(value), (1 << 32) - 1)))
        return Result(_integer(int(ack), MAX_SEQUENCE), status, lifecycle, tuple(events), pose)
    except (UnicodeError, ValueError) as error:
        raise SessionError('Invalid session response') from error


def _write(directory, name, content):
    temporary = 'command.tmp' if name == 'command' else name
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(content)
        if temporary != name:
            os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
    except BaseException:
        os.unlink(temporary, dir_fd=directory)
        raise


def _remove_session(root, name):
    """Remove only known files from an inactive, generated private directory."""
    directory = os.open(name, _DIRECTORY, dir_fd=root)
    lease = None
    try:
        _private(directory, directory=True)
        members = os.listdir(directory)
        if any(_MEMBERS.fullmatch(member) is None for member in members):
            return False
        try:
            lease = os.open('engine.lock', os.O_RDONLY | _NOFOLLOW, dir_fd=directory)
        except FileNotFoundError:
            pass
        if lease is not None:
            _private(lease)
            try:
                fcntl.flock(lease, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
        for member in members:
            if not stat.S_ISREG(os.stat(member, dir_fd=directory, follow_symlinks=False).st_mode):
                return False
        for member in members:
            os.unlink(member, dir_fd=directory)
        os.rmdir(name, dir_fd=root)
        return True
    finally:
        if lease is not None:
            os.close(lease)
        os.close(directory)


def _game_profile():
    import xbmcaddon
    import xbmcvfs

    return xbmcvfs.translatePath(xbmcaddon.Addon(GAME).getAddonInfo('profile'))


class Session:
    """An exclusive Python session paired to one Kodi RetroPlayer game launch."""

    def __init__(self, scene):
        if not isinstance(scene, bytes) or not 0 < len(scene) <= MAX_SCENE:
            raise ValueError('Scene must be glTF or GLB bytes within the 4 MiB budget')
        self.path = Path(_game_profile())
        if not self.path.is_absolute():
            raise SessionError('Kodi did not resolve the game profile to a local path')
        self.root = self.owner = self.directory = self.launcher = None
        self.identity = None
        self.sequence = self.event = 0
        self.started = False
        self._last_send = 0.0
        self._scene_count = self._image_count = 0
        self._closed = False
        self._latest_pose = None
        self._pose_cursor = (0, 0)
        try:
            self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
            parent = os.open(self.path, _DIRECTORY)
            try:
                try:
                    os.mkdir('sessions', 0o700, dir_fd=parent)
                except FileExistsError:
                    pass
                self.root = os.open('sessions', _DIRECTORY, dir_fd=parent)
            finally:
                os.close(parent)
            _private(self.root, directory=True)
            self.owner = os.open('owner.lock', os.O_RDWR | os.O_CREAT | _NOFOLLOW, 0o600, dir_fd=self.root)
            _private(self.owner)
            try:
                fcntl.flock(self.owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise SessionError('Another scene app owns the Kodi player session') from error
            sessions = [name for name in os.listdir(self.root) if _ID.fullmatch(name)]
            if len(sessions) > 16:
                raise SessionError('Too many retained scene sessions')
            for name in sessions:
                try:
                    if not _remove_session(self.root, name):
                        raise SessionError('A previous scene is still closing or contains unexpected files')
                except OSError as error:
                    raise SessionError('Previous scene session cannot be recovered safely') from error
            identity = secrets.token_hex(16)
            os.mkdir(identity, 0o700, dir_fd=self.root)
            self.identity = identity
            self.directory = os.open(self.identity, _DIRECTORY, dir_fd=self.root)
            self.launcher = os.open('launcher.lock', os.O_RDWR | os.O_CREAT | os.O_EXCL | _NOFOLLOW,
                                    0o600, dir_fd=self.directory)
            _private(self.launcher)
            fcntl.flock(self.launcher, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.launch_path = str(self.path / 'sessions' / self.identity / 'scene.kse')
            _write(self.directory, 'scene.kse', scene)
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def launch(self, label):
        import xbmc
        import xbmcgui
        if self.started or self._closed:
            raise SessionError('Each scene session has one launch')
        player = xbmc.Player()
        if player.isPlaying():
            raise SessionError('Stop the current Kodi player before starting a scene')
        item = xbmcgui.ListItem(label=label, path=self.launch_path, offscreen=True)
        item.getGameInfoTag().setGameClient(GAME)
        self.started = True
        player.play(self.launch_path, item)

    def load(self, scene):
        if not isinstance(scene, bytes) or not 0 < len(scene) <= MAX_SCENE:
            raise ValueError('Scene must be glTF or GLB bytes within the 4 MiB budget')
        slot = _integer(self._scene_count, 15)
        _write(self.directory, f'scene-{slot}.asset', scene)
        self._scene_count += 1
        return f'load {slot}'

    def texture(self, name, data):
        _name(name)
        if not isinstance(data, bytes) or not 0 < len(data) <= MAX_IMAGE:
            raise ValueError('Artwork must be PNG or JPEG bytes within the 2 MiB budget')
        slot = _integer(self._image_count, 15)
        _write(self.directory, f'tex-{slot}.img', data)
        self._image_count += 1
        return f'texture {name} {slot}'

    def result(self):
        try:
            fd = os.open('state', os.O_RDONLY | _NOFOLLOW, dir_fd=self.directory)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, 'rb') as source:
            # A native atomic replacement can unlink this already-open immutable snapshot.
            _private(source.fileno(), replaced=True)
            return _decode(source.read(MAX_FRAME + 1), self.identity)

    def latest_pose(self):
        """Return the current read-only camera/player pose, or None before it is available."""
        if self._closed:
            return None
        result = self.result()
        return result.pose if result is not None else None

    def poll_pose(self):
        """Consume at most one changed snapshot from the most recent session poll."""
        pose = self._latest_pose if not self._closed else None
        if pose is None or pose.session != self.identity:
            return None
        generation, frame = self._pose_cursor
        if (pose.generation, pose.frame) == self._pose_cursor:
            return None
        if pose.generation < generation or pose.frame <= frame:
            raise SessionError('Pose snapshot moved backwards in the active session')
        self._pose_cursor = pose.generation, pose.frame
        return pose

    def wait_ready(self, monitor, timeout=10.0):
        until = time.monotonic() + timeout
        while time.monotonic() < until and not monitor.abortRequested():
            result = self.result()
            if result is not None:
                if result.lifecycle == 'ready':
                    return
                raise SessionError(f'Kodi scene ended during launch ({result.lifecycle})')
            monitor.waitForAbort(0.05)
        raise SessionError('Kodi did not start the scene')

    def submit(self, *commands):
        if not 1 <= len(commands) <= 32 or any(not isinstance(command, str) or
                not command or any(ord(ch) < 32 or ord(ch) > 126 for ch in command)
                for command in commands):
            raise ValueError('Invalid commands')
        response = self.result()
        if response is None or response.lifecycle != 'ready' or response.sequence != self.sequence:
            raise SessionError('A previous batch is pending or the session has ended')
        sequence = _integer(self.sequence + 1, MAX_SEQUENCE)
        content = ('\n'.join((f'KSE1 {sequence}', *commands)) + '\n').encode('ascii')
        if len(content) > MAX_FRAME:
            raise ValueError('Command batch exceeds byte budget')
        _write(self.directory, 'command', content)
        self.sequence = sequence
        self._last_send = time.monotonic()
        return sequence

    def wait_result(self, monitor, sequence, timeout=15.0):
        until = time.monotonic() + timeout
        while time.monotonic() < until and not monitor.abortRequested():
            result = self.result()
            if result is not None and result.sequence == sequence:
                if result.status != 'ok':
                    raise SessionError(f'Kodi scene rejected the batch ({result.status})')
                return result
            if result is not None and result.lifecycle != 'ready':
                raise SessionError(f'Kodi scene ended while applying changes ({result.lifecycle})')
            monitor.waitForAbort(0.05)
        raise SessionError('Kodi did not acknowledge scene changes')

    def poll(self):
        """Return lifecycle and newly observed events while renewing the owned session."""
        result = self.result()
        self._latest_pose = result.pose if result is not None else None
        if result is None:
            return None, ()
        if result.lifecycle == 'ready' and result.sequence == self.sequence and time.monotonic() - self._last_send >= 1:
            self.submit('ping')
        fresh = tuple(event for event in result.events if event.sequence > self.event)
        if any(event.sequence != self.event + index for index, event in enumerate(fresh, 1)):
            raise SessionError('Scene event history overflowed or is out of sequence')
        if fresh:
            self.event = fresh[-1].sequence
        return result.lifecycle, fresh

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            if self.directory is not None and self.started:
                deadline = time.monotonic() + 1.0
                sent = False
                while time.monotonic() < deadline:
                    result = self.result()
                    if result is None or result.lifecycle != 'ready':
                        break
                    if not sent and result.sequence == self.sequence:
                        self.submit('quit')
                        sent = True
                    time.sleep(0.05)
        except (OSError, SessionError):
            pass
        finally:
            if self.directory is not None:
                os.close(self.directory)
                self.directory = None
            if self.identity is not None:
                try:
                    for attempt in range(5):
                        if _remove_session(self.root, self.identity):
                            break
                        if attempt < 4:
                            time.sleep(0.05)
                except (OSError, SessionError):
                    pass
                self.identity = None
            if self.launcher is not None:
                os.close(self.launcher)
                self.launcher = None
            if self.owner is not None:
                os.close(self.owner)
                self.owner = None
            if self.root is not None:
                os.close(self.root)
                self.root = None
