"""Entry 0.5.105 (guard): an update that reads more than one page of the account's product list. Every other fake API of the tests serves one page
(totalPages=1), so the progress line of page 2 and later, which reads the page count of the page before it, was never run. A fake GOG account API
(patched `request`) serves three pages; no network is needed."""
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import _bootstrap  # noqa: F401
import gogrepo_delta as g
from test_update_saves import FakeResponse

PAGES = 3


def product(number):
    return dict(id=1000 + number, slug='game_%03d' % number, title='Game %d' % number, category='RPG', image='//images.test/%d' % number,
                url='/game/game_%03d' % number, rating=40, updates=0)


def request(session, url, args=None, **kwargs):
    if '/gameDetails/' in url:
        return FakeResponse(dict(backgroundImage='', cdKey='', forumLink='', changelog='', releaseTimestamp=1500000000, messages=[],
                                 downloads=[], galaxyDownloads=[], extras=[], dlcs=[]))
    page = int(args['page'])
    return FakeResponse(dict(products=[product(page)], totalPages=PAGES))      # one game per page


class MultiPageUpdateTests(unittest.TestCase):
    def setUp(self):
        self.cwd = os.getcwd()
        self.dir = tempfile.mkdtemp()
        os.chdir(self.dir)

    def tearDown(self):
        os.chdir(self.cwd)
        shutil.rmtree(self.dir, ignore_errors=True)

    def update(self):
        with mock.patch.object(g, 'request', request), mock.patch.object(g, 'makeGOGSession', lambda: SimpleNamespace(token={})), \
                mock.patch.object(g, 'info') as info:
            g.cmd_update(['windows'], ['en'], True, True, True, [], [], False, 'both', 'resume', False, False, False, False, False, False, False)
        return [call.args[0] for call in info.call_args_list if call.args]

    def test_every_page_is_read_and_the_progress_lines_name_the_page_count(self):
        messages = self.update()
        self.assertEqual(sorted(game.title for game in g.load_manifest()), ['game_001', 'game_002', 'game_003'])
        pages = [m for m in messages if 'product data (page' in m]
        self.assertEqual(pages, ['fetching game product data (page 1)...', 'fetching game product data (page 2 / 3)...',
                                 'fetching game product data (page 3 / 3)...'])


if __name__ == '__main__':
    unittest.main()
