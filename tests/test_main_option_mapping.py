"""Guard for D2 (the repeated conversions in main()): which option of the command line reaches which argument of the command that main() runs, and the
few rules that main() applies on the way (-skipgames, -id, -downloadlimit, -wait, the tag filter, the deprecated -clean, -installersonly).

The table SLOTS says, for every command, which parsed option is argument 1, 2, 3 ... of its cmd_ function (`('not', 'full')`: the opposite of the option,
`False`: always False). Every option is then set alone and must change exactly its own argument and nothing else, so a swapped, dropped or inverted argument
shows. The other tests pin the rules. The help text of the options is not looked at here, and the defaults of -os and -lang are in test_defaults.py.

Found while writing this (changing main() in 170 ways and running these tests): in `import`, main() sets args.skipgames to False and then asks `if args.skipgames:`
to set the three skip options, so that block can never run; D2 can remove it. `update` always passes lang_fallback=None, so that keyword cannot be seen there."""
import argparse
import contextlib
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g

BASE = ['-os', 'mac', '-lang', 'en']          # given explicitly, so that the detection of this computer does not matter
SELECTING = {'update': ['update'], 'download': ['download', 'SAVEDIR'], 'import': ['import', 'SRC', 'DEST'], 'verify': ['verify', 'GAMEDIR'],
             'backup': ['backup', 'SRC', 'DEST']}
FUNCTIONS = dict(update='cmd_update', download='cmd_download', verify='cmd_verify', backup='cmd_backup', clear_partial_downloads='cmd_clear_partial_downloads',
                 clean='cmd_clean_stages', list='cmd_list', export='cmd_export', wishlist='cmd_wishlist', trash='cmd_trash', selfupdate='cmd_selfupdate',
                 diagnostics='cmd_output_diagnostic_data')
FUNCTIONS['import'] = 'cmd_import'

# command: (leading command line, the positional arguments of the cmd_ function, the keyword arguments of it: {keyword: option})
SLOTS = {
    'update': (['update'] + BASE,
               ['os', 'lang', 'skipknown', 'updateonly', ('not', 'full'), 'ids', 'skipids', 'skiphidden', 'installers', 'resumemode', 'strictverify', 'strictdupe',
                'lenientdownloadsupdate', 'strictextrasupdate', 'md5xmls', 'nochangelogs', 'diagnostic'],
               dict(tags='tags', skiptags='skiptags', movies='movies', moviequality='moviequality', notags='notags')),
    'download': (['download', 'SAVEDIR'] + BASE,
                 ['savedir', 'skipextras', 'skipids', 'dryrun', 'ids', 'os', 'lang', 'skipgalaxy', 'skipstandalone', 'skipshared', 'skipfiles', 'covers', 'backgrounds',
                  'skippreallocation', ('not', 'nocleanimages'), 'downloadlimit'],
                 dict(use_blake3=('not', 'noblake3'))),
    'import': (['import', 'SRC', 'DEST'] + BASE,
               ['src_dir', 'dest_dir', 'os', 'lang', False, 'skipids', 'ids', 'skipgalaxy', 'skipstandalone', 'skipshared', False], {}),
    'verify': (['verify', 'GAMEDIR'] + BASE,
               ['gamedir', 'skipextras', 'skipids', ('not', 'skipmd5'), ('not', 'skipsize'), ('not', 'skipzip'), 'delete', ('not', 'noclean'), 'ids', 'os', 'lang',
                'skipgalaxy', 'skipstandalone', 'skipshared', 'skipfiles', 'forceverify', 'permissivechangeclear', 'highmemory', ('not', 'lowtmpspace')],
               dict(use_blake3=('not', 'noblake3'))),
    'backup': (['backup', 'SRC', 'DEST'] + BASE,
               ['src_dir', 'dest_dir', 'skipextras', 'os', 'lang', 'ids', 'skipids', 'skipgalaxy', 'skipstandalone', 'skipshared'], {}),
    'clear_partial_downloads': (['clear_partial_downloads', 'GAMEDIR'], ['gamedir', 'dryrun'], {}),
    'clean': (['clean', 'GAMEDIR'], ['gamedir', 'orphans', 'partials', 'provisional', 'trash', 'installers', 'images', 'folders', 'relaxed', 'dryrun', 'all', 'yes'], {}),
    'list': (['list', 'word1', 'word2'], ['words', 'os', 'skipos', 'lang', 'skiplang', 'format', 'tags', 'skiptags', 'notags'], {}),
    'export': (['export'], ['output', 'savedir', 'delimiter'], {}),
    'wishlist': (['wishlist'], ['output', 'csv', 'prices', 'country', 'currency', 'delimiter'], {}),
    'trash': (['trash', 'GAMEDIR'], ['gamedir', 'installers', 'images', 'folders', 'relaxed', 'dryrun'], {}),
    'selfupdate': (['selfupdate'], ['check'], {}),
    'diagnostics': (['diagnostics'], ['verbose'], {}),
}
# the options that are not simply copied: checked by the tests of the rules below
RULES = {('download', 'downloadlimit'), ('update', 'ids'), ('trash', 'installers')}
# options that the command line check only accepts together with others: the baseline of their test has these too
NEEDS = {('clean', 'installers'): ['-trash'], ('clean', 'images'): ['-trash'], ('clean', 'folders'): ['-trash'], ('clean', 'relaxed'): ['-trash'],
         ('clean', 'all'): ['-trash'], ('clean', 'yes'): ['-trash', '-all']}


