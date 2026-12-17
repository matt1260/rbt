"""The sitemap index and its files: shape, the verse URLs, and Google's 50,000-URL limit per file."""
from unittest import mock
from xml.etree import ElementTree

from django.test import SimpleTestCase

from search.sitemaps import BibleVerseSitemap

NS = '{http://www.sitemaps.org/schemas/sitemap/0.9}'


@mock.patch('search.views.sitemap_views.safe_cache_get', return_value=None)
@mock.patch('search.views.sitemap_views.safe_cache_set')
class SitemapTests(SimpleTestCase):

    def test_index_lists_the_files(self, *_):
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        root = ElementTree.fromstring(response.content)
        self.assertEqual(root.tag, NS + 'sitemapindex')
        locs = [e.text for e in root.iter(NS + 'loc')]
        self.assertEqual([loc.rsplit('/', 1)[1] for loc in locs],
                         ['sitemap-pages.xml', 'sitemap-verses-ot.xml', 'sitemap-verses-nt.xml'])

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
