"""Tests for the verse strip's numbers (search/chapter_verses.py)."""
from unittest import mock

from django.test import SimpleTestCase

from search import chapter_verses as cv

# old_testament.ot rows for Joel: (chapter column, verse column, ref)
JOEL = [('2', str(v), f'Joe.2.{v}') for v in range(1, 28)] + [('3', str(v), f'Joe.2.{v + 27}') for v in range(1, 6)] + \
       [('4', str(v), f'Joe.3.{v}') for v in range(1, 22)]


def _db(sql, params=(), fetch=None):
    book, chapter = params
    assert book == 'Jol'
    if 'split_part(ref' in sql:
        return [(ref.split('.')[2],) for _, _, ref in JOEL if ref.split('.')[1] == chapter]
    return [(verse,) for c, verse, _ in JOEL if c == chapter]


class JoelTests(SimpleTestCase):
    def setUp(self):
        store = {}
        for p in (mock.patch.object(cv, 'execute_query', side_effect=_db),
                  mock.patch.object(cv.cache, 'get', side_effect=store.get),
                  mock.patch.object(cv, 'safe_cache_set', side_effect=lambda k, v, t: store.update({k: v}))):
            p.start(); self.addCleanup(p.stop)

    def test_the_strip_follows_the_reader(self):
        strip = cv.verse_strip('Joel', '3', '10', lambda n: f'/joel/3/{n}/')
        self.assertEqual([n for n, _, _ in strip], [str(n) for n in range(1, 22)])
        self.assertEqual([href for _, href, on in strip if on], ['/joel/3/10/'])
        self.assertEqual(len(cv.verse_strip('Joel', 2, 1, str)), 32)

    def test_the_editor_keeps_the_stored_numbering(self):
        self.assertEqual(len(cv.verse_strip('Joel', '3', '1', str)), 21)       # cached apart from the editor's numbers
        self.assertEqual(len(cv.chapter_verse_numbers('Joel', '3')), 5)
        self.assertEqual(len(cv.chapter_verse_numbers('Joel', '4')), 21)
