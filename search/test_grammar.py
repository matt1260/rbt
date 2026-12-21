"""Tests for Gesenius' Hebrew Grammar in the library (search/grammar.py)."""
from unittest import mock

from django.test import SimpleTestCase

from search import grammar

# A section as Wikisource renders it from the page transcriptions, references already swapped for markers.
RAW = """<div class="mw-parser-output"><p>⟨page 179⟩</p>
<div style="text-align: center" id="GHGpar58-heading"><span>§58. <i>The Pronominal Suffixes</i>.</span></div>
<p><a href="#GHGpar-58-a"><span class="wst-sidenote"><span class="wst-sidenote-inner"><span id="GHGpar-58-a" class="wst-anchor">
<span class="wst-serif">a</span></span></span></span></a>
<b>1.</b> The <span class="wst-ghgterm">suffixes</span> <span lang="hbo" dir="rtl" class="he_GHG">־ְכָה</span> ⟦Gn¦27¦7¦0⟧, ⟦1 K¦18¦44.46¦0⟧, ⟦Ps¦137¦6¦1⟧; see ⟪60¦e⟫.<sup id="cite_ref-1" class="reference"><a href="#cite_note-1">[1]</a></sup></p>
<p>⟨page 180⟩</p>
<p><a href="#GHGpar-58-b"><span class="wst-sidenote"><span id="GHGpar-58-b" class="wst-anchor">b</span></span></a>
Also ⟦Ex¦22¦1¦0⟧ and ⟦Sirac¦3¦4¦0⟧, <a href="https://he.wikisource.org/x" class="extiw">elsewhere</a>.</p>
<div class="reflist"><ol class="references"><li id="cite_note-1"><span class="mw-cite-backlink"><a href="#cite_ref-1">↑</a></span>
<span class="reference-text">So ⟦Dt¦32¦26¦0⟧.</span></li></ol></div></div>"""


class CleanTests(SimpleTestCase):
    def setUp(self):
        self.html, self.cites, self.pages = grammar.clean_section(RAW, '58')

    def test_markup(self):
        h = self.html
        self.assertIn('<a class="gkc-m" href="#58a" id="58a">a</a>', h)
        self.assertIn('<span dir="rtl" lang="he">־ְכָה</span>', h)
        self.assertIn('<i>suffixes</i>', h)
        self.assertNotIn('GHGpar58-heading', h)
        self.assertNotIn('he.wikisource', h)
        self.assertNotIn('⟦', h)
        self.assertIn('<a class="gkc-sec" href="/library/gkc/60/#60e">§&#8201;60<i>e</i></a>', h)
        self.assertIn('<span class="gkc-pg" id="p155"', h)

    def test_bible_links(self):
        h = self.html
        self.assertIn('<a class="gkc-ref" href="/genesis/27/7/">Gn 27:7</a>', h)
        self.assertIn('<a class="gkc-ref" href="/1-kings/18/44/">1 K 18:44, 46</a>', h)
        self.assertIn('<a class="gkc-ref" href="/psalms/137/6/">137:6</a>', h)          # hidebook
        self.assertIn('<a class="gkc-ref" href="/exodus/22/2/">Ex 22:1</a>', h)        # Hebrew 22:1 = reader 22:2
        self.assertIn('Sirac 3:4', h)                                                  # no link, not cited

    def test_cites(self):
        got = {(b, c, v, letter, page) for b, c, v, letter, _s, page in self.cites}
        self.assertEqual(got, {('Genesis', 27, 7, 'a', 155), ('1 Kings', 18, 44, 'a', 155), ('1 Kings', 18, 46, 'a', 155),
                               ('Psalms', 137, 6, 'a', 155), ('Exodus', 22, 1, 'b', 156),
                               ('Deuteronomy', 32, 26, 'a', 155)})                 # the footnote is called in 58a
        snippet = next(s for b, _c, _v, _l, s, _p in self.cites if b == 'Genesis')
        self.assertTrue(snippet.startswith('a 1. The suffixes'))
        self.assertEqual(self.pages, [155, 156])


class LinkTests(SimpleTestCase):
    def test_buhl_citations(self):
        html = 'Pual (or Qal passive Ges. § 52ᵉ); <a href="/x/">Ges. § 9</a>; Barth § 200; Ges. § 84.'
        out = grammar.link_sections(html)
        self.assertIn('<a class="lib-gkc" href="/library/gkc/52/#52e" title="Gesenius’ Hebrew Grammar § 52">Ges. § 52ᵉ</a>', out)
        self.assertIn('<a href="/x/">Ges. § 9</a>', out)                     # already a link
        self.assertIn('Barth § 200', out)
        self.assertIn('href="/library/gkc/84a/"', out)                     # § 84 is printed as 84a and 84b


class VerseTests(SimpleTestCase):
    def setUp(self):
        self.cache = {}
        mock.patch('search.db_utils.safe_cache_get', side_effect=lambda k, d=None: self.cache.get(k, d)).start()
        mock.patch('search.db_utils.safe_cache_set', side_effect=lambda k, v, t=None: self.cache.__setitem__(k, v)).start()
        self.addCleanup(mock.patch.stopall)

    def test_reader_numbering(self):
        row = [('58', 'b', 'Also Ex 22:1', '156', 'The Pronominal Suffixes')]
        with mock.patch.object(grammar, 'execute_query', return_value=row) as q:
            out = grammar.verse_cites('Exodus', 22, 2)
        self.assertIn((22, 1), q.call_args[0][1][2])            # asks for GKC's (Hebrew) verse
        self.assertEqual(out['cites'][0]['href'], '/library/gkc/58/#58b')
        self.assertTrue(out['credit'])

    def test_no_tables(self):
        with mock.patch.object(grammar, 'execute_query', side_effect=Exception('relation does not exist')):
            self.assertEqual(grammar.verse_cites('Genesis', 1, 1), {'cites': [], 'credit': ''})


class PageTests(SimpleTestCase):
    databases = {'default'}      # the site's middleware reads the cache table

    def test_unknown_section_404(self):
        with mock.patch.object(grammar, 'section', return_value=None):
            self.assertEqual(self.client.get('/library/gkc/58/').status_code, 404)
        self.assertEqual(self.client.get('/library/gkc/999/').status_code, 404)

    def test_endpoint(self):
        with mock.patch('search.grammar.verse_cites', return_value={'cites': [], 'credit': ''}) as f:
            r = self.client.get('/word/hebrew/grammar/?slug=genesis&c=27&v=7')
        self.assertEqual(r.status_code, 200)
        f.assert_called_once_with('Genesis', 27, 7)
        self.assertEqual(self.client.get('/word/greek/grammar/?slug=john&c=1&v=1').status_code, 404)
