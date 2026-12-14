"""
Tests for the inline editor's Joseph and Aseneth and Gospel of Judas endpoints
(translate/apocrypha_editor_api.py). The database is mocked:

    python manage.py test translate.test_apocrypha_editor
"""
import json
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from translate import apocrypha_editor_api as api

VERSE = 'And <span style="color:blue;">He Adds</span> came.'
PROSE = '<h5>Scene 1</h5>\r\nHe was born within the Confessor.'


def staff(is_staff=True):
    return SimpleNamespace(is_authenticated=True, is_staff=is_staff, username='editor')


class ApocryphaEditorTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.queries = []
        self.stored = {'aseneth': VERSE, 'judas': PROSE}

        def execute_query(sql, params, fetch=None):
            self.queries.append((sql, params))
            if sql.startswith('SELECT verse, english'):
                return [(1, 'One.'), (2, self.stored['aseneth'])]
            if sql.startswith('SELECT id, english'):
                return (7, self.stored['aseneth']) if params == (1, 2) else None
            if sql.startswith('SELECT content'):
                return (self.stored['judas'],) if params == (34,) else None
            if 'joseph_aseneth' in sql:
                self.stored['aseneth'] = params[0]
            else:
                self.stored['judas'] = params[0]
            return 1

        for target, value in (('execute_query', execute_query), ('_log_update', mock.Mock()), ('cache', mock.Mock()),
                              ('_clear_storehouse_cache', mock.Mock()), ('_drop_translations', mock.Mock())):
            patcher = mock.patch.object(api, target, value)
            self.addCleanup(patcher.stop)
            setattr(self, target, patcher.start())
        patcher = mock.patch('search.views.judas_views.clear_judas_cache')
        self.addCleanup(patcher.stop)
        self.clear_judas_cache = patcher.start()

    def get(self, view, user=None, **params):
        request = self.factory.get('/x/', params)
        request.user = user or staff()
        return view(request)

    def post(self, view, payload, user=None):
        request = self.factory.post('/x/', data=json.dumps(payload), content_type='application/json')
        request.user = user or staff()
        return view(request)

    def test_loads_a_chapter_and_a_codex_page(self):
        verses = json.loads(self.get(api.aseneth_chapter, chapter='1').content)['verses']
        self.assertEqual([v['verse'] for v in verses], ['1', '2'])
        self.assertEqual(verses[1]['hash'], api._verse_hash(VERSE))
        page = json.loads(self.get(api.judas_chapter, chapter='34').content)['verses']
        self.assertEqual(page, [{'verse': '1', 'html': PROSE, 'hash': api._verse_hash(PROSE)}])
        self.assertEqual(json.loads(self.get(api.judas_chapter, chapter='99').content)['verses'], [])
        self.assertEqual(self.get(api.aseneth_chapter, chapter='x').status_code, 400)
        self.assertEqual(json.loads(self.get(api.no_interlinear, verse='1').content), {'words': []})

    def test_saves_an_aseneth_verse(self):
        html = 'And <span style="color:blue;">He Adds</span> came in.'
        response = self.post(api.aseneth_verse, {'chapter': 1, 'verse': 2, 'html': html + ' ', 'base_hash': api._verse_hash(VERSE)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)['hash'], api._verse_hash(html + ' '))
        self.assertIn(('UPDATE joseph_aseneth.aseneth SET english = %s WHERE id = %s', (html + ' ', 7)), self.queries)
        self._log_update.assert_called_once_with('Aseneth English', 'Joseph and Aseneth 1:2', html + ' ')
        self._clear_storehouse_cache.assert_called_once_with(1)
        self.cache.delete_many.assert_called_once_with(['aseneth_1_2', 'aseneth_1_None'])
        self._drop_translations.assert_called_once_with('Joseph and Aseneth', 1, 2)

    def test_saves_a_judas_page(self):
        html = '<h5>Scene 1</h5> He was born within the Confessor, edited.'
        response = self.post(api.judas_verse, {'chapter': 34, 'verse': 1, 'html': html, 'base_hash': api._verse_hash(PROSE)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.stored['judas'], html)
        self.clear_judas_cache.assert_called_once_with(34)
        self._drop_translations.assert_called_once_with('Gospel of Judas', 34, 1)
        # A codex page is one record.
        self.assertEqual(self.post(api.judas_verse, {'chapter': 34, 'verse': 2, 'html': 'x', 'base_hash': 'h'}).status_code, 400)

    def test_conflicts_unchanged_saves_and_permissions(self):
        stale = self.post(api.aseneth_verse, {'chapter': 1, 'verse': 2, 'html': 'x', 'base_hash': 'old'})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(json.loads(stale.content)['html'], VERSE)
        same = self.post(api.judas_verse, {'chapter': 34, 'verse': 1, 'html': PROSE, 'base_hash': api._verse_hash(PROSE)})
        self.assertEqual(json.loads(same.content), {'hash': api._verse_hash(PROSE), 'saved': False})
        self.assertFalse(any(sql.startswith('UPDATE') for sql, _ in self.queries))
        self.assertEqual(self.post(api.aseneth_verse, {'chapter': 9, 'verse': 9, 'html': 'x', 'base_hash': 'h'}).status_code, 404)
        self.assertEqual(self.post(api.aseneth_verse, {'chapter': 1, 'verse': 2, 'html': 'x'}).status_code, 400)
        self.assertEqual(self.post(api.aseneth_verse, {'chapter': 1, 'verse': 2}, user=staff(False)).status_code, 403)
        self.assertEqual(self.get(api.judas_chapter, user=staff(False), chapter='34').status_code, 403)
