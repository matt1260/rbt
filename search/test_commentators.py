"""Rashi, Ibn Ezra and Radak on words (search/commentators.py): the English as HTML, the pages, the word cards."""
import json
from unittest import mock

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from search import commentators as com


class RenderingTests(SimpleTestCase):
    def test_verses_and_hebrew(self):
        html = com.english_html('"Moving," as in "it hovers (יְרַחֵף) over its young" (Deut 32:11).')
        self.assertIn('<a href="/deuteronomy/32/11/">Deut 32:11</a>', html)
        self.assertIn('<span lang="he" dir="rtl">יְרַחֵף</span>', html)
        self.assertTrue(html.startswith('“Moving,” as in “it hovers'))
        self.assertNotIn('"M', html)

    def test_references_follow_the_readers_numbering(self):
        self.assertIn('href="/exodus/22/2/"', com.english_html('(Exod 22:1)'))
        self.assertIn('href="/1-samuel/17/34/"', com.english_html('(1 Sam 17:34)'))

    def test_text_is_escaped(self):
        self.assertEqual(com.english_html('a < b & *Mikhlol*'), 'a &lt; b &amp; <i>Mikhlol</i>')
        self.assertIn('sefaria.org/Chagigah.12a', com.english_html('(Hagigah 12a)'))

    def test_a_row(self):
        # the export gives the verse in the reader's numbering; the source link keeps the Hebrew one
        row = com.entry_row({'who': 'rashi', 'id': 'rashi:Joel:4:2:1', 'hw': 'תֹּהוּ', 'ref': ['Joel', 3, 2], 'n': 1, 'i': [2], 'part': True,
                             'kinds': ['meaning'], 'en': 'x', 'he': 'א<b>'})
        self.assertEqual((row[0], row[4], row[5], row[6], row[9]), ('rashi', 'תהו', 'Joel', 'Joe.3.2', 'א&lt;b&gt;'))
        self.assertEqual(json.loads(row[10]), {'n': 1, 'i': [2], 'at': ['Joel', 3, 2], 'he_ref': '4:2', 'part': 1})

    def test_a_moved_remark_links_to_the_comment_it_stands_in(self):
        row = com.entry_row({'who': 'ibn-ezra', 'id': 'x', 'src': 'E10:14.1', 'hw': 'ילד', 'ref': ['Genesis', 10, 13], 'n': 1,
                             'i': [1], 'kinds': ['meaning'], 'en': 'x', 'he': 'א'})
        raw = json.loads(row[10])
        self.assertEqual((raw['at'], raw['he_ref']), (['Genesis', 10, 13], '10:14'))


def note(work, verse, i, n=1, book='Genesis', chapter=1, k=1):
    raw = {'n': n, 'i': i, 'at': [book, chapter, verse], 'he_ref': f'{chapter}:{verse}'}
    return (work, 'תהו', 'meaning,laaz', f'<i>{work}</i>', 'עברית', json.dumps(raw), k)


