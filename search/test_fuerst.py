"""Tests for Fürst's Hebrew & Chaldee Lexicon in the library (search/fuerst.py)."""
import json
from unittest import mock

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from search import fuerst as f
from search.management.commands.import_library_fuerst import article_links, form_keys


class RendererTests(SimpleTestCase):
    def html(self, text, heads=None, exists=None, **kw):
        return f.Renderer(heads, exists).html(text, **kw)

    def test_verses(self):
        out = self.html('_to go_ Gen. 17, 2 6 20; 19, 3 and 2 Kings 10, 1.')
        self.assertIn('<i>to go</i>', out)
        for a in ('<a class="lib-ref" href="/genesis/17/2/">Gen. 17, 2</a>', '<a class="lib-ref" href="/genesis/17/20/">20</a>',
                  '<a class="lib-ref" href="/genesis/19/3/">19, 3</a>', '<a class="lib-ref" href="/2-kings/10/1/">2 Kings 10, 1</a>'):
            self.assertIn(a, out)

    def test_other_books_and_missing_verses_stay_plain(self):
        self.assertNotIn('<a', self.html('Herod. 1, 107'))
        self.assertNotIn('<a', self.html('1 Macc. 5, 2'))
        self.assertNotIn('<a', self.html('Gen. 99, 1; 98, 2', exists=lambda b, c, v: c < 51))

    def test_text_is_escaped_and_signs_are_marked(self):
        out = self.html('a & b <script> {a Phenician sign}')
        self.assertIn('a &amp; b &lt;script&gt;', out)
        self.assertIn('<span class="fu-sign">[a Phenician sign]</span>', out)

    def test_links_between_articles(self):
        heads = {(f.head_key('עָמַר'), 'II'): '/library/fuerst/9/#x', (f.head_key('אָמַן'), None): '/library/fuerst/5/#y'}
        self.assertIn('<a class="fu-x" href="/library/fuerst/9/#x"><span lang="he" dir="rtl">עָמַר</span> II.</a>', self.html('from עָמַר II.', heads))
        self.assertIn('href="/library/fuerst/5/#y"', self.html('see אָמַן', heads))
        self.assertNotIn('<a', self.html('the word אָמַן here', heads))
        self.assertNotIn('<a', self.html('see אָמַן', heads, self_href='/library/fuerst/5/#y'))

    def test_a_root_taken_apart_stays_on_one_line(self):
        self.assertIn('<span lang="he" dir="rtl" style="white-space:nowrap">אָ־בַר</span>', self.html('the root is אָ־בַר, as in'))
        self.assertNotIn('nowrap', self.html('the root is אָבַר, as in'))

    def test_only_a_lone_spelling_is_linked_without_its_number(self):
        def e(sid, head, hom=None):
            return {'source_id': sid, 'headword': head, 'homonym': hom, 'pages': ['7']}
        heads = article_links([e('a', 'אָמַן', 1), e('b', 'אָמַן', 2), e('c', 'אָב')])
        self.assertEqual(heads[(f.head_key('אָמַן'), 'II')], '/library/fuerst/7/#b')
        self.assertNotIn((f.head_key('אָמַן'), None), heads)
        self.assertEqual(heads[(f.head_key('אָב'), None)], '/library/fuerst/7/#c')

    def test_the_appendix_links_its_roots_and_pages(self):
        heads = {(f.head_key('אָבַד'), None): '/library/fuerst/5/#z'}
        out = f.Renderer(heads).appendix_html('Jer. 48, 8, 1 _fut. Hif._ of אָבַד. In the Lexicon page 5; pages 189.')
        self.assertIn('href="/library/fuerst/5/#z"', out)
        self.assertIn('Lexicon page <a class="fu-x" href="/library/fuerst/5/">5</a>', out)
        self.assertIn('href="/library/fuerst/190/"', f.Renderer().appendix_html('see בּוּשׁ I. In the Lexicon pages 189. 190.'))
        self.assertEqual(form_keys(['וַ־תֵּרֶב', 'אֶזֶל־']), 'ותרב תרב אזל')

    def test_scans(self):
        self.assertTrue(f.scan_url(1).endswith('fuerst_lex_0041.jpg'))