def action_of(command, dest):
    for action in g.build_parser()[1].choices[command]._actions:
        if action.dest == dest:
            return action
    raise AssertionError('%s has no option %s' % (command, dest))


SAMPLES = dict(os=['linux', 'windows'], skipos=['linux'], lang=['de', 'fr'], skiplang=['de'])      # values that pass the check of -os and -lang
STRING_SAMPLES = dict(moviequality='720p')


def tokens_and_value(command, dest):
    """The command line that sets the option `dest` of the command to a value other than its default, and that value."""
    action = action_of(command, dest)
    if not action.option_strings:
        return None, None                                                       # a positional argument: it is in the leading command line
    flag = action.option_strings[0]
    if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
        return [flag], action.const
    if action.nargs == '*':
        values = SAMPLES.get(dest, ['v1', 'v2'])
        return [flag] + values, values
    if action.choices:
        other = [c for c in action.choices if c != action.default][0]
        return [flag, other], other
    if action.type is float:
        return [flag, '2.5'], 2.5
    value = STRING_SAMPLES.get(dest, 'value_' + dest)
    return [flag, value], value


def without_option(line, flag):
    """The command line without the option `flag` and its one value (BASE has only single values)."""
    if flag not in line:
        return list(line)
    at = line.index(flag)
    return line[:at] + line[at + 2:]


class MainTestCase(unittest.TestCase):
    def setUp(self):
        self.cwd = os.getcwd()
        self.dir = tempfile.mkdtemp()
        os.chdir(self.dir)                                                      # no config file of a developer is read here
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.addCleanup(os.chdir, self.cwd)
        self.addCleanup(setattr, g, 'MANIFEST_FORMAT', g.MANIFEST_FORMAT)
        self.addCleanup(setattr, g, 'MANIFEST_USE_BACKUP', g.MANIFEST_USE_BACKUP)

    def run_main(self, argv, tags_apply=True, login_ok=True, order=None, detected_lang='en'):
        """Runs main() on the command line with every command replaced; returns (status, the mocks by name). `order` (a list) collects 'sleep' and the
        name of the command in the order in which they happen."""
        mocks = {}
        with mock.patch.multiple(g, **{name: mock.DEFAULT for name in list(FUNCTIONS.values()) + ['cmd_login', 'apply_tag_options', 'warn', 'info']}) as patched, \
                mock.patch.object(g, 'detect_os', return_value=('mac', 'detected')), mock.patch.object(g, 'detect_lang', return_value=(detected_lang, 'system')), \
                mock.patch.object(g.time, 'sleep') as sleep:
            self.tag_ids = []
            patched['apply_tag_options'].side_effect = lambda a: self.tag_ids.append(list(a.ids)) or tags_apply
            patched['cmd_login'].return_value = login_ok
            if order is not None:
                sleep.side_effect = lambda seconds: order.append('sleep')
                for name in list(FUNCTIONS.values()):
                    patched[name].side_effect = lambda *a, _name=name, **k: order.append(_name)
            status = g.main(g.process_argv(['gogrepo_delta.py'] + argv + ['-nolog']))
            mocks = dict(patched, sleep=sleep)
        return status, mocks

    def call_of(self, command, argv):
        _, mocks = self.run_main(argv)
        function = mocks[FUNCTIONS[command]]
        self.assertEqual(function.call_count, 1, '%s was not run once' % FUNCTIONS[command])
        return list(function.call_args[0]), dict(function.call_args[1])


