"""Entry 0.5.108: the option groups that many commands share (-tags/-notags/-skiptags, -ids/-skipids, -os/-skipos, -lang/-skiplang) are
built by three helpers in build_parser. This pins what the helpers must keep: which commands have the groups, which options exclude each
other, what the options take, and that the tag filter says the same everywhere (except for `list`). The help of the single options is not
pinned here: it may change."""
import argparse
import contextlib
import io
import unittest

import _bootstrap  # noqa: F401
import gogrepo_delta as g

SELECTING = ('update', 'download', 'import', 'backup', 'verify')       # the commands that work on a selection of games
TAG_COMMANDS = SELECTING + ('list',)
OS_LANG_COMMANDS = ('update', 'download', 'import', 'backup', 'verify', 'list')


def commands():
    return g.build_parser()[1].choices


def option(parser, flag):
    for action in parser._actions:
        if flag in action.option_strings:
            return action
    raise AssertionError('%s has no %s' % (parser.prog, flag))


def exclusive_groups(parser):
    return [{a.option_strings[0] for a in group._group_actions} for group in parser._mutually_exclusive_groups]


def parse_error(args):
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        with unittest.TestCase().assertRaises(SystemExit) as raised:
            g.build_parser()[0].parse_args(args)
    return raised.exception.code, err.getvalue()


class GroupTests(unittest.TestCase):
    def test_every_selecting_command_has_ids_and_skipids_that_exclude_each_other(self):
        for name in SELECTING:
            with self.subTest(command=name):
                self.assertIn({'-ids', '-skipids'}, [s & {'-ids', '-skipids'} for s in exclusive_groups(commands()[name])])
                for flag in ('-ids', '-skipids'):
                    action = option(commands()[name], flag)
                    self.assertEqual((action.nargs, action.default), ('*', []))

    def test_the_deprecated_id_is_in_the_group_of_ids_where_it_exists(self):
        for name in ('download', 'verify'):
            with self.subTest(command=name):
                self.assertIn({'-ids', '-skipids', '-id'}, exclusive_groups(commands()[name]))

    def test_tags_and_notags_exclude_each_other_and_skiptags_is_free(self):
        for name in TAG_COMMANDS:
            with self.subTest(command=name):
                parser = commands()[name]
                self.assertIn({'-tags', '-notags'}, exclusive_groups(parser))
                self.assertFalse(any('-skiptags' in group for group in exclusive_groups(parser)))
                self.assertEqual((option(parser, '-tags').nargs, option(parser, '-tags').default), ('*', []))
                self.assertEqual((option(parser, '-skiptags').nargs, option(parser, '-skiptags').default), ('*', []))
                self.assertIsInstance(option(parser, '-notags'), argparse._StoreTrueAction)

    def test_the_tag_filter_says_the_same_in_the_commands_that_select_games_and_something_else_in_list(self):
        texts = {name: (option(commands()[name], '-tags').help, option(commands()[name], '-skiptags').help) for name in TAG_COMMANDS}
        self.assertEqual(len({texts[name] for name in SELECTING}), 1)
        self.assertNotEqual(texts['list'], texts['download'])
        self.assertEqual(len({option(commands()[name], '-notags').help for name in TAG_COMMANDS}), 1)

    def test_os_and_skipos_and_lang_and_skiplang_exclude_each_other(self):
        for name in OS_LANG_COMMANDS:
            with self.subTest(command=name):
                groups = exclusive_groups(commands()[name])
                self.assertIn({'-os', '-skipos'}, groups)
                self.assertIn({'-lang', '-skiplang'}, groups)
                for flag in ('-os', '-skipos', '-lang', '-skiplang'):
                    action = option(commands()[name], flag)
                    self.assertEqual((action.nargs, action.default), ('*', []))

    def test_repeating_os_or_lang_adds_up_in_update_and_download_only(self):
        extending = {name for name in OS_LANG_COMMANDS if isinstance(option(commands()[name], '-os'), argparse._ExtendAction)}
        self.assertEqual(extending, {'update', 'download'})
        extending = {name for name in OS_LANG_COMMANDS if isinstance(option(commands()[name], '-lang'), argparse._ExtendAction)}
        self.assertEqual(extending, {'update', 'download'})

    def test_two_options_of_a_group_together_are_refused(self):
        for name in SELECTING:
            for first, second in (('-ids', '-skipids'), ('-tags', '-notags'), ('-os', '-skipos'), ('-lang', '-skiplang')):
                with self.subTest(command=name, pair=first + second):
                    args = [name] + ['x'] * len([a for a in commands()[name]._actions if not a.option_strings and a.nargs is None and a.dest != 'help'])
                    args += [first] + ([] if first == '-notags' else ['a']) + [second] + ([] if second == '-notags' else ['b'])
                    code, message = parse_error(args)
                    self.assertEqual(code, 2)
                    self.assertIn('not allowed with argument', message)


if __name__ == '__main__':
    unittest.main()
