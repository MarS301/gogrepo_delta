"""Entry 0.5.95: GOG offers some installers for several languages although the file is the same (same name, size and md5). update used to store the first one and drop the repeats without a
trace, so the other languages found nothing (depending on the order GOG lists the languages: `-lang de` found nothing when English came first, the default `fr` with the English fallback found
nothing when German came first). Now the file is stored once and the entry remembers the other languages in `other_langs`; every selection by language (download, verify, backup, import,
update, list) looks at `lang` and `other_langs`."""
import contextlib
import io
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g
import test_run_summary as trs
from test_language_fallback import FakeResponse, download, fake_fetch_file_info

EN, DE, FR, IT = g.LANG_TABLE['en'], g.LANG_TABLE['de'], g.LANG_TABLE['fr'], g.LANG_TABLE['it']


def entry(lang, name='setup.exe', os_type='windows', size=100, md5='aa', **more):
    return g.AttrDict(name=name, lang=lang, os_type=os_type, size=size, md5=md5, **more)


class MergeTests(unittest.TestCase):
    def merge(self, entries, strict=False):
        return g.deDuplicateList(g.merge_language_duplicates(entries, strict), {}, strict)

    def test_the_same_file_in_three_languages_is_stored_once_with_the_others_remembered(self):
        for order in ([EN, DE, FR], [DE, EN, FR], [FR, DE, EN]):
            with self.subTest(order=order):
                first = order[0]
                kept = self.merge([entry(lang) for lang in order])
                self.assertEqual([e.lang for e in kept], [first])
                self.assertEqual(kept[0].other_langs, order[1:])                  # in the order GOG listed them
                self.assertEqual(g.languages_of(kept[0]), tuple(order))

    def test_nothing_is_added_when_there_is_nothing_to_merge(self):
        for entries in ([entry(EN)], [entry(EN), entry(DE, name='setup_de.exe')], []):
            kept = self.merge(entries)
            self.assertEqual(len(kept), len(entries))
            for e in kept:
                self.assertNotIn('other_langs', e)

    def test_another_content_is_another_file(self):
        for second in (entry(DE, md5='bb'), entry(DE, size=101)):
            kept = self.merge([entry(EN), second])
            self.assertEqual(len(kept), 2)                                        # deDuplicateList renames the second one, as before
            self.assertTrue(all('other_langs' not in e for e in kept))
            self.assertNotEqual(kept[0].name, kept[1].name)

    def test_an_unknown_md5_counts_as_the_same_unless_the_duplicate_check_is_strict(self):
        merged = self.merge([entry(EN), entry(DE, md5=None)], strict=False)
        self.assertEqual((len(merged), merged[0].other_langs), (1, [DE]))
        strict = self.merge([entry(EN), entry(DE, md5=None)], strict=True)
        self.assertEqual(len(strict), 2)

    def test_the_same_language_twice_is_left_to_the_duplicate_check(self):
        entries = [entry(EN), entry(EN)]
        self.assertEqual(len(g.merge_language_duplicates(entries, False)), 2)         # not merged: no other language
        kept = self.merge([entry(EN), entry(EN)])
        self.assertEqual(len(kept), 1)
        self.assertNotIn('other_langs', kept[0])

    def test_a_language_is_never_listed_twice_nor_as_the_main_language(self):
        kept = self.merge([entry(EN), entry(DE), entry(DE), entry(EN), entry(FR)])
        self.assertEqual(kept[0].other_langs, [DE, FR])

    def test_the_same_file_for_another_system_is_not_merged(self):
        kept = self.merge([entry(EN, os_type='windows'), entry(DE, os_type='linux')])
        self.assertEqual(len(kept), 1)                                               # the duplicate check drops it, as before (not seen with real files)
        self.assertNotIn('other_langs', kept[0])

    def test_entries_without_a_name_a_system_or_a_language_and_movies_are_left_alone(self):
        odd = [g.AttrDict(name=None, lang=EN, os_type='windows', size=1, md5=None), g.AttrDict(name='a.pdf', size=1, md5='x'), g.AttrDict(name='a.pdf', size=1, md5='x'),
               entry(EN, name='m.mp4', os_type=g.MOVIE_OS_TYPE), entry(DE, name='m.mp4', os_type=g.MOVIE_OS_TYPE)]
        self.assertEqual(g.merge_language_duplicates(odd, False), odd)
        for e in odd:
            self.assertNotIn('other_langs', e)

    def test_merging_twice_changes_nothing(self):
        once = g.merge_language_duplicates([entry(EN), entry(DE)], False)
        twice = g.merge_language_duplicates(once, False)
        self.assertEqual(twice[0].other_langs, [DE])
        self.assertEqual(len(twice), 1)

    def test_the_merge_is_logged_with_both_languages(self):
        with self.assertLogs('gogrepoc', level='INFO') as logs:
            g.merge_language_duplicates([entry(EN), entry(DE)], False)
        self.assertEqual(len(logs.output), 1)
        for word in ('setup.exe', EN, DE, 'stored once'):
            self.assertIn(word, logs.output[0])


