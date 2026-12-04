import errno
import os
import shutil
import tempfile
import unittest
from unittest import mock
import _bootstrap  # noqa: F401
import gogrepo_delta as g
from gogrepo_delta import move_with_increment_on_clash


class MoveWithIncrementOnClashTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.src = os.path.join(self.root, 'src')
        self.dst = os.path.join(self.root, 'orphan')
        os.makedirs(self.src)
        os.makedirs(self.dst)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def put(self, folder, name, text):
        with open(os.path.join(folder, name), 'w') as f:
            f.write(text)

    def read(self, folder, name):
        with open(os.path.join(folder, name)) as f:
            return f.read()

    def move(self, name):
        with self.assertLogs('gogrepoc', level='WARNING') if os.path.exists(os.path.join(self.dst, name)) else _Null():
            move_with_increment_on_clash(os.path.join(self.src, name), os.path.join(self.dst, name))

    def test_no_clash_moves_the_file_as_is(self):
        self.put(self.src, 'setup.exe', 'new')
        self.move('setup.exe')
        self.assertEqual(self.read(self.dst, 'setup.exe'), 'new')

    def test_clash_gets_a_counter_before_the_extension(self):
        self.put(self.src, 'setup.exe', 'new')
        self.put(self.dst, 'setup.exe', 'old')
        self.move('setup.exe')
        self.assertEqual(sorted(os.listdir(self.dst)), ['setup(1).exe', 'setup.exe'])
        self.assertEqual(self.read(self.dst, 'setup(1).exe'), 'new')
        self.assertEqual(self.read(self.dst, 'setup.exe'), 'old')

    def test_file_without_extension_no_longer_crashes(self):
        # Regression: used to raise IndexError (e.g. an orphaned README moved onto an existing README)
        self.put(self.src, 'README', 'new')
        self.put(self.dst, 'README', 'old')
        self.move('README')
        self.assertEqual(sorted(os.listdir(self.dst)), ['README', 'README(1)'])
        self.assertEqual(self.read(self.dst, 'README(1)'), 'new')

    def test_counter_keeps_increasing_until_a_free_name_is_found(self):
        for name in ('README', 'README(1)', 'README(2)'):
            self.put(self.dst, name, 'old')
        self.put(self.src, 'README', 'new')
        self.move('README')
        self.assertEqual(self.read(self.dst, 'README(3)'), 'new')

    def test_dotfile_clash(self):
        self.put(self.src, '.hidden', 'new')
        self.put(self.dst, '.hidden', 'old')
        self.move('.hidden')
        self.assertEqual(self.read(self.dst, '.hidden(1)'), 'new')

    def test_bin_set_part_numbers_stay_last(self):
        self.put(self.src, 'setup-1.bin', 'new')
        self.put(self.dst, 'setup-1.bin', 'old')
        self.move('setup-1.bin')
        self.assertEqual(self.read(self.dst, 'setup(1)-1.bin'), 'new')

    def test_existing_destination_directory_receives_the_source_inside_it(self):
        # Unchanged behaviour: for a directory destination shutil.move nests the source, no counter is added.
        os.makedirs(os.path.join(self.src, 'extras'))
        os.makedirs(os.path.join(self.dst, 'extras'))
        self.put(os.path.join(self.src, 'extras'), 'a.txt', 'x')
        move_with_increment_on_clash(os.path.join(self.src, 'extras'), os.path.join(self.dst, 'extras'))
        self.assertEqual(self.read(os.path.join(self.dst, 'extras', 'extras'), 'a.txt'), 'x')