class PageTests(SimpleTestCase):
    PAGES = [(1, '1', 'א', 'אָב', 'lexicon'), (2, '2', None, None, 'lexicon'), (3, '3', 'אָבַד', 'אָבָה', 'lexicon'),
             (1497, '1497', 'וָ־אַבֶּדְךָ', 'אָבִי', 'appendix')]
    ROWS = [('H539', 'אָמַן', 2, 'x', '<i>two</i>', '["113"]', 'inside', 'P0113-01'),
            ('H539', 'אָמַן', 1, 'to fasten', 'body', ['112', '113'], 'pointed', 'P0112-09')]

    def setUp(self):
        for name in ('safe_cache_get', 'safe_cache_set'):
            p = mock.patch(f'search.db_utils.{name}', return_value=None); p.start(); self.addCleanup(p.stop)

    def db(self, sql, params=(), fetch=None):
        if 'first_head' in sql:
            return self.PAGES
        if 'SELECT chunks' in sql:
            return (json.dumps([{'id': 'P0001-01', 'headword': 'אָב', 'homonym': 'I', 'html': '<i>father</i>', 'continued': False,
                                 'strongs': [{'n': 1, 'g': 'father'}]}]),)
        if 'SELECT (SELECT count' in sql:
            return (12, 9)
        if 'cons_key <>' in sql:
            return [('P0001-01', '1', 'אב')]
        if 'es.strongs' in sql:
            return self.ROWS
        return []

    def test_a_page_with_no_new_article_is_named_by_the_one_running_on(self):
        with mock.patch.object(f, 'execute_query', side_effect=self.db):
            self.assertEqual([(p['first'], p['last']) for p in f.pages()], [('א', 'אָב'), ('אָב', 'אָב'), ('אָבַד', 'אָבָה'), ('וָ־אַבֶּדְךָ', 'אָבִי')])

    def test_views(self):
        with mock.patch.object(f, 'execute_query', side_effect=self.db):
            page = self.client.get('/library/fuerst/1/')
            self.assertContains(page, 'fuerst_lex_0041.jpg')
            self.assertContains(page, 'href="/library/fuerst/2/"')
            self.assertContains(page, '<i>father</i>')
            self.assertEqual(self.client.get('/library/fuerst/99/').status_code, 404)
            self.assertRedirects(self.client.get('/library/fuerst/0001/'), '/library/fuerst/1/', 301, fetch_redirect_response=False)
            self.assertContains(self.client.get('/library/fuerst/'), 'every page')
            self.assertRedirects(self.client.get('/library/fuerst/?q=3'), '/library/fuerst/3/', fetch_redirect_response=False)
            self.assertContains(self.client.get('/library/fuerst/?q=zzz'), 'noindex')

    def test_the_appendix(self):
        chunks = [{'title': f.APPENDIX, 'html': 'The following'}, {'letter': 'א'},
                  {'id': 'P1497-01', 'headword': 'וָ־אַבֶּדְךָ', 'homonym': None, 'html': 'Ez.', 'continued': False, 'strongs': []}]
        db = lambda sql, params=(), fetch=None: (json.dumps(chunks),) if 'SELECT chunks' in sql else self.db(sql, params, fetch)
        with mock.patch.object(f, 'execute_query', side_effect=db):
            page = self.client.get('/library/fuerst/1497/')
            for text in ('hard verb forms', '<h2>Grammatical and analytical appendix</h2>', 'fuerst_lex_1537.jpg', 'id="P1497-01"', 'class="fu-letter"'):
                self.assertContains(page, text)
            self.assertContains(self.client.get('/library/fuerst/'), 'Appendix: hard verb forms')

    def test_words(self):
        with mock.patch.object(f, 'execute_query', side_effect=self.db) as q:
            words = f.for_words(['0539', 'H539', 'x'])
            self.assertEqual(q.call_args.args[1][0], ['H539'])
            self.assertEqual([(e['homonym'], bool(e['note'])) for e in words['H539']], [('I', False), ('II', True)])
            self.assertEqual([p['href'] for p in words['H539'][0]['pages']],
                             ['/library/fuerst/112/#P0112-09', '/library/fuerst/113/#P0112-09-c'])
            r = self.client.get('/word/hebrew/fuerst/', {'n': '539,H0539'})
            self.assertEqual(list(r.json()['words']), ['539'])
            self.assertIn('max-age', r['Cache-Control'])
            self.assertEqual(self.client.get('/word/greek/fuerst/').status_code, 404)
            html = render_to_string('_lexicon_fuerst.html', {'fuerst': f.lexicon_fuerst('H539')})
        self.assertIn('id="fuerst"', html)
        self.assertIn('related entry', html)

    def test_sitemap(self):
        from search.sitemaps import LibraryFuerstSitemap
        with mock.patch.object(f, 'execute_query', side_effect=self.db):
            self.assertEqual(LibraryFuerstSitemap().items(), ['/library/fuerst/', '/library/fuerst/1/', '/library/fuerst/2/', '/library/fuerst/3/', '/library/fuerst/1497/'])

    def test_not_loaded(self):
        with mock.patch.object(f, 'execute_query', side_effect=Exception('no table')):
            self.assertEqual(f.pages(), [])
            self.assertEqual(f.for_words(['539']), {})
            self.assertIsNone(f.lexicon_fuerst('H539'))
            self.assertEqual(self.client.get('/library/fuerst/').status_code, 404)
            self.assertEqual(self.client.get('/library/fuerst/1/').status_code, 404)
            from search.sitemaps import LibraryFuerstSitemap
            self.assertEqual(LibraryFuerstSitemap().items(), [])
