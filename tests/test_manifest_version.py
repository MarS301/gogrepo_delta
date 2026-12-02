"""Entry 0.5.100: the envelope of a JSON manifest is checked. A format number higher than this program reads stops the program (it is not damaged,
so it is never 'recovered'); a format number or a game count that is not a number is damage. The items are not checked here."""
import json
import os
import unittest
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g
import test_manifest_recovery as recovery
from test_manifest_format import sample_items

MANIFEST, BACKUP = recovery.MANIFEST, recovery.BACKUP
GONE = object()                                   # "leave this key out"


def envelope_text(items=None, newline='\n', final_newline=True, **changes):
    """A JSON manifest like the one a Windows run writes (keys in alphabetical order, one space of indent), with the envelope changed: key=value
    sets it, key=GONE removes it. Made-up data only."""
    items = sample_items(3) if items is None else items
    data = json.loads(g.manifest_to_json(items, len(items)))
    for key, value in changes.items():
        if value is GONE:
            data.pop(key, None)
        else:
            data[key] = value
    text = json.dumps(data, indent=1, sort_keys=True)
    return text.replace('\n', newline) + ('\n' if final_newline else '')


class EnvelopeReaderTests(unittest.TestCase):
    def test_the_envelope_of_a_real_manifest_is_accepted(self):
        text = envelope_text(newline='\r\n', final_newline=False)           # what a Windows run wrote: CRLF, no newline at the end
        self.assertEqual(json.loads(text)['gogrepoc_manifest'], 1)
        self.assertEqual(g.manifest_from_json(text), sample_items(3))

    def test_a_file_without_a_format_number_is_read_as_format_1(self):
        self.assertEqual(g.manifest_from_json(envelope_text(gogrepoc_manifest=GONE)), sample_items(3))

    def test_an_empty_manifest_is_accepted(self):
        self.assertEqual(g.manifest_from_json('{"items": []}'), [])
        self.assertEqual(g.manifest_from_json(envelope_text(items=[])), [])

    def test_a_newer_format_is_refused_and_is_not_damage(self):
        for version in (g.MANIFEST_JSON_VERSION + 1, 2, 3, 10 ** 6):
            with self.subTest(version=version):
                with self.assertRaises(g.ManifestTooNew) as caught:
                    g.manifest_from_json(envelope_text(gogrepoc_manifest=version))
                self.assertEqual(caught.exception.version, version)
        self.assertFalse(issubclass(g.ManifestTooNew, g.ManifestDamaged))      # the recovery handlers must not catch it

    def test_the_format_number_is_checked_before_anything_else(self):
        for text in ('{"gogrepoc_manifest": 2}', '{"gogrepoc_manifest": 2, "items": "not a list", "games": "many"}',
                     '{"gogrepoc_manifest": 2, "entries": []}'):
            with self.subTest(text=text):
                with self.assertRaises(g.ManifestTooNew):
                    g.manifest_from_json(text)

    def test_a_format_number_that_is_not_a_whole_number_of_1_or_more_is_damage(self):
        for value in ('1', '2', 1.0, 2.5, True, False, None, [1], {}, 0, -1):
            with self.subTest(value=value):
                with self.assertRaises(g.ManifestDamaged) as caught:
                    g.manifest_from_json(envelope_text(gogrepoc_manifest=value))
                self.assertIn("'gogrepoc_manifest'", str(caught.exception))

    def test_the_game_count_must_be_a_count_but_is_not_compared_with_the_items(self):
        for value in (-1, '3', 1.5, None, True, [], {}):
            with self.subTest(value=value):
                with self.assertRaises(g.ManifestDamaged) as caught:
                    g.manifest_from_json(envelope_text(games=value))
                self.assertIn("'games'", str(caught.exception))
        for value in (0, 2, 3, 99):                        # the resume file holds one item more than its count: never compared
            with self.subTest(value=value):
                self.assertEqual(g.manifest_from_json(envelope_text(games=value)), sample_items(3))
        self.assertEqual(g.manifest_from_json(envelope_text(games=GONE)), sample_items(3))

    def test_the_items_must_still_be_a_list(self):
        for text in ('{"gogrepoc_manifest": 1, "items": "x"}', '{"gogrepoc_manifest": 1}', '{"gogrepoc_manifest": 1, "items": {"a": 1}}'):
            with self.subTest(text=text):
                with self.assertRaises(g.ManifestDamaged):
                    g.manifest_from_json(text)

    def test_text_in_the_old_format_is_still_not_json(self):
        self.assertIsNone(g.manifest_from_json("# 2 games\n[]"))

    def test_the_text_of_the_stop_names_both_formats_and_the_program_version(self):
        text = g._newer_format_text(7)
        self.assertIn('format (7;', text)
        self.assertIn('version %s' % g.__version__, text)
        self.assertIn('up to %d' % g.MANIFEST_JSON_VERSION, text)


