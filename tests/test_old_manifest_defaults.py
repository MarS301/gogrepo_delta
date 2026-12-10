"""Guard for D1 (the attributes that an item from the manifest of an older version may lack): what an item gets when it lacks one, at every
place of the program that gives a default. 29 places do this with `try: x.attr / except AttributeError: x.attr = default`. The tests of the
suite looked at the result in 15 of them. In the other 14 the default was run by no test (7 places) or by tests that did not look at the
result (7 places); this was found by changing each default to a wrong value and running the tests that reach it, and this file closes them:
`folder_name` of the new item, the copies of `prev_verified`, `unreleased` of an old download or extra, `updated` and `old_updated` of the
download queue, the four defaults of a finished download, `folder_name` in two more places, and `unreleased` of verify."""
import os
import shutil
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g
import test_old_entries_and_unnamed_files as old_entries
import test_run_summary as trs
from test_manifest_logic import dl, extra_file, game, T1, T2


def without(entry, *names):
    for name in names:
        del entry[name]
    return entry


class UpdateDefaultsTests(unittest.TestCase):
    """handle_game_updates: an old download or extra that lacks unreleased and prev_verified."""
    def update(self, old, new, **flags):
        with mock.patch.object(g, 'info') as info:
            g.handle_game_updates(old, new, flags.get('strict', False), flags.get('downloads_strict', False), flags.get('extras_strict', False))
        return ' '.join(call.args[0] for call in info.call_args_list if call.args)

    def test_a_new_item_without_a_folder_name_gets_its_title(self):
        new = game()
        self.assertNotIn('folder_name', new)
        self.update(game(folder_name='Game'), new)
        self.assertEqual(new.folder_name, 'Game')

    def test_an_old_download_without_unreleased_is_not_unreleased(self):
        old = game(downloads=[without(dl(), 'unreleased')])
        self.update(old, game(downloads=[dl()]))
        self.assertIs(old.downloads[0].unreleased, False)

    def test_an_old_extra_without_unreleased_is_not_unreleased(self):
        old = game(extras=[without(extra_file(), 'unreleased')])
        self.update(old, game(extras=[extra_file()]))
        self.assertIs(old.extras[0].unreleased, False)

    def test_an_old_download_without_unreleased_does_not_hide_a_newer_update_of_an_unreleased_one(self):
        # no md5 on the old side, so only `unreleased` of both could say that the update does not matter
        old = game(downloads=[without(dl(md5=None, updated=T1, old_updated=T1), 'unreleased')])
        new = game(downloads=[dl(md5=None, updated=T2, unreleased=True)])
        messages = self.update(old, new, downloads_strict=True)
        self.assertTrue(new.downloads[0].force_change)
        self.assertIn('has probably been updated', messages)

    def test_an_old_extra_without_unreleased_does_not_hide_a_newer_update_of_an_unreleased_one(self):
        old = game(extras=[without(extra_file(md5=None, updated=T1, old_updated=T1), 'unreleased')])
        new = game(extras=[extra_file(md5=None, updated=T2, unreleased=True)])
        messages = self.update(old, new, extras_strict=True)
        self.assertTrue(new.extras[0].force_change)
        self.assertIn('has perhaps been updated', messages)

    def test_an_old_download_without_prev_verified_is_not_verified_in_the_new_item(self):
        new = game(downloads=[dl()])
        self.update(game(downloads=[dl()]), new)
        self.assertIs(new.downloads[0].prev_verified, False)

    def test_an_old_extra_without_prev_verified_is_not_verified_in_the_new_item(self):
        new = game(extras=[extra_file()])
        self.update(game(extras=[extra_file()]), new)
        self.assertIs(new.extras[0].prev_verified, False)


class StrictForgetsTheVerificationTests(unittest.TestCase):
    """With strict, a file without an md5 is not trusted to be the same file: its new item does not count as verified (entry 38). Without strict it does."""
    def update(self, old, new, strict):
        with mock.patch.object(g, 'info'):
            g.handle_game_updates(old, new, strict, False, False)

    def test_a_download_without_md5_is_not_verified_after_a_strict_update_and_is_after_a_plain_one(self):
        for strict, expected in ((True, False), (False, True)):
            with self.subTest(strict=strict):
                new = game(downloads=[dl(md5=None)])
                self.update(game(downloads=[dl(md5=None, prev_verified=True)]), new, strict)
                self.assertIs(new.downloads[0].prev_verified, expected)

    def test_an_extra_without_md5_is_not_verified_after_a_strict_update_and_is_after_a_plain_one(self):
        for strict, expected in ((True, False), (False, True)):
            with self.subTest(strict=strict):
                new = game(extras=[extra_file(md5=None)])
                self.update(game(extras=[extra_file(md5=None, prev_verified=True)]), new, strict)
                self.assertIs(new.extras[0].prev_verified, expected)


