# SPDX-License-Identifier: GPL-2.0-or-later
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import kodiscene


def open_fixture(profile):
    with patch.object(kodiscene, '_game_profile', return_value=profile):
        return kodiscene.Session(b'scene')


class SessionTest(unittest.TestCase):
    def test_exclusive_ownership_and_cleanup(self):
        with TemporaryDirectory() as profile:
            with open_fixture(profile) as first:
                directory = Path(first.launch_path).parent
                self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
                self.assertEqual(Path(first.launch_path).stat().st_mode & 0o777, 0o600)
                with self.assertRaisesRegex(kodiscene.SessionError, 'Another scene app'):
                    open_fixture(profile)
                self.assertTrue(directory.is_dir())
            self.assertFalse(directory.exists())
            with open_fixture(profile) as second:
                self.assertNotEqual(second.launch_path, first.launch_path)

    def test_commands_pending_and_selection(self):
        with TemporaryDirectory() as profile, open_fixture(profile) as session:
            folder = Path(session.launch_path).parent
            state = folder / 'state'

            def publish(data):
                stage = folder / 'state.tmp'
                stage.write_bytes(data)
                stage.chmod(0o600)
                os.replace(stage, state)

            publish(b'KSE1 0 ok ready\n')
            command = kodiscene.transform('beacon', 1, -2.5, 0, 0.25)
            self.assertEqual(session.submit(kodiscene.tag('beacon', 18), command), 1)
            expected = b'KSE1 1\ntag beacon 18\ntransform beacon 1 -2.5 0 0.25\n'
            self.assertEqual((folder / 'command').read_bytes(), expected)
            with self.assertRaisesRegex(kodiscene.SessionError, 'pending'):
                session.submit('ping')
            publish(b'KSE1 1 ok ready\n1 beacon 18\n')
            self.assertEqual(session.poll(), ('ready', (kodiscene.Event(1, 'beacon', 18),)))
            self.assertEqual(session.poll(), ('ready', ()))
            publish(b'KSE1 1 ok ready\n3 beacon 18\n')
            with self.assertRaisesRegex(kodiscene.SessionError, 'overflowed'):
                session.poll()

    def test_bounded_names_values_and_assets(self):
        for value in (float('inf'), float('nan'), 51, True, 10 ** 500):
            with self.assertRaises(ValueError):
                kodiscene.transform('tile', value, 0, 0)
        for name in ('', 'path/name', '../tile', 'tile next', 'Ω'):
            with self.assertRaises(ValueError):
                kodiscene.tag(name, 123)
        with TemporaryDirectory() as profile, open_fixture(profile) as session:
            self.assertEqual(session.load(b'other'), 'load 0')
            self.assertEqual(session.texture('tile', b'poster'), 'texture tile 0')
            with self.assertRaises(ValueError):
                session.texture('tile', b'x' * (kodiscene.MAX_IMAGE + 1))
            with self.assertRaises(ValueError):
                session.submit('ping\nquit')

    def test_private_state_and_bounded_frames(self):
        for bad in (b'KSE1 0 ok ready', b'KSE2 0 ok ready\n', b'KSE1 -1 ok ready\n',
                    b'KSE1 0 ok ready\n1 ../../secret 4\n', b'KSE1 0 ok ready\n' + b'x' * 4096):
            with self.assertRaises(kodiscene.SessionError):
                kodiscene._decode(bad)
        with TemporaryDirectory() as profile, open_fixture(profile) as session:
            directory = Path(session.launch_path).parent
            (directory / 'state').symlink_to('scene.kse')
            with self.assertRaises(OSError):
                session.result()

    def test_pose_is_current_owned_and_coalesced(self):
        with TemporaryDirectory() as profile, open_fixture(profile) as session:
            state = Path(session.launch_path).parent / 'state'
            state.touch(mode=0o600)
            state.write_bytes(b'KSE1 0 ok ready\npose 1 8 0 .12 6 0 0 -1 0 0\n')
            pose = session.latest_pose()
            self.assertEqual((pose.session, pose.generation, pose.frame), (session.identity, 1, 8))
            self.assertEqual(pose.forward, (0, 0, -1))
            session.poll()
            self.assertEqual(session.poll_pose(), pose)
            self.assertIsNone(session.poll_pose())
            state.write_bytes(b'KSE1 1 ok ready\npose 2 12 0 .12 6 0 0 -1 0 0\n')
            session.poll()
            self.assertEqual(session.poll_pose().generation, 2)
            state.write_bytes(b'KSE1 2 ok closed\n')
            session.poll()
            self.assertIsNone(session.latest_pose())
            self.assertIsNone(session.poll_pose())
        for pose in (b'pose 0 1 0 0 6 0 0 -1 0 0\n', b'pose 1 2 nan 0 6 0 0 -1 0 0\n',
                     b'pose 1 2 0 0 6 0 0 1 0 0\n', b'pose 1 2 0 0 6 0 0 -1 4 0\n'):
            with self.assertRaises(kodiscene.SessionError):
                kodiscene._decode(b'KSE1 0 ok ready\n' + pose)

    def test_open_replaced_snapshot_keeps_owned_contents(self):
        with TemporaryDirectory() as profile:
            path = Path(profile) / 'state'
            descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
            try:
                os.unlink(path)
                self.assertEqual(kodiscene._private(descriptor, replaced=True).st_nlink, 0)
                with self.assertRaises(kodiscene.SessionError):
                    kodiscene._private(descriptor)
            finally:
                os.close(descriptor)

    def test_recovers_known_stale_entries_and_refuses_unknown_entries(self):
        with TemporaryDirectory() as profile:
            root = Path(profile) / 'sessions'
            root.mkdir(mode=0o700)
            stale = root / ('a' * 32)
            stale.mkdir(mode=0o700)
            (stale / 'command.tmp').write_bytes(b'partial')
            with open_fixture(profile):
                self.assertFalse(stale.exists())
            stale.mkdir(mode=0o700)
            unexpected = stale / 'retained.txt'
            unexpected.write_text('retain', encoding='utf-8')
            with self.assertRaisesRegex(kodiscene.SessionError, 'unexpected'):
                open_fixture(profile)
            self.assertEqual(unexpected.read_text(encoding='utf-8'), 'retain')


if __name__ == '__main__':
    unittest.main()