class NewerManifestStopTests(recovery.RecoveryTests):
    """A manifest in a newer format next to a good backup: the program stops, asks nothing, changes nothing."""

    def setUp(self):
        super().setUp()
        self.addCleanup(g.run_report.reset)
        self.newer = envelope_text(items=self.new_items, gogrepoc_manifest=g.MANIFEST_JSON_VERSION + 1)
        with open(MANIFEST, 'w', encoding='utf-8', newline='') as f:
            f.write(self.newer)

    def stopped(self, **terminal):
        with self.assertLogs('gogrepoc', level='ERROR') as logs, self.terminal(**terminal) as asked:
            with self.assertRaises(SystemExit) as caught:
                g.load_manifest()
        self.assertEqual(caught.exception.code, 1)
        return '\n'.join(logs.output), asked

    def assert_nothing_changed(self):
        with open(MANIFEST, encoding='utf-8', newline='') as f:
            self.assertEqual(f.read(), self.newer)
        self.assertEqual(self.text(BACKUP), self.backup_text)
        self.assertEqual([n for n in os.listdir('.') if n not in (MANIFEST, BACKUP)], [])      # no .damaged, no .oldbackup, no temporary file

    def test_it_stops_asks_nothing_and_changes_nothing(self):
        message, asked = self.stopped()
        self.assertEqual(asked.call_count, 0)
        self.assertIn('newer format', message)
        self.assertIn('Update this program', message)
        self.assertIn('no backup copy was restored and no new manifest was started', message)
        self.assertNotIn('damaged', message)
        self.assert_nothing_changed()

    def test_the_option_usebackup_does_not_restore_the_backup_over_it(self):
        with mock.patch.object(g, 'MANIFEST_USE_BACKUP', True):
            message, asked = self.stopped()
        self.assertEqual(asked.call_count, 0)
        self.assertNotIn('using the backup copy', message)
        self.assert_nothing_changed()

    def test_a_run_that_cannot_ask_stops_without_the_instructions_to_delete_the_manifest(self):
        message, asked = self.stopped(interactive=False)
        self.assertNotIn('delete or move', message)
        self.assertNotIn('Not asking', message)
        self.assert_nothing_changed()

    def test_update_is_not_offered_a_new_manifest_either(self):
        g.run_report.command = 'update'
        message, asked = self.stopped()
        self.assertEqual(asked.call_count, 0)
        self.assertNotIn('new, empty manifest', message)
        self.assert_nothing_changed()

    def test_it_stops_also_without_a_backup(self):
        os.remove(BACKUP)
        g.run_report.command = 'update'
        message, asked = self.stopped()
        self.assertEqual(asked.call_count, 0)
        self.assertEqual(os.listdir('.'), [MANIFEST])
        with open(MANIFEST, encoding='utf-8', newline='') as f:
            self.assertEqual(f.read(), self.newer)

    def test_a_damaged_manifest_whose_backup_is_in_a_newer_format_stops_too(self):
        newer_backup = envelope_text(items=self.old_items, gogrepoc_manifest=g.MANIFEST_JSON_VERSION + 1)
        with open(BACKUP, 'w', encoding='utf-8', newline='') as f:
            f.write(newer_backup)
        self.damage_manifest('{ "items": [ broken')
        for use_backup in (False, True):
            with self.subTest(usebackup=use_backup), mock.patch.object(g, 'MANIFEST_USE_BACKUP', use_backup):
                message, asked = self.stopped()
                self.assertIn("backup copy '%s'" % BACKUP, message)
                self.assertIn('newer format', message)
                self.assertNotIn('not usable either', message)
                self.assertEqual(self.text(MANIFEST), '{ "items": [ broken')            # nothing was replaced, nothing was kept as .damaged
                self.assertEqual(self.text(BACKUP), newer_backup)
                self.assertFalse(os.path.exists(MANIFEST + '.damaged'))

    def test_a_format_number_that_is_not_a_number_is_damage_and_goes_through_the_recovery(self):
        with open(MANIFEST, 'w', encoding='utf-8', newline='') as f:
            f.write(envelope_text(items=self.new_items, gogrepoc_manifest='two'))
        items, asked = self.load()
        self.assertEqual(asked.call_count, 1)                                         # "use the backup copy instead?"
        self.assertEqual(items, self.old_items)
        self.assertTrue(os.path.exists(MANIFEST + '.damaged'))

    def test_a_manifest_of_the_current_format_still_loads(self):
        with open(MANIFEST, 'w', encoding='utf-8', newline='') as f:
            f.write(envelope_text(items=self.new_items, newline='\r\n', final_newline=False))
        items, asked = self.load()
        self.assertEqual(items, self.new_items)
        self.assertEqual(asked.call_count, 0)


