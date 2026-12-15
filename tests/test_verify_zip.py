"""The zip test of verify, which no test ran before it was moved into _check_zips: a split archive (x.zip.001, x.zip.002) is put together and tested as one,
once (in memory with high_memory, in a temporary file with free_tmp_space, and not at all without both: then only name and size count); if it fails, the
parts that follow are reported as failed too without being tested again; a single .zip is tested by itself."""
import io
import os
import unittest
import zipfile

import _bootstrap  # noqa: F401
import gogrepo_delta as g
import test_run_summary as trs
from test_old_entries_and_unnamed_files import old_format_game


def zip_bytes():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('a.txt', b'gog ' * 4000)
    return buffer.getvalue()


def halves(data):
    return data[:len(data) // 2], data[len(data) // 2:]


class VerifyZipTests(trs.TempDirTests):
    def verify(self, files, high_memory=False, free_tmp_space=False, delete=False):
        game = old_format_game('alpha', **files)
        g.save_manifest([game])
        os.makedirs(os.path.join(self.dir, 'lib', 'alpha'))
        for name, data in files.items():
            with open(os.path.join(self.dir, 'lib', 'alpha', name), 'wb') as f:
                f.write(data)
        g.run_report.reset('verify')
        self.addCleanup(g.run_report.reset)
        g.cmd_verify(os.path.join(self.dir, 'lib'), False, [], True, True, True, delete, False, [], ['windows'], ['en'], False, False, False, [], False, False,
                     high_memory, free_tmp_space)
        return g.run_report.failures

    def verified(self):
        """{name: does the manifest say that the file was verified} after the run."""
        return {entry.name: entry.prev_verified for entry in g.load_manifest()[0].downloads}

    def failed(self, *names):
        return [(os.path.join('alpha', name), 'zip test failed') for name in names]

    def test_a_good_split_archive_passes_in_memory_and_in_a_temporary_file(self):
        first, second = halves(zip_bytes())
        for high_memory, free_tmp_space in ((True, False), (False, True)):
            with self.subTest(high_memory=high_memory, free_tmp_space=free_tmp_space):
                self.setUp()
                self.assertEqual(self.verify({'x.zip.001': first, 'x.zip.002': second}, high_memory, free_tmp_space), [])
                self.assertEqual(self.verified(), {'x.zip.001': True, 'x.zip.002': True})

    def test_a_broken_split_archive_fails_with_all_its_parts_the_first_time_it_is_tested(self):
        first, second = halves(zip_bytes()[:-30])                       # the end of the archive is missing: it is not a zip file
        for high_memory, free_tmp_space in ((True, False), (False, True)):
            with self.subTest(high_memory=high_memory, free_tmp_space=free_tmp_space):
                self.setUp()
                self.assertEqual(self.verify({'x.zip.001': first, 'x.zip.002': second}, high_memory, free_tmp_space), self.failed('x.zip.001', 'x.zip.002'))
                self.assertEqual(self.verified(), {'x.zip.001': False, 'x.zip.002': False})

    def test_without_high_memory_and_free_tmp_space_a_split_archive_is_not_tested_at_all(self):
        first, second = halves(zip_bytes()[:-30])
        self.assertEqual(self.verify({'x.zip.001': first, 'x.zip.002': second}), [])

    def test_a_single_zip_is_tested_by_itself(self):
        self.assertEqual(self.verify({'good.zip': zip_bytes()}), [])
        self.assertEqual(self.verified(), {'good.zip': True})
        self.setUp()
        self.assertEqual(self.verify({'bad.zip': b'this is not a zip file at all' * 10}), self.failed('bad.zip'))
        self.assertEqual(self.verified(), {'bad.zip': False})

    def test_a_file_that_failed_the_zip_test_is_deleted_with_delete_and_a_good_one_is_not(self):
        first, second = halves(zip_bytes()[:-30])
        self.verify({'bad.zip': b'this is not a zip file at all' * 10, 'good.zip': zip_bytes()}, delete=True)
        self.assertEqual(sorted(os.listdir(os.path.join(self.dir, 'lib', 'alpha'))), ['good.zip'])
        self.setUp()
        self.verify({'x.zip.001': first, 'x.zip.002': second}, high_memory=True, delete=True)
        self.assertEqual(os.listdir(os.path.join(self.dir, 'lib', 'alpha')), [])                  # both parts: the second one failed because of the first

    def test_a_broken_archive_does_not_make_the_other_files_fail(self):
        first, second = halves(zip_bytes()[:-30])
        self.assertEqual(self.verify({'x.zip.001': first, 'x.zip.002': second, 'other.bin': b'abc'}, high_memory=True), self.failed('x.zip.001', 'x.zip.002'))


if __name__ == '__main__':
    unittest.main()