def expected_slot(spec, value):
    return (not value) if isinstance(spec, tuple) else value


class OptionToArgumentTests(MainTestCase):
    def test_every_option_reaches_its_own_argument_and_only_that(self):
        for command, (lead, slots, keywords) in SLOTS.items():
            base_positional, base_keywords = self.call_of(command, lead)
            self.assertEqual(len(base_positional), len(slots), command)
            wanted = [(spec, 'positional', index) for index, spec in enumerate(slots) if spec is not False] + [(spec, 'keyword', name) for name, spec in keywords.items()]
            for spec, kind, where in wanted:
                dest = spec[1] if isinstance(spec, tuple) else spec
                if (command, dest) in RULES:
                    continue
                tokens, value = tokens_and_value(command, dest)
                if tokens is None:
                    continue
                with self.subTest(command=command, option=dest):
                    line = without_option(lead, tokens[0]) if dest in ('os', 'lang') else lead     # BASE gives -os and -lang: replace them
                    needs = NEEDS.get((command, dest), [])
                    positional, keyword = self.call_of(command, line + needs + tokens)
                    want_positional, want_keywords = self.call_of(command, lead + needs) if needs else (list(base_positional), dict(base_keywords))
                    if kind == 'positional':
                        want_positional[where] = expected_slot(spec, value)
                    else:
                        want_keywords[where] = expected_slot(spec, value)
                    self.assertEqual((positional, keyword), (want_positional, want_keywords))

    def test_without_options_every_command_gets_the_defaults_of_the_parser(self):
        for command, (lead, _, _) in SLOTS.items():
            with self.subTest(command=command):
                self.assertEqual(self.call_of(command, lead), expected_default_call(command))

    def test_the_positional_arguments_of_the_command_line_reach_their_arguments_in_order(self):
        for command, (lead, slots, _) in SLOTS.items():
            positional_actions = [a for a in g.build_parser()[1].choices[command]._actions if not a.option_strings and a.dest != 'help']
            given = []
            for token in lead[1:]:
                if token.startswith('-'):
                    break
                given.append(token)
            call, _ = self.call_of(command, lead)
            with self.subTest(command=command):
                for action in positional_actions:
                    value = given if action.nargs == '*' else given.pop(0)
                    self.assertEqual(call[slots.index(action.dest)], value)


def expected_default_call(command):
    """What the cmd_ function must get when the command line has only the positional arguments (and -os mac -lang en where the lead has them):
    the positional arguments as given, and for every option the default of the parser. Written down here, not taken from a run of main()."""
    lead, slots, keywords = SLOTS[command]
    given = []
    for token in lead[1:]:
        if token.startswith('-'):
            break
        given.append(token)

    def value_of(spec):
        dest = spec[1] if isinstance(spec, tuple) else spec
        action = action_of(command, dest)
        if not action.option_strings:
            value = list(given) if action.nargs == '*' else given.pop(0)
        elif dest == 'os' and '-os' in lead:
            value = ['mac']
        elif dest == 'lang' and '-lang' in lead:
            value = ['en']
        else:
            value = action.default
        return (not value) if isinstance(spec, tuple) else value

    positional = [False if spec is False else value_of(spec) for spec in slots]
    expected_keywords = {name: value_of(spec) for name, spec in keywords.items()}
    if command in SELECTING:
        expected_keywords['lang_fallback'] = None
    return positional, expected_keywords


def position(command, name):
    return SLOTS[command][1].index(name)


