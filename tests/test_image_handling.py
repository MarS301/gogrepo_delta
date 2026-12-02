import os
import stat
import tempfile
import unittest
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as app
from gogrepo_delta import AttrDict


class FakeResponse:
    def __init__(self, content):
        self.content = content
        self.closed = False

    def close(self):
        self.closed = True


class ImageHandlingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name
        self.images = os.path.join(self.root, '!images')
        self.orphans = os.path.join(self.root, '!orphaned', '!images')
        os.makedirs(self.images)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, path, content):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as stream:
            stream.write(content)
        return path

    def read(self, path):
        with open(path, 'rb') as stream:
            return stream.read()

    def test_failed_replacement_keeps_existing_single_image(self):
        item = AttrDict(image_url='images.gog.com/new-cover')
        directory = os.path.join(self.images, 'image_url', 'images.gog.com')
        old = self.write(os.path.join(directory, 'old-cover.jpg'), b'old cover')
        with mock.patch.object(app, 'request', side_effect=OSError('network unavailable')):
            with self.assertRaises(OSError):
                app._download_image_from_item_key(None, item, 'image_url', self.images, self.orphans, False)
        self.assertEqual(self.read(old), b'old cover')

    def test_empty_response_keeps_existing_image_and_cleans_temp_file(self):
        item = AttrDict(image_url='images.gog.com/new-cover')
        old = self.write(os.path.join(self.images, 'image_url', 'images.gog.com', 'old.jpg'), b'old')
        response = FakeResponse(b'')
        with mock.patch.object(app, 'request', return_value=response):
            with self.assertRaises(IOError):
                app._download_image_from_item_key(None, item, 'image_url', self.images, self.orphans, False)
        self.assertEqual(self.read(old), b'old')
        self.assertTrue(response.closed)
        self.assertFalse(any(name.startswith('.gogrepo-image-') for _, _, files in os.walk(self.images) for name in files))

    def test_successful_replacement_is_atomic_and_old_image_is_cleaned_afterward(self):
        item = AttrDict(image_url='images.gog.com/new-cover')
        old = self.write(os.path.join(self.images, 'image_url', 'images.gog.com', 'old-cover.jpg'), b'old')
        response = FakeResponse(b'new image bytes')
        with mock.patch.object(app, 'request', return_value=response):
            app._download_image_from_item_key(None, item, 'image_url', self.images, self.orphans, False)
        new = os.path.join(self.images, 'image_url', 'images.gog.com', 'new-cover.jpg')
        self.assertEqual(self.read(new), b'new image bytes')
        self.assertFalse(os.path.exists(old))
        self.assertTrue(response.closed)

    def test_existing_current_image_still_allows_cleanup_of_obsolete_files(self):
        item = AttrDict(image_url='images.gog.com/current-cover')
        current = self.write(os.path.join(self.images, 'image_url', 'images.gog.com', 'current-cover.jpg'), b'current')
        old = self.write(os.path.join(self.images, 'image_url', 'images.gog.com', 'old-cover.jpg'), b'old')
        with mock.patch.object(app, 'request') as request_mock:
            app._download_image_from_item_key(None, item, 'image_url', self.images, self.orphans, False)
        request_mock.assert_not_called()
        self.assertEqual(self.read(current), b'current')
        self.assertFalse(os.path.exists(old))

    def test_clean_existing_moves_old_image_only_after_replacement_succeeds(self):
        item = AttrDict(image_url='images.gog.com/new-cover')
        old = self.write(os.path.join(self.images, 'image_url', 'images.gog.com', 'old-cover.jpg'), b'old')
        response = FakeResponse(b'new image')
        with mock.patch.object(app, 'request', return_value=response):
            app._download_image_from_item_key(None, item, 'image_url', self.images, self.orphans, True)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(any(os.path.isfile(os.path.join(root, name)) for root, _, files in os.walk(self.orphans) for name in files))

    def test_incomplete_background_metadata_does_not_prune_old_keys_or_old_files(self):
        item = AttrDict(bg_urls=AttrDict(Game='images.gog.com/new-bg'), bg_urls_complete=False)
        key_dir = os.path.join(self.images, 'bg_urls', app.slugify('Game', True))
        old = self.write(os.path.join(key_dir, 'images.gog.com', 'old-bg.jpg'), b'old background')
        with mock.patch.object(app, 'request', return_value=FakeResponse(b'new background')):
            app._download_image_from_item_keys(None, item, 'bg_urls', self.images, self.orphans, False,
                                               metadata_complete=False)
        self.assertEqual(self.read(old), b'old background')
        self.assertTrue(os.path.isfile(os.path.join(key_dir, 'images.gog.com', 'new-bg.jpg')))

    def test_complete_background_metadata_prunes_stale_keys_after_success(self):
        item = AttrDict(bg_urls=AttrDict(Current='images.gog.com/current-bg'), bg_urls_complete=True)
        old_dir = os.path.join(self.images, 'bg_urls', 'removed-key')
        old = self.write(os.path.join(old_dir, 'images.gog.com', 'removed.jpg'), b'old background')
        with mock.patch.object(app, 'request', return_value=FakeResponse(b'current background')):
            app._download_image_from_item_keys(None, item, 'bg_urls', self.images, self.orphans, False,
                                               metadata_complete=True)
        self.assertFalse(os.path.exists(old_dir))
        self.assertTrue(os.path.isfile(os.path.join(self.images, 'bg_urls', 'current', 'images.gog.com', 'current-bg.jpg')))

    def test_later_background_failure_prevents_earlier_key_cleanup(self):
        item = AttrDict(bg_urls=AttrDict(First='images.gog.com/new-first',
                                         Second='images.gog.com/new-second'), bg_urls_complete=True)
        first_dir = os.path.join(self.images, 'bg_urls', 'first', 'images.gog.com')
        old_first = self.write(os.path.join(first_dir, 'old-first.jpg'), b'old first')
        responses = [FakeResponse(b'new first'), OSError('second image failed')]
        with mock.patch.object(app, 'request', side_effect=responses):
            with self.assertRaises(OSError):
                app._download_image_from_item_keys(None, item, 'bg_urls', self.images, self.orphans, False,
                                                   metadata_complete=True)
        self.assertEqual(self.read(old_first), b'old first')

    def test_complete_empty_background_list_cleans_old_keys(self):
        item = AttrDict(bg_urls=AttrDict(), bg_urls_complete=True)
        old_dir = os.path.join(self.images, 'bg_urls', 'removed-key')
        old = self.write(os.path.join(old_dir, 'images.gog.com', 'removed.jpg'), b'old background')
        self.assertTrue(app._download_image_from_item_keys(None, item, 'bg_urls', self.images, self.orphans, False,
                                                            metadata_complete=True))
        self.assertFalse(os.path.exists(old_dir))
        self.assertFalse(os.path.exists(old))

    def test_failed_current_background_prevents_stale_key_cleanup(self):
        item = AttrDict(bg_urls=AttrDict(Current='images.gog.com/current-bg'), bg_urls_complete=True)
        old_dir = os.path.join(self.images, 'bg_urls', 'removed-key')
        old = self.write(os.path.join(old_dir, 'images.gog.com', 'removed.jpg'), b'old background')
        with mock.patch.object(app, 'request', side_effect=OSError('network failure')):
            with self.assertRaises(OSError):
                app._download_image_from_item_keys(None, item, 'bg_urls', self.images, self.orphans, False,
                                                   metadata_complete=True)
        self.assertEqual(self.read(old), b'old background')

    def test_image_path_traversal_is_rejected(self):
        item = AttrDict(image_url='../outside')
        with self.assertRaises(ValueError):
            app._download_image_from_item_key(None, item, 'image_url', self.images, self.orphans, False)
        self.assertFalse(os.path.exists(os.path.join(self.root, 'outside.jpg')))