class PageTests(SimpleTestCase):
    NOTES = [note('radak-bible', 2, [2]), note('rashi', 2, [2], 2), note('rashi', 1, [0])]

    def setUp(self):
        for name in ('safe_cache_get', 'safe_cache_set'):
            p = mock.patch(f'search.db_utils.{name}', return_value=None); p.start(); self.addCleanup(p.stop)

    def db(self, sql, params=(), fetch=None):
        if 'GROUP BY 1, 2' in sql:
            return [('Genesis', 1, 3), ('Genesis', 2, 5), ('Joel', 3, 1)]
        if 'GROUP BY 1' in sql:
            return [('rashi', 1200), ('radak-bible', 34)]
        if 'e.page = %s' in sql:
            return self.NOTES[:2] if params[1] == 'Gen.1.2' else []
        if 'split_part(e.page' in sql:
            return self.NOTES
        if 'es.strongs' in sql:
            return [note('rashi', v, [2]) for v in range(1, 11)] if params[0] == 'H8414' else []
        return []

    def test_views(self):
        with mock.patch.object(com, 'execute_query', side_effect=self.db):
            index = self.client.get('/library/commentators/')
            self.assertContains(index, '1,234')
            self.assertContains(index, 'href="/library/commentators/genesis/2/"')
            page = self.client.get('/library/commentators/genesis/1/')
            self.assertContains(page, 'The words of Genesis 1')
            self.assertContains(page, '<title>Rashi and Radak on the Hebrew words of Genesis 1, in English')   # no Ibn Ezra here
            self.assertContains(page, 'what Rashi and Radak say a word means')
            self.assertContains(page, 'rel="next" href="/library/commentators/genesis/2/"')
            self.assertContains(page, 'https://www.sefaria.org/Rashi_on_Genesis.1.2')
            html = page.content.decode()
            self.assertLess(html.index('id="v1"'), html.index('id="v2"'))
            self.assertLess(html.rindex('<i>rashi</i>'), html.index('<i>radak-bible</i>'))
            for url in ('/library/commentators/genesis/3/', '/library/commentators/nowhere/1/'):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_chronicles_is_only_attributed_to_rashi(self):
        rows = [note('rashi', 2, [0], book='2 Chronicles'), note('radak-bible', 2, [1], book='2 Chronicles')]

        def db(sql, params=(), fetch=None):
            return [('2 Chronicles', 1, 2)] if 'GROUP BY 1, 2' in sql else rows
        with mock.patch.object(com, 'execute_query', side_effect=db):
            page = com.chapter_page('2 Chronicles', 1)
        self.assertEqual((page['who'], page['people']), ('Rashi (attributed) and Radak', ['David Kimhi']))
        self.assertIn('not by him', page['attribution'])
        self.assertEqual([com.not_rashi('rashi', 'Job', *v) for v in ((3, 1), (40, 20), (40, 21), (41, 1))], [False, False, True, True])
        self.assertFalse(com.not_rashi('radak-bible', '1 Chronicles', 1, 1))

    def test_the_verse(self):
        with mock.patch.object(com, 'execute_query', side_effect=self.db):
            r = self.client.get('/word/hebrew/notes/', {'slug': 'genesis', 'c': 1, 'v': 2})
            self.assertEqual([(n['who'], n['i'], n['kinds']) for n in r.json()['notes']],
                             [('Rashi', [2], ['meaning', 'French gloss']), ('Radak', [2], ['meaning', 'French gloss'])])
            self.assertIn('max-age', r['Cache-Control'])
            self.assertEqual(self.client.get('/word/hebrew/notes/', {'slug': 'genesis', 'c': 1, 'v': 9}).json(), {})
            self.assertEqual(self.client.get('/word/hebrew/notes/', {'slug': 'genesis', 'c': 'x', 'v': 9}).status_code, 404)
            self.assertEqual(self.client.get('/word/greek/notes/', {'slug': 'genesis', 'c': 1, 'v': 2}).status_code, 404)

    def test_the_lexicon(self):
        with mock.patch.object(com, 'execute_query', side_effect=self.db):
            word = com.lexicon_commentators('H8414')
            self.assertEqual((len(word['notes']), len(word['more']), word['count']), (8, 2, 10))
            self.assertIsNone(com.lexicon_commentators('H1'))
            html = render_to_string('_lexicon_commentators.html', {'commentators': word})
        self.assertIn('2 more notes', html)
        self.assertIn('href="/genesis/1/10/"', html)

    def test_sitemap(self):
        from search.sitemaps import LibraryCommentatorsSitemap
        with mock.patch.object(com, 'execute_query', side_effect=self.db):
            self.assertEqual(LibraryCommentatorsSitemap().items(),
                             ['/library/commentators/', '/library/commentators/genesis/1/', '/library/commentators/genesis/2/',
                              '/library/commentators/joel/3/'])

    def test_not_loaded(self):
        with mock.patch.object(com, 'execute_query', side_effect=Exception('no table')):
            self.assertEqual((com.chapters(), com.verse_notes('Genesis', 1, 1)), ({}, {}))
            self.assertIsNone(com.lexicon_commentators('H1'))
            self.assertEqual(self.client.get('/library/commentators/').status_code, 404)
            self.assertEqual(self.client.get('/library/commentators/genesis/1/').status_code, 404)