class LanguagesOfTests(unittest.TestCase):
    def test_the_own_language_comes_first(self):
        self.assertEqual(g.languages_of(entry(EN, other_langs=[DE, FR])), (EN, DE, FR))

    def test_entries_without_other_langs_and_plain_objects_work(self):
        self.assertEqual(g.languages_of(entry(EN)), (EN,))
        self.assertEqual(g.languages_of(entry(EN, other_langs=None)), (EN,))
        self.assertEqual(g.languages_of(SimpleNamespace(lang=DE)), (DE,))


class FilterLanguagesTests(unittest.TestCase):
    """The four cases of the report, for both orders in which GOG can list the languages."""
    def stored(self, first):
        others = [l for l in (EN, DE, FR) if l != first]
        return [entry(first, other_langs=others)]

    def test_every_language_of_the_file_finds_it_in_both_orders(self):
        for first in (EN, DE):
            for label, wanted, fallback in (('-lang de', [DE], None), ('de, English fallback', [DE], EN), ('-lang fr', [FR], None), ('fr, English fallback', [FR], EN), ('-lang en', [EN], None)):
                with self.subTest(first=first, selection=label):
                    self.assertEqual(len(g.filter_languages(self.stored(first), wanted, fallback)), 1)

    def test_a_language_the_file_does_not_serve_finds_nothing(self):
        self.assertEqual(g.filter_languages(self.stored(EN), [IT], None), [])
        self.assertEqual(len(g.filter_languages(self.stored(DE), [IT], EN)), 1)           # English is served by the German-stored file: the fallback finds it
        self.assertEqual(g.filter_languages([entry(DE)], [IT], EN), [])

    def test_the_fallback_is_per_system(self):
        windows = entry(DE, other_langs=[EN])
        linux = entry(EN, name='setup.sh', os_type='linux')
        names = lambda wanted, fallback: sorted(e.name for e in g.filter_languages([windows, linux], wanted, fallback))
        self.assertEqual(names([FR], EN), ['setup.exe', 'setup.sh'])                  # no French anywhere: English for both systems
        self.assertEqual(names([DE], EN), ['setup.exe', 'setup.sh'])                  # Windows has German; Linux has none: English
        self.assertEqual(names([EN], EN), ['setup.exe', 'setup.sh'])
        self.assertEqual(names([DE], None), ['setup.exe'])

    def test_a_system_that_is_covered_through_other_langs_gets_no_fallback_entry_as_well(self):
        covered, plain_english = entry(EN, name='a.exe', other_langs=[DE]), entry(EN, name='b.exe')
        self.assertEqual([e.name for e in g.filter_languages([covered, plain_english], [DE], EN)], ['a.exe'])
        self.assertEqual([e.name for e in g.filter_languages([plain_english, covered], [DE], EN)], ['a.exe'])
        self.assertEqual([e.name for e in g.filter_languages([plain_english], [DE], EN)], ['b.exe'])

    def test_a_movie_still_passes_every_filter(self):
        movie = entry(EN, name='m.mp4', os_type=g.MOVIE_OS_TYPE)
        self.assertEqual(g.filter_languages([movie], [DE], None), [movie])
        self.assertEqual(g.filter_languages([movie], [DE], EN), [movie])

    def test_entries_without_other_langs_choose_as_before(self):
        entries = [entry(EN, name='a_en.exe'), entry(DE, name='a_de.exe')]
        self.assertEqual([e.name for e in g.filter_languages(entries, [DE], None)], ['a_de.exe'])
        self.assertEqual([e.name for e in g.filter_languages(entries, [FR], EN)], ['a_en.exe'])
        self.assertEqual(g.filter_languages(entries, [FR], None), [])


