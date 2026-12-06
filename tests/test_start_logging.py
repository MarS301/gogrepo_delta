"""Entry 0.5.104: importing the script no longer attaches the console handler, changes how stdout and stderr write, registers the exit hook or logs the
config warnings; start_logging() does that when the program starts (the main block calls it right after the config check). It is not called by main()
or process_argv(), which the tests call over and over, and calling it twice is the same as calling it once."""
import contextlib
import inspect
import io
import os
import subprocess
import sys
import unittest
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g
import test_config

# Runs in a fresh process: the import itself is what is looked at, so what the process does before it is recorded first.
PROBE = ("import sys, types, atexit, importlib.util\n"
         "for name in ('html5lib', 'psutil'):\n"
         "    try:\n        __import__(name)\n    except ImportError:\n        sys.modules[name] = types.ModuleType(name)\n"
         "registered = []\n"
         "_real_register = atexit.register\n"
         "def _recording(func, *args, **kwargs):\n"
         "    registered.append(getattr(func, '__name__', repr(func)))\n"
         "    return _real_register(func, *args, **kwargs)\n"
         "atexit.register = _recording\n"
         "errors_before = (sys.stdout.errors, sys.stderr.errors)\n"
         "spec = importlib.util.spec_from_file_location('gogrepo_delta', sys.argv[1])\n"
         "g = importlib.util.module_from_spec(spec)\n"
         "sys.modules['gogrepo_delta'] = g\n"
         "spec.loader.exec_module(g)\n")
UNKNOWN_SETTING = '[settings]\nhttp_timeuot = 5\n'


class FreshProcessTests(test_config.ConfigTestCase):
    def probe(self, code, config=None):
        if config is not None:
            self.write(config)
        return subprocess.run([sys.executable, '-c', PROBE + code, test_config.SCRIPT], capture_output=True, text=True, timeout=60, cwd=self.dir,
                              env=dict(os.environ, PYTHONIOENCODING='utf-8:strict', **{test_config.ENV: self.path}), stdin=subprocess.DEVNULL)    # both streams start strict

    def lines(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_importing_changes_nothing_about_the_streams_the_exit_hook_and_the_handlers(self):
        result = self.probe("print(errors_before == (sys.stdout.errors, sys.stderr.errors))\n"
                            "print('flush_summarised' in registered)\n"
                            "print(g.consoleHandler in g.rootLogger.handlers, g.loggingHandler in g.rootLogger.handlers)\n")
        self.assertEqual(self.lines(result), ['True', 'False', 'False False'])
        self.assertEqual(_bootstrap.without_old_python_warning(result.stderr), '')

    def test_nothing_is_logged_or_printed_while_importing_not_even_the_config_warnings(self):
        result = self.probe("print('problems', len(g.CONFIG_PROBLEMS))\n", UNKNOWN_SETTING)
        self.assertEqual(self.lines(result), ['problems 1'])               # the warning used to be printed here, before this line
        self.assertEqual(_bootstrap.without_old_python_warning(result.stderr), '')                                # and with no handler attached Python would print it to stderr

    def test_start_logging_does_what_the_import_used_to_do(self):
        result = self.probe("g.start_logging()\n"
                            "print(sys.stdout.errors, sys.stderr.errors)\n"
                            "print(registered.count('flush_summarised'))\n"
                            "print(g.consoleHandler in g.rootLogger.handlers, g.consoleHandler.stream is sys.stdout)\n"
                            "print(g.loggingHandler in g.rootLogger.handlers)\n", UNKNOWN_SETTING)
        lines = self.lines(result)
        self.assertIn("no setting 'http_timeuot'", lines[0])               # the config warning, printed by the console handler
        self.assertEqual(lines[1:], ['backslashreplace backslashreplace', '1', 'True True', 'False'])    # the file handler is attached later, by process_argv

    def test_calling_it_twice_is_the_same_as_once(self):
        result = self.probe("g.start_logging()\ng.start_logging()\n"
                            "print(registered.count('flush_summarised'), g.rootLogger.handlers.count(g.consoleHandler))\n", UNKNOWN_SETTING)
        lines = self.lines(result)
        self.assertEqual(len([line for line in lines if "no setting 'http_timeuot'" in line]), 1)         # the warning is not repeated
        self.assertEqual(lines[-1], '1 1')

    def test_the_console_handler_writes_to_the_stdout_of_the_moment_it_is_started(self):
        result = self.probe("import io\nbuffer = io.StringIO()\nsys.stdout = buffer\ng.start_logging()\nsys.stdout = sys.__stdout__\n"
                            "g.info('hello from the program')\n"
                            "print('bound', g.consoleHandler.stream is buffer, 'hello from the program' in buffer.getvalue())\n")
        self.assertEqual(self.lines(result), ['bound True True'])

    def test_the_exit_hook_prints_a_pending_summary_after_the_start_and_not_before(self):
        note = "g.note_summarised('key', 'item1', 'the summary: {count} item(s): {items}')\n"
        started = self.probe("g.start_logging()\n" + note)
        self.assertIn('the summary: 1 item(s): item1', started.stdout)
        not_started = self.probe(note)
        self.assertEqual((not_started.returncode, not_started.stdout, _bootstrap.without_old_python_warning(not_started.stderr)), (0, '', ''))

    def test_a_real_run_prints_the_config_warning_once(self):
        self.write(UNKNOWN_SETTING)
        result = self.run_program('--version')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("no setting 'http_timeuot'"), 1)


