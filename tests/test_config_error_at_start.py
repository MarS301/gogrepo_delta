"""Entry 0.5.103: a config file that cannot be used no longer ends the import of the module. The module is loaded with the built-in defaults and the error
is raised when the program starts (before anything else is done); help and version work."""
import contextlib
import io
import os
import subprocess
import sys
import unittest
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g
import test_config

BAD_SETTING = '[settings]\nhttp_timeout = soon\n'
UNREADABLE = '[settings\nhttp_timeout = 20\n'
GOOD = '[settings]\nhttp_timeout = 20\n'
BAD_LANGUAGES = (('[languages]\nde = Deutsch2\n', "'de' is a built-in code"), ('[languages]\nxx = Deutsch\n', "has the code 'de' already"),
                 ('[languages]\n1x = Klingon\n', '1 to 16 lower-case letters'), ('[languages]\nxx = Klin:gon\n', 'folder name'))
DEFAULTS = dict((s[0], s[2]) for s in g.SETTINGS)


class LoadConfigForImportTests(test_config.ConfigTestCase):
    def test_without_a_file_the_defaults_and_no_error(self):
        parser, values, problems, error = g.load_config_for_import(self.path)
        self.assertEqual((parser, values, problems, error), (None, DEFAULTS, [], None))

    def test_a_good_file_gives_its_values_its_problems_and_no_error(self):
        self.write('[settings]\nhttp_timeout = 20\nhttp_timeuot = 5\n')
        parser, values, problems, error = g.load_config_for_import(self.path)
        self.assertIsNotNone(parser)
        self.assertEqual(values['http_timeout'], 20)
        self.assertEqual(len(problems), 1)
        self.assertIn("no setting 'http_timeuot'", problems[0])
        self.assertIsNone(error)

    def test_a_bad_value_gives_the_defaults_and_the_message_and_does_not_raise(self):
        self.write(BAD_SETTING)
        parser, values, problems, error = g.load_config_for_import(self.path)
        self.assertEqual((parser, values, problems), (None, DEFAULTS, []))
        self.assertIn(self.path, error)
        self.assertIn('[settings] http_timeout = soon', error)

    def test_a_file_that_cannot_be_read_gives_the_defaults_and_the_message(self):
        self.write(UNREADABLE)
        parser, values, problems, error = g.load_config_for_import(self.path)
        self.assertEqual((parser, values, problems), (None, DEFAULTS, []))
        self.assertIn('cannot be read', error)
        self.assertIn(self.path, error)

    def test_the_file_that_is_asked_for_is_read_not_the_one_of_the_environment(self):
        other = os.path.join(self.dir, 'other.cfg')
        with open(other, 'w', encoding='utf-8') as writer:
            writer.write('[settings]\nhttp_timeout = 33\n')
        self.write(BAD_SETTING)                                     # the file that the environment variable points to must not be looked at
        parser, values, problems, error = g.load_config_for_import(other)
        self.assertEqual((values['http_timeout'], error), (33, None))
        self.assertIn('[settings] http_timeout = soon', g.load_config_for_import()[3])      # without a path: the file of the environment

    def test_a_file_that_is_not_utf8_gives_the_message(self):
        self.write(GOOD, encoding='utf-16')
        self.assertIn('cannot be read', g.load_config_for_import(self.path)[3])


class ExitIfConfigErrorTests(unittest.TestCase):
    MESSAGE = 'config file x: [settings] http_timeout = soon: not a number'

    def run_it(self, argv, error=MESSAGE):
        stderr = io.StringIO()
        with mock.patch.object(g, 'CONFIG_ERROR', error), contextlib.redirect_stderr(stderr):
            try:
                g.exit_if_config_error(argv)
                return None, stderr.getvalue()
            except SystemExit as e:
                return e.code, stderr.getvalue()

    def test_a_recorded_error_stops_the_program_with_status_1_and_the_message_on_stderr(self):
        for argv in (['gogrepo_delta.py', 'list'], ['gogrepo_delta.py', 'update', '-os', 'linux'], ['gogrepo_delta.py']):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_it(argv), (1, 'error: %s\n' % self.MESSAGE))

    def test_help_and_version_never_stop(self):
        for flag in ('-h', '--help', '-v', '--version'):
            for argv in (['gogrepo_delta.py', flag], ['gogrepo_delta.py', 'list', flag]):
                with self.subTest(argv=argv):
                    self.assertEqual(self.run_it(argv), (None, ''))

    def test_without_a_recorded_error_nothing_happens(self):
        self.assertEqual(self.run_it(['gogrepo_delta.py', 'list'], error=None), (None, ''))

    def test_process_argv_stops_first_thing_for_every_caller(self):
        stderr = io.StringIO()
        with mock.patch.object(g, 'CONFIG_ERROR', 'boom'), mock.patch.object(g, 'build_parser') as parser, contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as caught:
                g.process_argv(['gogrepo_delta.py', 'list'])
        self.assertEqual(caught.exception.code, 1)
        self.assertEqual(stderr.getvalue(), 'error: boom\n')
        parser.assert_not_called()                                   # nothing else was done before the stop


