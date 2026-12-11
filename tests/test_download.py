# SPDX-License-Identifier: GPL-2.0-or-later
import hashlib
from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from kodiscene import SessionError
from kodiscene.download import NoRedirect, cached, fetch, store, verify


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.scene = (Path(__file__).resolve().parents[1] / 'assets/playground.gltf').read_bytes()
        self.manifest = {'size': len(self.scene), 'sha256': hashlib.sha256(self.scene).hexdigest(),
                         'url': 'https://example.invalid/playground.gltf'}

    def test_cancel_avoids_request_and_leaves_owned_cache(self):
        with TemporaryDirectory() as temp, patch('kodiscene.download.build_opener') as opener:
            directory = os.open(temp, os.O_RDONLY | os.O_DIRECTORY)
            try:
                store(directory, self.scene)
                self.assertIsNone(fetch(self.manifest, lambda: True, Mock()))
                opener.assert_not_called()
                self.assertEqual(cached(directory, self.manifest), self.scene)
            finally:
                os.close(directory)

    def test_interrupted_transfer_and_digest_validation(self):
        with patch('kodiscene.download.build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.geturl.return_value = self.manifest['url']
            response.headers.get_all.return_value = [str(len(self.scene))]
            response.headers.get.return_value = 'identity'
            response.read1.return_value = self.scene[:64]
            self.assertIsNone(fetch(self.manifest, Mock(side_effect=[False, False, True, True]), Mock()))
            self.assertEqual(response.read1.call_count, 1)
        with self.assertRaisesRegex(SessionError, 'SHA-256'):
            verify(b'x' + self.scene[1:], self.manifest)
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, '', None, 'https://another.invalid/'))
