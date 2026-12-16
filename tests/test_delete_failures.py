"""D4 (the 'Failed to delete' handlers and the plural of 'file(s)', 'folder(s)' and the rest, each written out many times before the two helpers):
what the four commands that delete say and report when something cannot be deleted. The tests of the commands only looked at the reason (that it
holds the text of the error); here the message, the path and the whole reason are pinned. DeleteFailureTests does not use the helpers, so it
describes the old code too."""
import os
import unittest
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g
import test_run_summary as trs


def make(*parts, data=None):
    path = os.path.join(*parts)
    if data is None:
        os.makedirs(path)
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)
    return path


class DeleteFailureTests(trs.TempDirTests):
    def run_with(self, command, *args, rmtree=None, remove=None):
        """Runs the command with deleting replaced by something that fails; returns the arguments of every error() and the failures of the report."""
        patches = [mock.patch.object(g, 'error')]
        if rmtree is not None:
            patches.append(mock.patch.object(g.shutil, 'rmtree', side_effect=rmtree))
        if remove is not None:
            patches.append(mock.patch.object(g.os, 'remove', side_effect=remove))
        with patches[0] as error:
            for p in patches[1:]:
                p.start()
                self.addCleanup(p.stop)
            command(*args)
        return [c.args[0] for c in error.call_args_list], sorted(g.run_report.failures)

    def test_trash_says_which_folder_it_could_not_delete_and_why(self):
        g.save_manifest([])
        folder = make(self.dir, g.ORPHAN_DIR_NAME, 'leftover')
        errors, failures = self.run_with(g.cmd_trash, self.dir, False, False, True, True, False, rmtree=OSError('in use'))
        self.assertEqual(errors, ['Failed to delete directory: ' + folder])
        self.assertEqual(failures, [(folder, 'could not be deleted: in use')])

    def test_trash_all_says_which_entries_it_could_not_delete_and_goes_on(self):
        folder = make(self.dir, g.ORPHAN_DIR_NAME, 'game_a', 'top.bin', data=b'1')
        folder = os.path.dirname(folder)
        loose = make(self.dir, g.ORPHAN_DIR_NAME, 'loose.txt', data=b'12345')
        real = g.os.remove
        errors, failures = self.run_with(g.cmd_trash_all, self.dir, False, True, rmtree=OSError('in use'),
                                         remove=lambda path: (_ for _ in ()).throw(OSError('locked')) if path == loose else real(path))
        self.assertEqual(sorted(errors), sorted(['Failed to delete: ' + folder, 'Failed to delete: ' + loose]))
        self.assertEqual(failures, sorted([(folder, 'could not be deleted: in use'), (loose, 'could not be deleted: locked')]))

    def test_clear_partial_downloads_says_which_folders_it_could_not_delete_and_why(self):
        folders = [make(self.dir, g.DOWNLOADING_DIR_NAME, name) for name in ('game_a', 'game_b')]
        errors, failures = self.run_with(g.cmd_clear_partial_downloads, self.dir, False, rmtree=OSError('in use'))
        self.assertEqual(sorted(errors), sorted('Failed to delete directory: ' + f for f in folders))
        self.assertEqual(failures, sorted((f, 'could not be deleted: in use') for f in folders))

    def test_clear_provisional_says_which_folder_and_which_file_it_could_not_delete_and_why(self):
        folder = make(self.dir, g.DOWNLOADING_DIR_NAME, g.PROVISIONAL_DIR_NAME, 'game_c', 'done.bin', data=b'3')
        folder = os.path.dirname(folder)
        loose = make(self.dir, g.DOWNLOADING_DIR_NAME, g.PROVISIONAL_DIR_NAME, 'loose.bin', data=b'44')
        errors, failures = self.run_with(g.cmd_clear_provisional, self.dir, False, rmtree=OSError('in use'), remove=OSError('locked'))
        self.assertEqual(sorted(errors), sorted(['Failed to delete: ' + folder, 'Failed to delete: ' + loose]))
        self.assertEqual(failures, sorted([(folder, 'could not be deleted: in use'), (loose, 'could not be deleted: locked')]))

    def test_a_dry_run_deletes_nothing_and_so_fails_at_nothing(self):
        make(self.dir, g.DOWNLOADING_DIR_NAME, 'game_a')
        errors, failures = self.run_with(g.cmd_clear_partial_downloads, self.dir, True, rmtree=OSError('in use'))
        self.assertEqual((errors, failures), ([], []))


class HelperTests(unittest.TestCase):
    def test_plural_is_empty_for_one_and_s_for_everything_else(self):
        self.assertEqual([g.plural(n) for n in (0, 1, 2, 3, 11, 100, -1)], ['s', '', 's', 's', 's', 's', 's'])
        self.assertEqual('%d file%s' % (1, g.plural(1)) + ', ' + '%d file%s' % (2, g.plural(2)), '1 file, 2 files')

    def test_failed_to_delete_says_directory_only_when_it_is_one_and_reports_the_reason(self):
        for directory, text in ((False, 'Failed to delete: x'), (True, 'Failed to delete directory: x')):
            with self.subTest(directory=directory), mock.patch.object(g, 'error') as error, mock.patch.object(g.run_report, 'fail') as fail:
                g._failed_to_delete('x', OSError('boom'), directory=directory)
            error.assert_called_once_with(text)
            fail.assert_called_once_with('x', 'could not be deleted: boom')


if __name__ == '__main__':
    unittest.main()