class NewerResumeFileTests(recovery.RecoveryTests):
    def resume_items(self):
        return sample_items(2) + [g.AttrDict(complete=False, os_list=['windows'], lang_list=['de'], lang_fallback='en', installers='standalone')]

    def write_resume(self, **changes):
        items = self.resume_items()
        data = json.loads(g.manifest_to_json(items, len(items) - 1))               # the resume file counts its games, not its properties record
        data.update(changes)
        text = json.dumps(data, indent=1, sort_keys=True)
        with open(g.RESUME_MANIFEST_FILENAME, 'w', encoding='utf-8') as f:
            f.write(text)
        return text

    def test_a_resume_file_in_a_newer_format_stops_and_is_left_alone(self):
        text = self.write_resume(gogrepoc_manifest=g.MANIFEST_JSON_VERSION + 1)
        with self.assertLogs('gogrepoc', level='ERROR') as logs, self.assertRaises(SystemExit) as caught:
            g.load_resume_manifest()
        self.assertEqual(caught.exception.code, 1)
        message = '\n'.join(logs.output)
        self.assertIn("The resume file '%s' was written in a newer format" % g.RESUME_MANIFEST_FILENAME, message)
        self.assertIn('Nothing was changed', message)
        self.assertEqual(self.text(g.RESUME_MANIFEST_FILENAME), text)

    def test_a_resume_file_with_a_bad_format_number_is_damaged_not_newer(self):
        self.write_resume(gogrepoc_manifest='2')
        with self.assertLogs('gogrepoc', level='ERROR') as logs, self.assertRaises(SystemExit):
            g.load_resume_manifest()
        self.assertIn('is damaged', '\n'.join(logs.output))
        self.assertNotIn('newer format', '\n'.join(logs.output))

    def test_a_resume_file_of_the_current_format_loads_although_its_count_is_one_less_than_its_items(self):
        self.write_resume()
        self.assertEqual(g.load_resume_manifest(), self.resume_items())


if __name__ == '__main__':
    unittest.main()
