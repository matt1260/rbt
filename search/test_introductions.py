"""The introductions of Menahem and Radak (search/introductions.py): the English as HTML, the pages, the links to them."""
import json
from unittest import mock

from django.test import SimpleTestCase

from search import introductions as intro

STORED = {'sections': [
    {'id': 's1', 'title': 'The praise of the holy tongue', 'items': [{'e': 'Our God chose it. {a note, Ps 45:2}', 'h': 'בחר אלהינו'}]},
    {'id': 's2', 'title': 'The first degree', 'h': 'המעלה הראשונה', 'items': [
        {'q': 'תודת שלמיו', 'b': ['תודת'], 'r': ['Leviticus', 7, 13], 's': [8426],
         't': 'the thank offering of his peace offerings'}]}]}


class IntroductionTests(SimpleTestCase):
    databases = {'default'}      # the site's middleware reads the cache table

    def setUp(self):
        self.client = self.client_class(REMOTE_ADDR='10.9.8.7')      # its own share of the rate limit
        for name in ('safe_cache_get', 'safe_cache_set'):
            p = mock.patch(f'search.db_utils.{name}', return_value=None); p.start(); self.addCleanup(p.stop)

    def test_a_note_and_a_reference(self):
        html = intro.english_html('*Sefer Mikhlol* {see Ps 45:2}')
        self.assertIn('<i>Sefer Mikhlol</i>', html)
        self.assertIn('<span class="mn-note" title="Translator’s note">(see <a href="/psalms/45/', html)

    def test_page(self):
        with mock.patch.object(intro, 'execute_query', return_value=(json.dumps(STORED),)):
            r = self.client.get('/library/menahem/introduction/')
            self.assertContains(r, 'href="#s2"')
            self.assertContains(r, '<b>תודת</b> שלמיו')
            self.assertContains(r, 'the thank offering of his peace offerings')
            self.assertContains(r, 'href="/leviticus/7/13/"')
            self.assertEqual(self.client.get('/library/radak/introduction/').status_code, 200)     # not taken for a root
            self.assertEqual(intro.hrefs('radak'), ['/library/radak/introduction/'])

    def test_not_loaded(self):
        for result in ({'return_value': None}, {'side_effect': Exception('relation does not exist')}):
            with mock.patch.object(intro, 'execute_query', **result):
                self.assertEqual(self.client.get('/library/menahem/introduction/').status_code, 404)
                self.assertEqual(intro.hrefs('menahem'), [])
