"""D3 (the cut of the three installer lists to the operating systems and languages asked for, written out in _item_download_lists, cmd_backup and the
file selection of verify): what the three places give for a game with standalone, Galaxy and shared installers in several systems and languages.
The tests of the language fallback used games without Galaxy and shared installers, so those two lists were not looked at for backup and verify."""
import hashlib
import os
import shutil
import tempfile
import unittest

import _bootstrap  # noqa: F401
import gogrepo_delta as g

EN, DE = g.LANG_TABLE['en'], g.LANG_TABLE['de']
SPEC = dict(downloads=[('d_win_en', EN, 'windows'), ('d_win_de', DE, 'windows'), ('d_lin_en', EN, 'linux')],
            galaxyDownloads=[('g_win_en', EN, 'windows'), ('g_mac_de', DE, 'mac')],
            sharedDownloads=[('s_lin_de', DE, 'linux'), ('s_win_en', EN, 'windows')])
CONTENTS = {name: (name * 50).encode()[:300] for lists in SPEC.values() for name, _, _ in lists}
CONTENTS['x_extra'] = b'extra'


def full_entry(name, lang, os_type):
    data = CONTENTS[name]
    return g.AttrDict(name=name, desc=name, lang=lang, os_type=os_type, size=len(data), md5=hashlib.md5(data).hexdigest(), href='http://x/' + name, version='1',
                      updated='2020', old_updated='2020', prev_verified=False, force_change=False, unreleased=False, md5_exempt=False, old_name=None,
                      gog_data=g.AttrDict())


def new_game():
    game = g.AttrDict(id=1, title='alpha', folder_name='alpha', long_title='alpha', genre='', store_url='/g', rating=0, release_timestamp=0, changelog='',
                      has_updates=False, serial='', bg_url='', image_url='', extras=[full_entry('x_extra', 'English', 'extra')])
    for key, files in SPEC.items():
        game[key] = [full_entry(*f) for f in files]
    return game


def names(entries):
    return [e.name for e in entries]


# (os_list, lang_list, lang_fallback): (downloads, galaxyDownloads, sharedDownloads)
CASES = {
    (('windows',), ('en',), None): (['d_win_en'], ['g_win_en'], ['s_win_en']),
    (('windows', 'linux'), ('de',), None): (['d_win_de'], [], ['s_lin_de']),
    (('windows', 'linux'), ('de',), 'en'): (['d_win_de', 'd_lin_en'], ['g_win_en'], ['s_lin_de', 's_win_en']),
    (('mac',), ('en',), None): ([], [], []),
    (('mac',), ('de',), None): ([], ['g_mac_de'], []),
    (('windows', 'linux', 'mac'), ('en', 'de'), None): (['d_win_en', 'd_win_de', 'd_lin_en'], ['g_win_en', 'g_mac_de'], ['s_lin_de', 's_win_en']),
}


class SelectionTests(unittest.TestCase):
    """_item_download_lists (download) and _files_to_verify (verify) give the same for the same game."""
    def lists(self, how, game, skips=(False, False, False, False), key=(('windows',), ('en',), None)):
        os_list, lang_list, fallback = key
        skipextras, skipstandalone, skipgalaxy, skipshared = skips
        if how == 'download':
            return g._item_download_lists(game, skipextras, skipstandalone, skipgalaxy, skipshared, list(os_list), list(lang_list), fallback)
        return g._files_to_verify(game, skipextras, skipstandalone, skipgalaxy, skipshared, list(os_list), list(lang_list), fallback)

    def test_every_list_is_cut_to_the_systems_and_languages_asked_for(self):
        for how in ('download', 'verify'):
            for key, (downloads, galaxy, shared) in CASES.items():
                with self.subTest(how=how, key=key):
                    got = self.lists(how, new_game(), key=key)
                    self.assertEqual((names(got[0]), names(got[1]), names(got[2])), (downloads, galaxy, shared))
                    self.assertEqual(names(got[3]), ['x_extra'])                    # the extras are not cut by system or language

    def test_the_skip_flags_empty_their_own_list_only(self):
        key = (('windows', 'linux', 'mac'), ('en', 'de'), None)
        full = CASES[key]
        for how in ('download', 'verify'):
            for position, skips in enumerate(((True, False, False, False), (False, True, False, False), (False, False, True, False), (False, False, False, True))):
                with self.subTest(how=how, skips=skips):
                    got = self.lists(how, new_game(), skips, key)
                    expected = {0: (full[0], full[1], full[2], []), 1: ([], full[1], full[2], ['x_extra']), 2: (full[0], [], full[2], ['x_extra']), 3: (full[0], full[1], [], ['x_extra'])}[position]
                    self.assertEqual(tuple(names(x) for x in got), expected)

    def test_the_game_itself_is_not_changed(self):
        for how in ('download', 'verify'):
            with self.subTest(how=how):
                game = new_game()
                self.lists(how, game, key=(('mac',), ('de',), None))
                self.assertEqual([names(game[k]) for k in SPEC], [[n for n, _, _ in SPEC[k]] for k in SPEC])


class BackupTests(unittest.TestCase):
    """cmd_backup copies the files of the three lists that are chosen, and only those."""
    def setUp(self):
        self.cwd = os.getcwd()
        self.root = tempfile.mkdtemp()
        os.chdir(self.root)
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.addCleanup(os.chdir, self.cwd)
        self.src, self.dest = os.path.join(self.root, 'src'), os.path.join(self.root, 'dest')
        os.makedirs(os.path.join(self.src, 'alpha'))
        for name, data in CONTENTS.items():
            with open(os.path.join(self.src, 'alpha', name), 'wb') as f:
                f.write(data)
        g.save_manifest([new_game()])

    def copied(self):
        return sorted(f for _, _, files in os.walk(self.dest) for f in files)

    def test_the_files_of_all_three_lists_that_are_chosen_are_copied(self):
        for key, (downloads, galaxy, shared) in CASES.items():
            with self.subTest(key=key):
                shutil.rmtree(self.dest, ignore_errors=True)
                g.cmd_backup(self.src, self.dest, True, list(key[0]), list(key[1]), [], [], False, False, False, lang_fallback=key[2])
                self.assertEqual(self.copied(), sorted(downloads + galaxy + shared))

    def test_the_skip_flags_of_backup_leave_their_list_out(self):
        key = (('windows', 'linux', 'mac'), ('en', 'de'), None)
        downloads, galaxy, shared = CASES[key]
        for skips, expected in (((True, False, False), galaxy + shared), ((False, True, False), downloads + shared), ((False, False, True), downloads + galaxy)):
            with self.subTest(skips=skips):
                shutil.rmtree(self.dest, ignore_errors=True)
                g.cmd_backup(self.src, self.dest, True, list(key[0]), list(key[1]), [], [], skips[1], skips[0], skips[2])
                self.assertEqual(self.copied(), sorted(expected))


if __name__ == '__main__':
    unittest.main()