class ImportAndStartTests(test_config.ConfigTestCase):
    """Fresh processes: the module is loaded once per process, so the import itself has to be tried in one."""

    def run_python(self, code, config_text):
        self.write(config_text)
        return subprocess.run([sys.executable, '-c', test_config.IMPORTER + code, test_config.SCRIPT_DIR], capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, PYTHONIOENCODING='utf-8', **{test_config.ENV: self.path}), cwd=self.dir, stdin=subprocess.DEVNULL)

    def only_the_config_file_is_left(self):
        return sorted(os.listdir(self.dir)) == [os.path.basename(self.path)]

    def test_importing_with_a_bad_setting_does_not_exit_and_uses_the_defaults(self):
        code = "print('imported', g.HTTP_TIMEOUT, g.USER_CONFIG_PARSER, g.EXTRA_LANGUAGES, 'http_timeout = soon' in g.CONFIG_ERROR)"
        result = self.run_python(code, BAD_SETTING + '[languages]\nxx = Klingon\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip().splitlines()[-1], 'imported %s None {} True' % DEFAULTS['http_timeout'])
        self.assertEqual(_bootstrap.without_old_python_warning(result.stderr), '')

    def test_importing_a_file_that_cannot_be_read_does_not_exit(self):
        result = self.run_python("print('imported', 'cannot be read' in g.CONFIG_ERROR)", UNREADABLE)
        self.assertEqual((result.returncode, result.stdout.strip().splitlines()[-1]), (0, 'imported True'))

    def test_importing_with_a_bad_language_does_not_exit_and_adds_no_language(self):
        for text, words in BAD_LANGUAGES:
            with self.subTest(text=text):
                code = "print('imported', len(g.LANG_TABLE), g.EXTRA_LANGUAGES, %r in g.CONFIG_ERROR)" % words
                result = self.run_python(code, text)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip().splitlines()[-1], 'imported 32 {} True')

    def test_a_good_file_leaves_no_recorded_error(self):
        result = self.run_python("print(g.CONFIG_ERROR, g.HTTP_TIMEOUT)", GOOD)
        self.assertEqual((result.returncode, result.stdout.strip().splitlines()[-1]), (0, 'None 20'))

    def test_the_program_stops_before_anything_else_for_every_kind_of_error(self):
        cases = [(BAD_SETTING, ['http_timeout = soon']), (UNREADABLE, ['cannot be read'])] + [(t, ['[languages]', w]) for t, w in BAD_LANGUAGES]
        for text, words in cases:
            with self.subTest(text=text):
                self.write(text)
                result = self.run_program('list')
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                stderr = _bootstrap.without_old_python_warning(result.stderr)       # 3.8 and 3.9 print one warning line first
                for word in [self.path] + words:
                    self.assertIn(word, stderr)
                self.assertNotIn('Traceback', stderr)
                self.assertTrue(stderr.startswith('error: config file %s' % self.path), stderr)
                self.assertTrue(stderr.endswith('\n') and not stderr.endswith('\n\n'), repr(stderr))      # as the import printed it
                if '[languages]' not in text:                            # the text of a settings or read error is also what the loader reports
                    self.assertEqual(stderr, 'error: %s\n' % g.load_config_for_import(self.path)[3])
                else:
                    self.assertEqual(stderr.count('\n'), 1, stderr)
                self.assertTrue(self.only_the_config_file_is_left(), os.listdir(self.dir))   # no log, no manifest, no new config file
                self.assertEqual(self.read(), text)

    def test_the_first_error_wins_when_the_settings_and_the_languages_are_both_bad(self):
        self.write(BAD_SETTING + BAD_LANGUAGES[0][0])
        result = self.run_program('list')
        self.assertEqual(result.returncode, 1)
        self.assertIn('http_timeout = soon', result.stderr)
        self.assertNotIn('[languages]', result.stderr)

    def test_help_and_version_work_with_a_bad_config(self):
        self.write(BAD_SETTING)
        for flag, words in (('--version', 'gogrepo'), ('-v', 'gogrepo'), ('-h', 'usage'), ('--help', 'usage')):
            with self.subTest(flag=flag):
                result = self.run_program(flag)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(words, (result.stdout + result.stderr).lower())
                self.assertNotIn('http_timeout', result.stdout + result.stderr)
        self.assertEqual(self.read(), BAD_SETTING)

    def test_the_check_is_the_first_thing_in_the_main_block(self):
        """Not observable from outside (a bad config file is never changed by what runs before the check), so the order is pinned in the source:
        before the wakelock and the creation of the config file, as when the import ended the program."""
        with open(test_config.SCRIPT, encoding='utf-8') as reader:
            source = reader.read()
        block = source[source.index('if __name__ == "__main__":'):]
        check = block.index('exit_if_config_error(sys.argv)')
        self.assertLess(check, block.index('Wakelock()'))
        self.assertLess(check, block.index('ensure_config_file()'))
        self.assertLess(check, block.index('process_argv(sys.argv)'))

    def test_a_good_config_starts_as_before(self):
        self.write(GOOD)
        result = self.run_program('--version')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('error', result.stderr.lower())


if __name__ == '__main__':
    unittest.main()