class MoveClashLimitTests(unittest.TestCase):
    """Entry 0.5.101: a loop instead of a recursion, and a FileExistsError (an OSError) when no free name is left."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.src = os.path.join(self.root, 'new.txt')
        self.dst = os.path.join(self.root, 'orphan', 'setup.exe')
        self.folder = os.path.dirname(self.dst)
        os.makedirs(self.folder)
        with open(self.src, 'w') as f:
            f.write('new')

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def numbered(self, count):
        return g.numbered_name(os.path.splitext(self.dst)[0], '.exe', count)

    def take(self, *counts):
        for count in counts:
            with open(self.dst if count == 0 else self.numbered(count), 'w') as f:
                f.write('old %d' % count)

    def listing(self):
        return sorted(os.listdir(self.folder))

    def contents(self):
        result = {}
        for name in self.listing():
            with open(os.path.join(self.folder, name)) as f:
                result[name] = f.read()
        return result

    def test_more_taken_names_than_the_recursion_limit_still_find_the_free_one(self):
        taken = {self.dst} | {self.numbered(n) for n in range(1, 1501)}
        with mock.patch.object(g, 'MAX_CLASH_COUNT', 2000), mock.patch.object(g.os.path, 'exists', lambda p: p in taken), \
                mock.patch.object(g.os.path, 'isdir', lambda p: False), mock.patch.object(g.shutil, 'move') as moved, mock.patch.object(g, 'warn'):
            move_with_increment_on_clash(self.src, self.dst)
        moved.assert_called_once_with(self.src, self.numbered(1501))

    def test_when_every_numbered_name_is_taken_it_raises_an_oserror_after_the_limit(self):
        with mock.patch.object(g.os.path, 'exists', lambda p: True), mock.patch.object(g.os.path, 'isdir', lambda p: False), \
                mock.patch.object(g.shutil, 'move') as moved, self.assertLogs('gogrepoc', level='WARNING') as logs:
            with self.assertRaises(FileExistsError) as caught:
                move_with_increment_on_clash(self.src, self.dst)
        self.assertIsInstance(caught.exception, OSError)                      # what the callers that catch OSError expect
        self.assertEqual(caught.exception.errno, errno.EEXIST)
        self.assertEqual(caught.exception.filename, self.dst)
        self.assertIn(str(g.MAX_CLASH_COUNT), str(caught.exception))
        moved.assert_not_called()
        self.assertEqual(len(logs.output), g.MAX_CLASH_COUNT)                 # one warning for each numbered name that was tried
        self.assertIn('Trying "%s"' % self.numbered(g.MAX_CLASH_COUNT), logs.output[-1])

    def test_the_limit_is_a_thousand_numbered_names(self):
        self.assertEqual(g.MAX_CLASH_COUNT, 1000)

    def test_the_last_numbered_name_is_still_used_and_the_next_one_is_not(self):
        with mock.patch.object(g, 'MAX_CLASH_COUNT', 3):
            self.take(0, 1, 2)
            with self.assertLogs('gogrepoc', level='WARNING'):
                move_with_increment_on_clash(self.src, self.dst)                  # (3) is free: it is the last name that is tried
            self.assertEqual(self.listing(), ['setup(1).exe', 'setup(2).exe', 'setup(3).exe', 'setup.exe'])
            self.assertFalse(os.path.exists(self.src))
            with open(self.src, 'w') as f:
                f.write('again')
            with self.assertLogs('gogrepoc', level='WARNING'), self.assertRaises(FileExistsError):
                move_with_increment_on_clash(self.src, self.dst)                  # (4) would be free, but is beyond the limit
        self.assertEqual(self.listing(), ['setup(1).exe', 'setup(2).exe', 'setup(3).exe', 'setup.exe'])
        with open(self.src) as f:
            self.assertEqual(f.read(), 'again')                                   # the source is where it was

    def test_a_failed_move_changes_nothing(self):
        with mock.patch.object(g, 'MAX_CLASH_COUNT', 2):
            self.take(0, 1, 2)
            before = self.contents()
            with self.assertLogs('gogrepoc', level='WARNING'), self.assertRaises(FileExistsError):
                move_with_increment_on_clash(self.src, self.dst)
        self.assertEqual(self.contents(), before)
        self.assertTrue(os.path.exists(self.src))

    def test_every_numbered_name_that_is_tried_is_reported_once(self):
        self.take(0, 1, 2)
        with self.assertLogs('gogrepoc', level='WARNING') as logs:
            move_with_increment_on_clash(self.src, self.dst)
        expected = ['Unresolved destination clash for "%s" detected. Trying "%s"' % (self.dst, self.numbered(n)) for n in (1, 2, 3)]
        self.assertEqual(len(logs.output), 3)
        for line, text in zip(logs.output, expected):
            self.assertTrue(line.endswith(text), line)

    def test_the_call_with_a_start_count_still_works(self):
        self.take(0, 1)
        with self.assertLogs('gogrepoc', level='WARNING'):
            move_with_increment_on_clash(self.src, self.dst, 1)
        self.assertEqual(self.listing(), ['setup(1).exe', 'setup(2).exe', 'setup.exe'])

    def test_a_free_name_is_used_without_a_warning(self):
        with mock.patch.object(g, 'warn') as warned:
            move_with_increment_on_clash(self.src, self.dst)
        warned.assert_not_called()
        self.assertEqual(self.listing(), ['setup.exe'])


class _Null(object):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


if __name__ == '__main__':
    unittest.main()
