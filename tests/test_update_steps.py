"""Steps of cmd_update that no test ran when they were taken out of it (0.5.112): what -ids does to games that are in the manifest but no longer in the product
list of the account, the message of an update that finds nothing, and how what GOG sends about a game is put into its entry (the serial code that is encoded in
UTF-16, an empty cover, -nochangelogs, and a key of the details that is already there with another value)."""
import unittest
from types import SimpleNamespace
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g


def games():
    return [g.AttrDict(id=1, title='alpha'), g.AttrDict(id=2, title='beta'), g.AttrDict(id=3, title='gamma')]


def settings(**kw):
    return SimpleNamespace(**dict(dict(updateonly=False, skipknown=False, partial=False, noChangeLogs=False), **kw))


class AskedForGamesThatLeftTheShelfTests(unittest.TestCase):
    def remove(self, ids, **kw):
        db = games()
        with mock.patch.object(g, 'warn') as warn, mock.patch.object(g, 'save_manifest') as save:
            g._remove_asked_for_games_that_left_the_shelf(ids, [1, 2, 3], ['alpha', 'beta', 'gamma'], db, settings(**kw))
        return [game.title for game in db], [c.args[0] for c in warn.call_args_list], save

    def test_a_game_named_by_id_or_by_title_is_removed_with_a_warning_and_the_manifest_is_saved_once(self):
        titles, warnings, save = self.remove(['2', 'alpha'])
        self.assertEqual(titles, ['gamma'])
        self.assertEqual(warnings, [' id(s) from {2, alpha} were in your manifest but not in your product data ', 'Removing id "2" from manifest', 'Removing id "alpha" from manifest'])
        save.assert_called_once()

    def test_what_is_not_in_the_manifest_is_left_alone(self):
        titles, warnings, save = self.remove(['99', 'delta'])
        self.assertEqual((titles, warnings), (['alpha', 'beta', 'gamma'], []))
        save.assert_not_called()

    def test_without_ids_and_with_updateonly_or_skipknown_nothing_is_removed(self):
        for ids, kw in (([], {}), (['2'], dict(updateonly=True)), (['2'], dict(skipknown=True))):
            with self.subTest(ids=ids, kw=kw):
                titles, warnings, save = self.remove(ids, **kw)
                self.assertEqual((titles, warnings), (['alpha', 'beta', 'gamma'], []))
                save.assert_not_called()


class NothingToDoTests(unittest.TestCase):
    def messages(self, ids_original=(), **kw):
        with mock.patch.object(g, 'warn') as warn:
            g._say_that_there_is_nothing_to_do(settings(**kw), list(ids_original))
        return [c.args[0] for c in warn.call_args_list]

    def test_the_message_says_what_kind_of_update_found_nothing(self):
        self.assertEqual(self.messages(), ['nothing to do'])
        self.assertEqual(self.messages(partial=True), ['no new game or updates found.'])
        self.assertEqual(self.messages(updateonly=True), ['no new game updates found.'])
        self.assertEqual(self.messages(skipknown=True), ['no new games found.'])

    def test_the_ids_that_were_asked_for_are_named(self):
        self.assertEqual(self.messages(['5', 'alpha']), ['nothing to do', 'with id(s) from {5, alpha}'])


def details(**kw):
    data = dict(backgroundImage='http://images/x.jpg', cdKey='ABC-123', forumLink='http://forum/x', changelog='<p>news</p>', releaseTimestamp=1500000000,
                messages=['hello'], downloads=[], extras=[], galaxyDownloads=[], dlcs=[])
    data.update(kw)
    return data


def new_game(**kw):
    return g.AttrDict(**dict(dict(id=5, title='Game', long_title='Game', gog_data=g.AttrDict()), **kw))


class FillGameFromDetailsTests(unittest.TestCase):
    def fill(self, item, data, **kw):
        with mock.patch.object(g, 'warn') as warn, mock.patch.object(g, 'debug'):
            g._fill_game_from_details(item, data, settings(**kw))
        return [c.args[0] for c in warn.call_args_list]

    def test_the_cover_the_serial_the_forum_the_changelog_and_the_messages_are_put_into_the_game(self):
        item = new_game()
        self.fill(item, details())
        self.assertEqual((item.bg_url, dict(item.bg_urls), item.serial, dict(item.serials), item.used_titles), ('http://images/x.jpg', {'Game': 'http://images/x.jpg'}, 'ABC-123', {'Game': 'ABC-123'}, ['Game']))
        self.assertEqual((item.forum_url, item.changelog, item.changelog_end, item.release_timestamp, item.gog_messages), ('http://forum/x', '<p>news</p>', None, 1500000000, ['hello']))
        self.assertEqual((item.downloads, item.galaxyDownloads, item.sharedDownloads, item.extras, dict(item.detailed_gog_data)), ([], [], [], [], {}))
        self.assertEqual(item['cdKey'], 'ABC-123')                                  # every other key of the details is in the game, too

    def test_no_cover_and_no_serial_leave_the_dictionaries_empty(self):
        item = new_game()
        self.fill(item, details(backgroundImage='', cdKey=''))
        self.assertEqual((dict(item.bg_urls), dict(item.serials), item.serial), ({}, {}, ''))

    def test_nochangelogs_empties_the_changelog_in_the_game_and_in_the_details(self):
        item, data = new_game(), details()
        self.fill(item, data, noChangeLogs=True)
        self.assertEqual((item.changelog, data['changelog']), ('', ''))

    def test_a_serial_that_is_encoded_in_utf16_is_decoded(self):
        item = new_game()
        self.assertEqual(self.fill(item, details(cdKey='A\x00B\x00C\x00D\x00')), [])
        self.assertEqual((item.serial, dict(item.serials)), ('ABCD', {'Game': 'ABCD'}))
        item = new_game()
        self.fill(item, details(cdKey='A\x00B\x00C'))                                 # an odd length gets the missing zero
        self.assertEqual(item.serial, 'ABC')

    def test_a_serial_that_cannot_be_decoded_is_kept_as_it_is_with_a_warning(self):
        item = new_game()
        self.assertEqual(self.fill(item, details(cdKey='\x01\x00')), ['Game serial code is unprintable, storing raw'])      # decoded it is a control character
        self.assertEqual(item.serial, '\x01\x00')

    def test_a_key_that_the_game_already_has_with_another_value_goes_to_the_secondary_data(self):
        item = new_game(messages=['old'])
        self.fill(item, details(messages=['new']))
        self.assertEqual((item.messages, dict(item.gog_data), dict(item.detailed_gog_data)), (['old'], {'messages': ['new']}, {}))

    def test_and_when_that_is_taken_too_to_the_tertiary_data(self):
        item = new_game(messages=['old'], gog_data=g.AttrDict(messages=['older']))
        self.fill(item, details(messages=['new']))
        self.assertEqual((dict(item.gog_data), dict(item.detailed_gog_data)), ({'messages': ['older']}, {'messages': ['new']}))

    def test_the_downloads_the_extras_and_the_dlcs_are_not_copied_as_keys(self):
        item = new_game()
        self.fill(item, details(downloads=[('English', {})], dlcs=[{'x': 1}]))
        self.assertNotIn('dlcs', item)
        self.assertEqual(item.downloads, [])


if __name__ == '__main__':
    unittest.main()
