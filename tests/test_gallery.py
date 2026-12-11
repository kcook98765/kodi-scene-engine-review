# SPDX-License-Identifier: GPL-2.0-or-later
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import quote


class GalleryArtworkTest(unittest.TestCase):
    def setUp(self):
        addon = Path(__file__).resolve().parents[1] / 'addon/script.kodiscene.gallery/resources/lib/gallery.py'
        spec = spec_from_file_location('gallery_fixture', addon)
        self.gallery = module_from_spec(spec)
        self.vfs = SimpleNamespace(File=Mock(), translatePath=Mock(return_value='/test/cover.png'))
        modules = {'xbmc': SimpleNamespace(), 'xbmcgui': SimpleNamespace(),
                   'xbmcaddon': SimpleNamespace(Addon=Mock()), 'xbmcvfs': self.vfs}
        with patch.dict('sys.modules', modules):
            spec.loader.exec_module(self.gallery)

    def test_rejects_unavailable_remote_or_nonimage_references(self):
        for value in (None, '', {}, 'https://example.invalid/poster.jpg', '//example.invalid/poster.jpg',
                      'image://' + quote('smb://example.invalid/poster.jpg', safe='') + '/',
                      '/test/filename.txt', '/test/zero\0.jpg', '/test/' + 'a' * 2048 + '.png'):
            self.assertIsNone(self.gallery.poster(value))
        self.vfs.translatePath.return_value = 'smb://example.invalid/cover.png'
        self.assertIsNone(self.gallery.poster('special://profile/cover.png'))
        self.vfs.File.assert_not_called()

    def test_uses_kodi_image_vfs_with_a_bounded_read(self):
        context = self.vfs.File.return_value
        context.__enter__ = Mock(return_value=SimpleNamespace(readBytes=Mock(return_value=b'poster')))
        context.__exit__ = Mock(return_value=False)
        local = '/test/fixture/cover.png'
        self.assertEqual(self.gallery.poster(local), b'poster')
        self.vfs.File.assert_called_once_with('image://' + quote(local, safe='') + '/')
        context.__enter__.return_value.readBytes.assert_called_once_with(self.gallery.MAX_IMAGE + 1)
        context.__enter__.return_value.readBytes.return_value = b'x' * (self.gallery.MAX_IMAGE + 1)
        self.assertIsNone(self.gallery.poster(local))
        context.__enter__.return_value.readBytes.return_value = b''
        self.assertIsNone(self.gallery.poster(local))