class QueueDefaultsTests(unittest.TestCase):
    """_queue_item_downloads: a file of the manifest that lacks force_change, updated and old_updated."""
    def test_the_three_are_given_their_defaults(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        home = os.path.join(self.dir, 'lib', 'alpha')
        os.makedirs(home)
        item = g.AttrDict(name='a.exe', size=100, href='http://x/1', md5=None)
        job = SimpleNamespace(work_dict={}, provisional_dict={}, sizes={}, lock=threading.Lock(), downloadLimit=None, dryrun=True, skippreallocation=True, queue=None)
        with mock.patch.object(g, 'info'):
            g._queue_item_downloads(job, [item], home, os.path.join(self.dir, 'lib', '!downloading', 'alpha'),
                                    os.path.join(self.dir, 'lib', '!downloading', '!provisional', 'alpha'), [], [g.AttrDict(id=1, title='alpha', folder_name='alpha')])
        self.assertEqual((item.force_change, item.updated, item.old_updated), (False, None, None))


class FinishDefaultsTests(unittest.TestCase):
    """_finish_provisional_downloads: a finished file whose entry lacks one of the four flags gets its default and does not count as changed."""
    BASE = dict(size=5000, force_change=False, prev_verified=False, updated='u', old_updated=None)

    def finish(self, missing):
        item = g.AttrDict(**{k: v for k, v in self.BASE.items() if k != missing})
        job = g._DownloadJob(None, False, None)
        job.work_provisional.put(('a/f.exe', 'a/f.exe.part', item, [item]))
        g.run_report.reset('download')
        self.addCleanup(g.run_report.reset)
        with mock.patch.object(g.shutil, 'move'), mock.patch.object(g, 'save_manifest') as save, mock.patch.object(g, 'info'):
            g._finish_provisional_downloads(job)
        return item, save.called

    def test_force_change_is_false_and_the_manifest_is_not_saved_for_it(self):
        item, saved = self.finish('force_change')
        self.assertEqual((item.force_change, saved), (False, False))

    def test_updated_is_none(self):
        item, saved = self.finish('updated')
        self.assertEqual((item.updated, saved), (None, False))

    def test_old_updated_is_none(self):
        item, saved = self.finish('old_updated')
        self.assertEqual((item.old_updated, saved), (None, False))

    def test_prev_verified_is_false_and_the_manifest_is_not_saved_for_it(self):
        item, saved = self.finish('prev_verified')
        self.assertEqual((item.prev_verified, saved), (False, False))


class FolderNameDefaultTests(trs.TempDirTests):
    """folder_name defaults to the title, in the two places that built the same dict (save_manifest with the md5 xml, _index_items_by_title)."""
    def test_index_items_by_title_gives_the_title_to_an_item_without_a_folder_name(self):
        plain, named = g.AttrDict(title='alpha'), g.AttrDict(title='beta', folder_name='b')
        self.assertEqual(g._index_items_by_title([plain, named]), {'alpha': plain, 'b': named})
        self.assertEqual(plain.folder_name, 'alpha')

    def test_save_manifest_with_the_md5_xml_gives_the_title_to_an_item_without_a_folder_name(self):
        item = old_entries.old_format_game('alpha', **{'a.exe': b'a' * 50})
        self.assertNotIn('folder_name', item)
        g.save_manifest([item], update_md5_xml=True)
        self.assertEqual(item.folder_name, 'alpha')


class VerifyUnreleasedDefaultTests(trs.TempDirTests):
    """cmd_verify: a file of an old manifest without `unreleased` is a released file, so a missing one is reported."""
    def test_a_missing_file_of_an_entry_without_unreleased_is_reported(self):
        item = old_entries.old_format_game('alpha', **{'a.exe': b'a' * 50})
        without(item.downloads[0], 'unreleased')
        g.save_manifest([item])
        os.makedirs(os.path.join(self.dir, 'lib', 'alpha'))                       # the folder is there, the file is not
        g.cmd_verify(os.path.join(self.dir, 'lib'), False, [], True, True, False, False, False, [], ['windows'], ['en'], False, False, False, [], False, False, False, 0)
        self.assertEqual(len(g.run_report.failures), 1, g.run_report.failures)
        self.assertIn('a.exe', g.run_report.failures[0][0])


if __name__ == '__main__':
    unittest.main()