class SourceTests(unittest.TestCase):
    def test_the_main_block_starts_the_logging_right_after_the_config_check(self):
        with open(test_config.SCRIPT, encoding='utf-8') as reader:
            source = reader.read()
        block = source[source.index('if __name__ == "__main__":'):]
        order = [block.index(part) for part in ('exit_if_config_error(sys.argv)', 'start_logging()', 'Wakelock()', 'ensure_config_file()', 'process_argv(sys.argv)')]
        self.assertEqual(order, sorted(order))

    def test_main_and_process_argv_do_not_start_the_logging(self):
        for function in (g.main, g.process_argv, g.exit_if_config_error):
            self.assertNotIn('start_logging', inspect.getsource(function), function.__name__)


class StartLoggingTests(unittest.TestCase):
    """In this process, which has loaded the module and never started it (the tests must not leave anything behind)."""

    def setUp(self):
        self.registered = []
        for patcher in (mock.patch.object(g, '_logging_started', False), mock.patch.object(g.atexit, 'register', side_effect=self.registered.append),
                        mock.patch.object(g, 'CONFIG_PROBLEMS', ['a problem in the config'])):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.assertNotIn(g.consoleHandler, g.rootLogger.handlers)
        self.addCleanup(g.consoleHandler.setStream, g.consoleHandler.stream)
        self.addCleanup(g.rootLogger.removeHandler, g.consoleHandler)

    def test_it_attaches_the_console_handler_registers_the_hook_and_logs_the_config_warnings_once(self):
        with self.assertLogs('gogrepoc', level='WARNING') as logs:
            g.start_logging()
            g.start_logging()
            self.assertEqual(g.rootLogger.handlers.count(g.consoleHandler), 1)       # inside: assertLogs puts the original handlers back when it ends
        self.assertEqual(self.registered, [g.flush_summarised])
        self.assertEqual([record.getMessage() for record in logs.records], ['a problem in the config'])
        self.assertTrue(g._logging_started)

    def test_a_console_handler_that_is_already_attached_is_not_attached_again(self):
        g.rootLogger.addHandler(g.consoleHandler)
        g.start_logging()
        self.assertEqual(g.rootLogger.handlers.count(g.consoleHandler), 1)

    def test_the_handler_is_bound_to_the_current_stdout(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            g.start_logging()
        self.assertIs(g.consoleHandler.stream, buffer)

    def test_a_stream_that_cannot_be_reconfigured_is_left_alone(self):
        class Locked(io.StringIO):
            def reconfigure(self, **kwargs):
                raise ValueError('cannot be reconfigured')
        with contextlib.redirect_stdout(Locked()), contextlib.redirect_stderr(io.StringIO()):       # no reconfigure at all, and one that fails
            g.start_logging()
        self.assertEqual(self.registered, [g.flush_summarised])                                    # and the rest was still done


if __name__ == '__main__':
    unittest.main()
