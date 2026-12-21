"""The sitemap index and its files: shape, the verse URLs, and Google's 50,000-URL limit per file."""
from unittest import mock
from xml.etree import ElementTree

from django.test import SimpleTestCase

from search.sitemaps import BibleVerseSitemap

NS = '{http://www.sitemaps.org/schemas/sitemap/0.9}'


@mock.patch('search.views.sitemap_views.safe_cache_get', return_value=None)
@mock.patch('search.views.sitemap_views.safe_cache_set')
@mock.patch('search.views.sitemap_views.sitemap_languages', return_value=['es', 'fr'])
class SitemapTests(SimpleTestCase):

    def test_index_lists_the_files(self, *_):
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        root = ElementTree.fromstring(response.content)
        self.assertEqual(root.tag, NS + 'sitemapindex')
        locs = [e.text for e in root.iter(NS + 'loc')]
        self.assertEqual([loc.rsplit('/', 1)[1] for loc in locs],
                         ['sitemap-pages.xml', 'sitemap-library.xml', 'sitemap-verses-ot.xml', 'sitemap-verses-nt.xml',
                          'sitemap-words.xml', 'sitemap-verses-es.xml', 'sitemap-verses-fr.xml'])

    def test_verse_files(self, *_):
        for section, first, last, count in (('verses-ot', '/genesis/1/1/', '/malachi/4/6/', 23213),
                                            ('verses-nt', '/matthew/1/1/', '/revelation/22/21/', 7957)):
            response = self.client.get(f'/sitemap-{section}.xml')
            self.assertEqual(response.status_code, 200)
            locs = [e.text for e in ElementTree.fromstring(response.content).iter(NS + 'loc')]
            self.assertEqual(len(locs), count)
            self.assertLess(len(locs), 50000)
            self.assertTrue(locs[0].endswith(first), locs[0])
            self.assertTrue(locs[-1].endswith(last), locs[-1])
        self.assertIn(('1-timothy', 6, 10), BibleVerseSitemap('nt').items())

    def test_unknown_file_is_404(self, *_):
        self.assertEqual(self.client.get('/sitemap-nothing.xml').status_code, 404)
        self.assertEqual(self.client.get('/sitemap-verses-de.xml').status_code, 404)

    def test_translated_verses_only_where_the_language_has_text(self, *_):
        rows = [('John', 3, 16), ('1John', 1, 1), ('John', 3, 99), ('Judas', 1, 1), ('Mark', 1, 1),
                ('Genesis', 1, 1), ('John', 3, 16)]
        chapters = {('john', 3): frozenset({'es'}), ('1-john', 1): frozenset({'es'}),
                    ('genesis', 1): frozenset({'es'}), ('mark', 1): frozenset({'fr'})}
        with mock.patch('search.db_utils.execute_query', return_value=rows), \
                mock.patch('search.sitemaps.translated_chapters', return_value=chapters):
            response = self.client.get('/sitemap-verses-es.xml')
        locs = [e.text for e in ElementTree.fromstring(response.content).iter(NS + 'loc')]
        # canon order; no verse past the chapter's end, no Judas, no chapter not translated into es
        self.assertEqual([loc.split('/', 3)[3] for loc in locs],
                         ['es/genesis/1/1/', 'es/john/3/16/', 'es/1-john/1/1/'])

    def test_word_pages(self, *_):
        counts = {'greek': {'2316': 1343, '5': 3}, 'hebrew': {'430': 2600}}
        with mock.patch('search.word_occurrences.strongs_counts', side_effect=counts.get):
            response = self.client.get('/sitemap-words.xml')
        locs = [e.text for e in ElementTree.fromstring(response.content).iter(NS + 'loc')]
        self.assertEqual([loc.split('/', 3)[3] for loc in locs],
                         ['word/greek/5/', 'word/greek/2316/', 'word/hebrew/430/'])
