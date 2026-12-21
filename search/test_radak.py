"""Tests for Radak's Sefer HaShorashim in the library (search/radak.py)."""
from unittest import mock

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from search import radak as r

P = {'1': {'q': 'לְמַעַן <b>יַאֲמִינוּ</b>', 'r': ['Exodus', 4, 5], 'w': ['Exo.4.5-02'], 's': [539]},
     '2': {'q': '', 't': 'Bava Batra 22b'},
     '3': {'q': '<b>אָמְנָה</b>', 'r': ['Genesis', 20, 12], 'x': 1},
     '4': {'q': 'כַּף'}}
EN = '<1> <3>. It means trust, קרידינצא {credence}. Our Rabbis said <2>: a & b. Another sense: <4>.'


class TextTests(SimpleTestCase):
    def test_running_text(self):
        html = r.text_html(EN, P, {'Exo.4.5-02': 'they <trust>'})
        self.assertIn('<a href="/exodus/4/5/">Exodus 4:5</a> <i title="The RBT’s rendering of the word in bold">they &lt;trust&gt;</i>)', html)
        self.assertIn('</span></span>; <span class="rk-q"><span lang="he" dir="rtl"><b>אָמְנָה</b></span>', html)
        self.assertIn('>?</span>', html)
        self.assertIn('<a href="https://www.sefaria.org/Bava_Batra.22b" rel="noopener" target="_blank">Bava Batra 22b</a>', html)
        self.assertIn('<span class="mn-note" title="Translator’s note">(credence)</span>', html)
        self.assertIn('a &amp; b.', html)
        self.assertNotRegex(html, r'&lt;\d+&gt;|<\d+>')

    def test_a_new_sense_is_a_new_paragraph(self):
        self.assertEqual(len(r.paragraphs(EN)), 2)
        self.assertTrue(r.paragraphs(EN)[1].startswith('Another sense'))

    def test_markup_in_a_quotation_is_escaped(self):
        self.assertIn('&lt;script&gt;', r.piece_html({'q': '<script>'}, {}))

    def test_hebrew(self):
        html = r.hebrew_html('<1>, <2>', P)
        self.assertIn('<b>יַאֲמִינוּ</b>', html)
        self.assertIn('<small dir="ltr">(Bava Batra 22b)</small>', html)

    def test_plain_names_the_verse(self):
        self.assertTrue(r.plain(EN, P).startswith('Exodus 4:5 Genesis 20:12. It means trust'))

    def test_excerpt(self):
        self.assertEqual(r.excerpt(EN, P, 539), (EN, False))
        long = 'Filler words here. ' * 80 + EN
        text, cut = r.excerpt(long, P, 539)
        self.assertTrue(cut)
        self.assertTrue(text.startswith('… <1> <3>. It means trust'))
        self.assertTrue(text.endswith(' …'))


class PageTests(SimpleTestCase):
    def setUp(self):
        for name in ('safe_cache_get', 'safe_cache_set'):
            p = mock.patch(f'search.db_utils.{name}', return_value=None); p.start(); self.addCleanup(p.stop)

    def raw(self, **more):
        return {'n': 1, 'slug': 'אמן', 'en': EN, 'he': '<1>', 'p': P, 'notes': [], 'quotes': 2, **more}

    def test_word_page(self):
        rows = [('אמן', self.raw(), 'root:4'), ('אבל', self.raw(slug='אבל'), 'other:9')]
        with mock.patch.object(r, 'execute_query', return_value=rows), mock.patch.object(r, 'renderings', return_value={}):
            out = r.lexicon_radak('H0539')
        self.assertEqual([e['headword'] for e in out['entries']], ['אמן'])
        self.assertEqual([a['headword'] for a in out['also']], ['אבל'])
        self.assertIn('rk-q is-mine', out['entries'][0]['html'][0])
        self.assertIn('id="radak"', render_to_string('_lexicon_radak.html', {'radak': out}))

    def test_word_only_brought_in(self):
        with mock.patch.object(r, 'execute_query', return_value=[('אבל', self.raw(), 'other:1')]):
            out = r.lexicon_radak('H1')
        self.assertEqual((out['entries'], len(out['also'])), ([], 1))
        self.assertIsNone(r.lexicon_radak(None))

    def test_not_loaded(self):
        with mock.patch.object(r, 'execute_query', side_effect=Exception('no table')):
            self.assertEqual(r.letters(), [])
            self.assertIsNone(r.entry_page('אמן'))
            self.assertIsNone(r.lexicon_radak('H539'))

    def test_views(self):
        page = {'headword': 'אמן', 'gloss': 'believe; truth', 'letter': 'א', 'name': 'Alef', 'href': r.href('אמן'), 'levita': False,
                'plain': 'x', 'paras': ['<b>p</b>'], 'hebrew': 'ה', 'notes': [{'html': 'n', 'hebrew': 'ה'}], 'words': [],
                'quotes': 1, 'prev': None, 'next': None}
        with mock.patch.object(r, 'entry_page', side_effect=lambda s: page if s == 'אמן' else None):
            ok = self.client.get('/library/radak/אמן/')
            self.assertContains(ok, 'Elijah Levita’s note')
            self.assertContains(ok, 'אמן in Radak’s Book of Roots: believe')
            self.assertEqual(self.client.get('/library/radak/zzz/').status_code, 404)
            self.assertEqual(self.client.get('/library/radak/אָמן/').status_code, 301)
        idx = [{'name': 'Alef', 'letter': 'א', 'entries': [{'headword': 'אמן', 'gloss': 'believe', 'href': '/x/', 'slug': 'אמן', 'levita': False}]}]
        with mock.patch.object(r, 'letters', return_value=idx), mock.patch.object(r, 'stats', return_value={'entries': 1, 'quotes': 2}):
            self.assertContains(self.client.get('/library/radak/'), 'of 22 letters so far')
            self.assertRedirects(self.client.get('/library/radak/?q=believe'), '/x/', fetch_redirect_response=False)
            self.assertContains(self.client.get('/library/radak/?q=nothing'), 'Nothing found')