class SharedInstallersTests(unittest.TestCase):
    """A file that is a standalone and a Galaxy installer is recognised by comparing the entries; the languages it serves are not part of that comparison."""
    def test_entries_that_differ_only_in_other_langs_are_the_same_file(self):
        self.assertTrue(g.same_file_entry(entry(EN, other_langs=[DE]), entry(EN)))
        self.assertTrue(g.same_file_entry(entry(EN), entry(EN)))
        self.assertFalse(g.same_file_entry(entry(EN), entry(DE)))
        self.assertFalse(g.same_file_entry(entry(EN), entry(EN, md5='bb')))

    def test_the_shared_entry_serves_the_languages_of_both(self):
        standalone = [entry(EN, other_langs=[DE]), entry(EN, name='only_here.exe')]
        galaxy = [entry(EN, other_langs=[FR]), entry(EN, name='only_galaxy.exe')]
        shared = g.share_equal_entries(standalone, galaxy)
        self.assertEqual([e.name for e in shared], ['setup.exe'])
        self.assertEqual(shared[0].other_langs, [DE, FR])
        self.assertIs(shared[0], standalone[0])

    def test_nothing_changes_without_other_langs(self):
        standalone, galaxy = [entry(EN), entry(EN, name='a.exe')], [entry(EN)]
        shared = g.share_equal_entries(standalone, galaxy)
        self.assertEqual(shared, [standalone[0]])
        self.assertNotIn('other_langs', shared[0])

    def test_a_language_is_not_added_twice(self):
        shared = g.share_equal_entries([entry(EN, other_langs=[DE])], [entry(EN, other_langs=[DE, FR])])
        self.assertEqual(shared[0].other_langs, [DE, FR])


def games_api():
    """Four games. game_0: ONE file in English, German and French. game_1: different files per language. game_2: the Windows file in German and English (German listed first), English-only Linux.
    game_3: the same file as standalone installer (English, German) and as Galaxy installer (English, French)."""
    detail = {
        1000: [(EN, {'windows': [download('multi.exe')]}), (DE, {'windows': [download('multi.exe')]}), (FR, {'windows': [download('multi.exe')]})],
        1001: [(EN, {'windows': [download('solo_en.exe')]}), (DE, {'windows': [download('solo_de.exe')]})],
        1002: [(DE, {'windows': [download('mix.exe')]}), (EN, {'windows': [download('mix.exe')], 'linux': [download('mix_linux.sh')]})],
        1003: [(EN, {'windows': [download('gal.exe')]}), (DE, {'windows': [download('gal.exe')]})],
    }
    galaxy = {1000: [], 1001: [], 1002: [], 1003: [(EN, {'windows': [download('gal.exe')]}), (FR, {'windows': [download('gal.exe')]})]}
    products = [dict(id=1000 + i, slug='game_%d' % i, title='Game %d' % i, category='RPG', image='//images.test/%d' % i, url='/game/game_%d' % i, rating=40, updates=0) for i in range(4)]

    def request(session, url, args=None, **kwargs):
        if '/gameDetails/' in url:
            game_id = int(url.rsplit('/', 1)[1].split('.')[0])
            return FakeResponse(dict(backgroundImage='', cdKey='', forumLink='', changelog='', releaseTimestamp=1500000000, messages=[], downloads=detail[game_id], galaxyDownloads=galaxy[game_id],
                                     extras=[], dlcs=[]))
        return FakeResponse(dict(products=products, totalPages=1))
    return request