class RuleTests(MainTestCase):
    def test_skipgames_means_that_no_installer_of_any_kind_is_downloaded(self):
        for command in ('download', 'verify', 'backup'):
            with self.subTest(command=command):
                call, _ = self.call_of(command, SLOTS[command][0] + ['-skipgames'])
                self.assertEqual([call[position(command, n)] for n in ('skipgalaxy', 'skipstandalone', 'skipshared')], [True, True, True])
                call, _ = self.call_of(command, SLOTS[command][0])
                self.assertEqual([call[position(command, n)] for n in ('skipgalaxy', 'skipstandalone', 'skipshared')], [False, False, False])

    def test_a_detected_language_other_than_english_brings_english_as_the_fallback_to_every_command_that_takes_one(self):
        for command, expected in (('download', 'en'), ('import', 'en'), ('verify', 'en'), ('backup', 'en'), ('update', None)):
            with self.subTest(command=command):
                function = FUNCTIONS[command]
                _, mocks = self.run_main([t for t in SLOTS[command][0] if t not in ('-lang', 'en')], detected_lang='de')
                self.assertEqual(mocks[function].call_args[1]['lang_fallback'], expected)

    def test_import_has_no_skipgames_and_never_skips_extras(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):      # the message of argparse is not wanted in the output of the tests
            g.process_argv(['gogrepo_delta.py', 'import', 'SRC', 'DEST', '-skipgames', '-nolog'])
        call, _ = self.call_of('import', SLOTS['import'][0] + ['-skipgalaxy', '-skipstandalone', '-skipshared'])
        self.assertEqual(call[4:5] + call[10:], [False, False])
        self.assertEqual(call[7:10], [True, True, True])

    def test_id_is_ids_with_one_item_in_download_and_verify(self):
        for command in ('download', 'verify'):
            with self.subTest(command=command):
                call, _ = self.call_of(command, SLOTS[command][0] + ['-id', '77'])
                self.assertEqual(call[position(command, 'ids')], ['77'])
                self.assertEqual(call[position(command, 'skipids')], [])

    def test_downloadlimit_is_given_in_bytes_and_zero_is_a_limit_too(self):
        lead = SLOTS['download'][0]
        for megabytes, expected in (('2', 2097152.0), ('0.5', 524288.0), ('0', 0.0)):
            with self.subTest(megabytes=megabytes):
                call, _ = self.call_of('download', lead + ['-downloadlimit', megabytes])
                self.assertEqual(call[position('download', 'downloadlimit')], expected)
        call, _ = self.call_of('download', lead)
        self.assertIsNone(call[position('download', 'downloadlimit')])

    def test_wait_sleeps_that_many_hours_before_the_command_and_zero_does_not_sleep(self):
        for command in ('update', 'download'):
            with self.subTest(command=command):
                order = []
                _, mocks = self.run_main(SLOTS[command][0] + ['-wait', '0.5'], order=order)
                mocks['sleep'].assert_called_once_with(1800.0)
                self.assertEqual(order, ['sleep', FUNCTIONS[command]])
                self.assertIn(mock.call('sleeping for %.2fhr...' % 0.5), mocks['info'].call_args_list)
                order = []
                _, mocks = self.run_main(SLOTS[command][0], order=order)
                mocks['sleep'].assert_not_called()
                self.assertEqual(order, [FUNCTIONS[command]])

    def test_update_with_ids_is_a_full_update_unless_something_else_was_asked(self):
        lead = SLOTS['update'][0]
        full = SLOTS['update'][1].index(('not', 'full'))
        for extra, expected_not_full in (([], True), (['-ids', '11'], False), (['-ids', '11', '-skipknown'], True), (['-ids', '11', '-updateonly'], True),
                                         (['-ids', '11', '-standard'], True), (['-ids', '11', '-full'], False), (['-full'], False)):
            with self.subTest(extra=extra):
                call, _ = self.call_of('update', lead + extra)
                self.assertEqual(call[full], expected_not_full)
        call, _ = self.call_of('update', lead + ['-ids', '11', '22'])
        self.assertEqual(call[position('update', 'ids')], ['11', '22'])

    def test_the_tag_filter_runs_first_in_the_commands_that_act_on_games_and_can_end_the_run(self):
        for command in ('download', 'verify', 'import', 'backup'):
            for tag_option in (['-tags', 'a'], ['-skiptags', 'a'], ['-notags']):
                with self.subTest(command=command, option=tag_option):
                    lead = SLOTS[command][0] + (['-id', '5'] if command in ('download', 'verify') else [])
                    status, mocks = self.run_main(lead + tag_option, tags_apply=False)
                    self.assertEqual(status, 0)
                    mocks['apply_tag_options'].assert_called_once()
                    mocks[FUNCTIONS[command]].assert_not_called()
                    status, mocks = self.run_main(lead + tag_option, tags_apply=True)
                    mocks[FUNCTIONS[command]].assert_called_once()
                    if command in ('download', 'verify'):
                        self.assertEqual(self.tag_ids, [['5']])                                        # -id was turned into ids before the filter looked at it

    def test_update_and_list_pass_the_tags_on_and_do_not_run_the_tag_filter_in_main(self):
        for command in ('update', 'list'):
            with self.subTest(command=command):
                _, mocks = self.run_main(SLOTS[command][0] + ['-tags', 'a'])
                mocks['apply_tag_options'].assert_not_called()
                mocks[FUNCTIONS[command]].assert_called_once()

    def test_the_deprecated_options_warn_and_still_work(self):
        _, mocks = self.run_main(SLOTS['verify'][0] + ['-clean'])
        self.assertEqual(mocks['warn'].call_count, 1)
        self.assertIn('-clean option is deprecated', mocks['warn'].call_args[0][0])
        _, mocks = self.run_main(SLOTS['verify'][0])
        mocks['warn'].assert_not_called()
        _, mocks = self.run_main(['clear_partial_downloads', 'GAMEDIR'])
        self.assertIn('clear_partial_downloads is deprecated', mocks['warn'].call_args[0][0])
        _, mocks = self.run_main(['trash', 'GAMEDIR'])
        self.assertIn('trash is deprecated', mocks['warn'].call_args[0][0])

    def test_trash_installersonly_means_installers(self):
        call, _ = self.call_of('trash', ['trash', 'GAMEDIR'])
        self.assertEqual(call[position('trash', 'installers')], False)
        call, _ = self.call_of('trash', ['trash', 'GAMEDIR', '-installersonly'])
        self.assertEqual(call[position('trash', 'installers')], True)
        call, _ = self.call_of('trash', ['trash', 'GAMEDIR', '-installers'])
        self.assertEqual(call[position('trash', 'installers')], True)

    def test_login_returns_zero_when_it_worked_and_one_when_not_and_prints_no_times(self):
        for ok, expected in ((True, 0), (False, 1)):
            with self.subTest(ok=ok):
                status, mocks = self.run_main(['login', 'someone', 'secret', '-browser'], login_ok=ok)
                self.assertEqual(status, expected)
                mocks['cmd_login'].assert_called_once_with('someone', 'secret', browser=True)
                self.assertNotIn('total time', ' '.join(str(c) for c in mocks['info'].call_args_list))

    def test_the_other_commands_return_the_exit_status_of_the_run_and_print_the_time(self):
        with mock.patch.object(g.run_report, 'exit_status', return_value=7):
            status, mocks = self.run_main(['export'])
        self.assertEqual(status, 7)
        self.assertTrue(any('total time' in str(c) for c in mocks['info'].call_args_list))

    def test_the_report_of_the_run_is_printed_at_the_end_also_when_the_tag_filter_ends_the_run_but_not_for_login(self):
        for line, tags_apply in ((['export'], True), (SLOTS['download'][0] + ['-tags', 'a'], False), (SLOTS['download'][0] + ['-tags', 'a'], True)):
            with self.subTest(line=line, tags_apply=tags_apply), mock.patch.object(g.run_report, 'log') as log:
                self.run_main(line, tags_apply=tags_apply)
                log.assert_called_once_with()
        with mock.patch.object(g.run_report, 'log') as log:
            self.run_main(['login', 'someone', 'secret'])
            log.assert_not_called()

    def test_list_sends_the_messages_to_stderr_so_that_the_list_can_be_piped(self):
        with mock.patch.object(g.consoleHandler, 'setStream') as set_stream:
            self.run_main(['list'])
            set_stream.assert_called_once_with(g.sys.stderr)
        with mock.patch.object(g.consoleHandler, 'setStream') as set_stream:
            self.run_main(['export'])
            set_stream.assert_not_called()

    def test_usebackup_and_manifestformat_are_set_for_the_run(self):
        self.run_main(['export'])
        self.assertEqual((g.MANIFEST_FORMAT, g.MANIFEST_USE_BACKUP), ('json', False))
        self.run_main(['export', '-usebackup', '-manifestformat', 'legacy'])
        self.assertEqual((g.MANIFEST_FORMAT, g.MANIFEST_USE_BACKUP), ('legacy', True))


if __name__ == '__main__':
    unittest.main()