class ImageInstallTests(unittest.TestCase):
    """Entry 0.5.99: an image is installed with _replace_file (the retry for a briefly locked file), gets the permissions of a normal file
    (or of the image it replaces), and a failed image says why."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name
        self.destination = os.path.join(self.root, '!images', 'image_url', 'images.gog.com', 'cover.jpg')

    def tearDown(self):
        self.temp.cleanup()

    def put_old_image(self, content=b'old cover'):
        os.makedirs(os.path.dirname(self.destination), exist_ok=True)
        with open(self.destination, 'wb') as stream:
            stream.write(content)

    def read(self):
        with open(self.destination, 'rb') as stream:
            return stream.read()

    def leftovers(self):
        return [n for _, _, files in os.walk(self.root) for n in files if n.endswith('.tmp')]

    def install(self, content=b'new cover'):
        with mock.patch.object(app, 'request', return_value=FakeResponse(content)):
            return app._download_image_atomically(None, 'https://images.gog.com/cover.jpg', self.destination)

    def test_a_briefly_locked_image_is_retried_and_then_installed(self):
        self.put_old_image()
        real_replace, calls = os.replace, []

        def locked_twice(src, dst):
            calls.append((src, dst))
            if len(calls) <= 2:
                raise PermissionError('locked by the virus scanner')
            return real_replace(src, dst)
        with mock.patch.object(app.os, 'replace', locked_twice), mock.patch.object(app.time, 'sleep') as slept:
            self.assertTrue(self.install())
        self.assertEqual(self.read(), b'new cover')
        self.assertEqual(len(calls), 3)
        self.assertEqual({os.path.dirname(src) for src, _ in calls}, {os.path.dirname(self.destination)})     # the temporary file is next to the image
        self.assertEqual({dst for _, dst in calls}, {self.destination})
        self.assertEqual(slept.call_count, 2)
        self.assertEqual(self.leftovers(), [])

    def test_an_image_that_stays_locked_keeps_the_old_image_and_leaves_no_temporary_file(self):
        self.put_old_image()
        with mock.patch.object(app.os, 'replace', side_effect=PermissionError('locked')), mock.patch.object(app.time, 'sleep'):
            with self.assertRaises(PermissionError):
                self.install()
        self.assertEqual(self.read(), b'old cover')
        self.assertEqual(self.leftovers(), [])

    def test_the_temporary_file_never_takes_the_name_of_an_existing_file(self):
        os.makedirs(os.path.dirname(self.destination))
        taken = os.path.join(os.path.dirname(self.destination), '.gogrepo-image-%s.tmp' % ('11' * 8))
        with open(taken, 'wb') as stream:
            stream.write(b'someone else')
        names = iter([bytes.fromhex('11' * 8), bytes.fromhex('11' * 8), bytes.fromhex('22' * 8)])
        with mock.patch.object(app.os, 'urandom', lambda n: next(names)):
            fd, path = app._create_image_temp_file(os.path.dirname(self.destination))
        os.close(fd)
        self.assertEqual(os.path.dirname(path), os.path.dirname(self.destination))
        self.assertEqual(os.path.basename(path), '.gogrepo-image-%s.tmp' % ('22' * 8))
        with open(taken, 'rb') as stream:
            self.assertEqual(stream.read(), b'someone else')

    def mode_of(self, path):
        return stat.S_IMODE(os.stat(path).st_mode)

    def with_umask(self, mask):
        previous = os.umask(mask)
        self.addCleanup(os.umask, previous)

    @unittest.skipIf(os.name == 'nt', 'POSIX permissions')
    def test_a_new_image_gets_the_default_permissions_of_the_users_umask(self):
        for mask, expected in ((0o022, 0o644), (0o077, 0o600), (0o002, 0o664)):
            with self.subTest(umask=oct(mask)):
                self.with_umask(mask)
                if os.path.exists(self.destination):
                    os.remove(self.destination)
                self.install()
                self.assertEqual(self.mode_of(self.destination), expected)

    @unittest.skipIf(os.name == 'nt', 'POSIX permissions')
    def test_a_replaced_image_keeps_the_permissions_of_the_old_one(self):
        self.with_umask(0o022)
        for old_mode in (0o664, 0o600, 0o640):
            with self.subTest(old_mode=oct(old_mode)):
                self.put_old_image()
                os.chmod(self.destination, old_mode)
                self.install()
                self.assertEqual(self.read(), b'new cover')
                self.assertEqual(self.mode_of(self.destination), old_mode)

    def test_a_failed_cover_says_why(self):
        item = AttrDict(image_url='images.gog.com/new-cover')
        with mock.patch.object(app, 'request', side_effect=OSError('network unavailable')), self.assertLogs('gogrepoc', level='WARNING') as logs:
            app._download_item_images(None, item, self.root, os.path.join(self.root, '!orphaned'), False, True, False)
        self.assertIn('Could not download cover image (OSError: network unavailable)', logs.output[0])

    def test_a_failed_background_says_why(self):
        item = AttrDict(bg_url='images.gog.com/new-background')
        with mock.patch.object(app, 'request', side_effect=OSError('network unavailable')), self.assertLogs('gogrepoc', level='WARNING') as logs:
            app._download_item_images(None, item, self.root, os.path.join(self.root, '!orphaned'), True, False, False)
        self.assertIn('Could not download background image (OSError: network unavailable)', logs.output[0])

    def test_a_locked_cover_is_reported_as_locked_not_as_a_network_problem(self):
        item = AttrDict(image_url='images.gog.com/new-cover')
        with mock.patch.object(app, 'request', return_value=FakeResponse(b'new cover')), \
                mock.patch.object(app.os, 'replace', side_effect=PermissionError('locked by the virus scanner')), \
                mock.patch.object(app.time, 'sleep'), self.assertLogs('gogrepoc', level='WARNING') as logs:
            app._download_item_images(None, item, self.root, os.path.join(self.root, '!orphaned'), False, True, False)
        self.assertIn('Could not download cover image (PermissionError: locked by the virus scanner)', logs.output[0])

    def test_an_error_without_a_message_is_described_by_its_name(self):
        self.assertEqual('OSError', app._error_text(OSError()))
        self.assertEqual('ValueError: bad value', app._error_text(ValueError('bad value')))


if __name__ == '__main__':
    unittest.main()