class EndToEndTests(unittest.TestCase):
    """A real `update` run (everything kept, the default since 0.5.94) and what the manifest then gives to each way of choosing a language."""
    def setUp(self):
        self.cwd, self.dir = os.getcwd(), tempfile.mkdtemp()
        os.chdir(self.dir)
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.addCleanup(os.chdir, self.cwd)

    def update(self, *flags):
        args = g.process_argv(['gogrepo_delta.py', 'update', '-nolog'] + list(flags))
        with mock.patch.object(g, 'request', games_api()), mock.patch.object(g, 'makeGOGSession', lambda: SimpleNamespace(token={})), \
                mock.patch.object(g, 'fetch_file_info', fake_fetch_file_info), contextlib.redirect_stdout(io.StringIO()):
            g.main(args)
        return dict((game.title, game) for game in g.load_manifest())

    KINDS = ('downloads', 'galaxyDownloads', 'sharedDownloads')

    def stored(self, games):
        return dict((title, sorted((kind[:-9] or 'standalone', d.name, d.os_type, d.lang, tuple(d.get('other_langs') or ())) for kind in self.KINDS for d in game.get(kind) or []))
                    for title, game in games.items())

    def installers(self, game):
        return [d for kind in self.KINDS for d in game.get(kind) or []]

    def test_the_manifest_stores_the_file_once_with_the_languages_it_serves(self):
        self.assertEqual(self.stored(self.update()), {
            'game_0': [('standalone', 'multi.exe', 'windows', EN, (DE, FR))],
            'game_1': [('standalone', 'solo_de.exe', 'windows', DE, ()), ('standalone', 'solo_en.exe', 'windows', EN, ())],
            'game_2': [('standalone', 'mix.exe', 'windows', DE, (EN,)), ('standalone', 'mix_linux.sh', 'linux', EN, ())],
            'game_3': [('shared', 'gal.exe', 'windows', EN, (DE, FR))]})            # standalone and Galaxy are one file: shared, serving the languages of both

    def test_every_way_of_choosing_a_language_finds_a_download_for_every_game_that_has_one(self):
        games = self.update()

        def chosen(wanted, fallback):
            return dict((title, sorted(e.name for e in g.filter_languages(self.installers(game), wanted, fallback))) for title, game in games.items())
        self.assertEqual(chosen([DE], None), {'game_0': ['multi.exe'], 'game_1': ['solo_de.exe'], 'game_2': ['mix.exe'], 'game_3': ['gal.exe']})
        self.assertEqual(chosen([FR], None), {'game_0': ['multi.exe'], 'game_1': [], 'game_2': [], 'game_3': ['gal.exe']})
        self.assertEqual(chosen([DE], EN), {'game_0': ['multi.exe'], 'game_1': ['solo_de.exe'], 'game_2': ['mix.exe', 'mix_linux.sh'], 'game_3': ['gal.exe']})
        self.assertEqual(chosen([FR], EN), {'game_0': ['multi.exe'], 'game_1': ['solo_en.exe'], 'game_2': ['mix.exe', 'mix_linux.sh'], 'game_3': ['gal.exe']})   # was: nothing for game_2

    def test_with_both_installer_kinds_the_shared_file_is_listed_once_with_the_languages_of_both(self):
        with self.assertLogs('gogrepoc', level='INFO') as logs:
            games = self.update('-installers', 'both')
        self.assertEqual([m for m in logs.output if 'gal.exe' in m and 'skipping adding' in m], [])       # recognised as one file, not dropped later as a duplicate
        stored = self.stored(games)['game_3']
        self.assertEqual(stored, [('shared', 'gal.exe', 'windows', EN, (DE, FR))])            # not also as a Galaxy entry of its own (it differs only in other_langs)
        self.assertEqual((games['game_3'].downloads, games['game_3'].galaxyDownloads), ([], []))

    def test_a_second_full_update_gives_the_same_manifest(self):
        first = self.stored(self.update())
        self.assertEqual(self.stored(self.update('-full')), first)

    def test_a_narrow_update_stores_what_it_stored_before(self):
        self.assertEqual(self.stored(self.update('-os', 'windows', '-lang', 'de')), {
            'game_0': [('standalone', 'multi.exe', 'windows', DE, ())], 'game_1': [('standalone', 'solo_de.exe', 'windows', DE, ())], 'game_2': [('standalone', 'mix.exe', 'windows', DE, ())],
            'game_3': [('standalone', 'gal.exe', 'windows', DE, ())]})                  # the Galaxy installer has no German: nothing is shared


class ListTests(trs.TempDirTests):
    def row(self, *args):
        """The columns of the one row that `list` prints for the game (None if it prints no row)."""
        g.save_manifest([g.AttrDict(id=1, title='alpha', folder_name='alpha', long_title='alpha', genre='', store_url='/g', rating=0, release_timestamp=0, changelog='',
                                    has_updates=False, serial='', bg_url='', image_url='', downloads=[entry(EN, other_langs=[DE, FR])], galaxyDownloads=[], sharedDownloads=[], extras=[])])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            g.cmd_list([], *args)
        lines = out.getvalue().splitlines()
        return lines[1].split() if len(lines) > 1 else None

    def test_the_language_column_shows_every_language_of_the_file(self):
        self.assertEqual(self.row([], [], [], []), ['1', 'alpha', 'alpha', 'game', 'win', 'de,en,fr', '1', '100B'])

    def test_a_language_filter_finds_the_game_through_a_merged_language_and_shows_only_that_one(self):
        self.assertEqual(self.row([], [], ['de'], [])[5], 'de')
        self.assertEqual(self.row([], [], ['fr', 'en'], [])[5], 'en,fr')
        self.assertIsNone(self.row([], [], ['it'], []))

    def test_skipping_a_language_leaves_the_others_and_skipping_all_hides_the_game(self):
        self.assertEqual(self.row([], [], [], ['en'])[5], 'de,fr')
        self.assertIsNone(self.row([], [], [], ['en', 'de', 'fr']))


if __name__ == '__main__':
    unittest.main()
