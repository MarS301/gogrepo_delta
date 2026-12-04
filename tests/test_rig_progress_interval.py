"""Entry 0.5.102: the download rig shortens the progress wait of cmd_download for the scenarios it runs (and only for them)."""
import os
import sys
import unittest
import _bootstrap  # noqa: F401
import gogrepo_delta as g

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'download_rig'))
import rig  # noqa: E402


class RigProgressIntervalTests(unittest.TestCase):
    def setUp(self):
        self.seen = []                                   # the value of DOWNLOAD_PROGRESS_INTERVAL when cmd_download is called
        self.before = g.DOWNLOAD_PROGRESS_INTERVAL

    def scenario(self, name, extra=(), fail=False):
        """A scenario with an empty manifest whose cmd_download records the interval it runs with (and may fail)."""
        def build(srv, root):
            def hook(mod):
                original = mod.cmd_download

                def cmd_download(*args, **kwargs):
                    self.seen.append(mod.DOWNLOAD_PROGRESS_INTERVAL)
                    if fail:
                        raise ValueError('simulated failure')
                    return original(*args, **kwargs)
                return list(extra) + [(mod, 'cmd_download', cmd_download)]
            return dict(items=[], kwargs={}, patch=hook)
        rig.SCENARIOS[name] = build
        self.addCleanup(rig.SCENARIOS.pop, name, None)
        return name

    def test_a_scenario_runs_with_the_short_wait(self):
        rig.run(g, self.scenario('probe_default'))
        self.assertEqual(self.seen, [rig.PROGRESS_INTERVAL])
        self.assertLessEqual(rig.PROGRESS_INTERVAL, 0.05)
        self.assertGreater(rig.PROGRESS_INTERVAL, 0)

    def test_the_wait_of_the_script_is_not_changed_outside_a_run(self):
        self.assertGreaterEqual(self.before, 1)         # the default of the script, as test_config checks; the rig must not leave its value behind
        rig.run(g, self.scenario('probe_restore'))
        self.assertEqual(g.DOWNLOAD_PROGRESS_INTERVAL, self.before)

    def test_it_is_restored_also_when_the_run_fails(self):
        snapshot = rig.run(g, self.scenario('probe_failing', fail=True))
        self.assertEqual(snapshot['exc'], ('ValueError', 'simulated failure'))
        self.assertEqual(self.seen, [rig.PROGRESS_INTERVAL])
        self.assertEqual(g.DOWNLOAD_PROGRESS_INTERVAL, self.before)

    def test_a_scenario_can_ask_for_its_own_wait(self):
        rig.run(g, self.scenario('probe_override', extra=[(g, 'DOWNLOAD_PROGRESS_INTERVAL', 0.5)]))
        self.assertEqual(self.seen, [0.5])
        self.assertEqual(g.DOWNLOAD_PROGRESS_INTERVAL, self.before)

    def test_a_module_without_the_setting_is_still_run(self):
        """The rig also runs older versions of the script (python rig.py OLD NEW): they have no such setting and must not fail because of it."""
        import types
        old = types.ModuleType('old_script_without_the_setting')
        for name in dir(g):
            if not name.startswith('__') and name != 'DOWNLOAD_PROGRESS_INTERVAL':
                setattr(old, name, getattr(g, name))
        self.assertFalse(hasattr(old, 'DOWNLOAD_PROGRESS_INTERVAL'))
        self.assertIn('logs', rig.run(old, 'empty_manifest'))
        self.assertFalse(hasattr(old, 'DOWNLOAD_PROGRESS_INTERVAL'))       # created for the run, gone after it


if __name__ == '__main__':
    unittest.main()
