"""Tests for Menahem ben Saruq's Mahberet in the library (search/menahem.py)."""
from unittest import mock

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from search import menahem as m

SENSES = [
    {'items': [{'q': 'באש מחניכם', 'b': ['באש'], 'r': ['Amos', 4, 10], 'w': ['Amo.4.10-13'], 's': [889]},
               {'q': 'הבאישו נמקו', 'b': ['הבאישו'], 'r': ['Psalms', 38, 6], 'w': ['Psa.38.6-01'], 's': [887]}]},
    {'items': [{'q': 'תחת שערה באשה', 'b': ['באשה'], 'r': ['Job', 31, 40], 'w': ['Job.31.40-07'], 's': [890]},
               {'e': 'The meaning is thorns [other copies: weeds] {so באשים}.', 'h': 'ענין קוצים הם.'},
               {'q': 'מלה זרה', 'raw': 'חולין נח', 'x': 1}]},
]


class RenderTests(SimpleTestCase):
    def test_remark(self):
        html = m.english_html('It is like אביב & “ear” {see אב}')
        self.assertIn('<span lang="he" dir="rtl">אביב</span> &amp; “ear”', html)
        self.assertIn('<span class="mn-note" title="Translator’s note">(see <span lang="he" dir="rtl">אב</span>)</span>', html)

    def test_bold_marks_the_word_not_part_of_another(self):
        self.assertEqual(m._bold('או דודו או בו', ['או', 'או']), '<b>או</b> דודו <b>או</b> בו')
        self.assertEqual(m._bold('אור או', ['או']), 'אור <b>או</b>')

    def test_gloss(self):
        self.assertEqual(m.gloss_of(SENSES), 'thorns')
        self.assertEqual(m.gloss_of([{'items': [{'e': 'They have one meaning.'}]}, {'items': [{'e': 'It is like אז.'}]}]), '')
        self.assertEqual(m.gloss_of([{'items': [{'e': 'It is wood charred by fire.'}]},
                                     {'items': [{'e': 'Its explanation follows its context. The meaning is mist.'}]}]),
                         'wood charred by fire; mist')

    def test_build(self):
        first, second = m.build(SENSES, {'Amo.4.10-13': 'stench of'})
        self.assertEqual((first['n'], second['n']), (1, 2))
        q = first['blocks'][0]['quotes'][0]
        self.assertEqual((q['href'], q['label'], q['rbt']), ('/amos/4/10/', 'Amos 4:10', 'stench of'))
        self.assertEqual([b['kind'] for b in second['blocks']], ['quotes', 'say', 'quotes'])
        last = second['blocks'][2]['quotes'][0]
        self.assertTrue(last['heb_label'] and last['unmatched'] and last['href'] is None)
        html = render_to_string('components/menahem_senses.html', {'senses': [first, second]})
        self.assertIn('<a href="/amos/4/10/">Amos 4:10</a>', html)
        self.assertIn('<a class="sn" href="/lexicon/hebrew/h889/">H889</a>', html)

    def test_one_sense_has_no_number(self):
        self.assertIsNone(m.build(SENSES[:1], {})[0]['n'])


class WordTests(SimpleTestCase):
    def setUp(self):
        for name in ('safe_cache_get', 'safe_cache_set'):
            p = mock.patch(f'search.db_utils.{name}', return_value=None); p.start(); self.addCleanup(p.stop)

    def test_only_the_senses_the_word_stands_in(self):
        row = ('Bet', 4, 'באש', 'thorns', SENSES, 'senses:1')
        with mock.patch.object(m, 'execute_query', side_effect=[[row], [('Psa.38.6-01', 'have <i>stunk</i>', 'H0887=באש'), ('Amo.4.10-13', 'in the hand', 'H0889=באש')]]), \
                mock.patch.object(m, '_lemmas', return_value={889: 'בְּאֹשׁ'}):
            out = m.lexicon_menahem('H887')
        entry = out['entries'][0]
        self.assertEqual((entry['href'], entry['of'], len(entry['senses'])), ('/library/menahem/bet/#e4', 2, 1))
        self.assertEqual(entry['senses'][0]['n'], 1)
        self.assertEqual([b['n'] for b in entry['beside']], [889])
        self.assertEqual([q['rbt'] for q in entry['senses'][0]['blocks'][0]['quotes']], ['', 'have stunk'])   # no placeholder

    def test_not_loaded(self):
        with mock.patch.object(m, 'execute_query', side_effect=Exception('relation does not exist')):
            self.assertIsNone(m.lexicon_menahem('H887'))
            self.assertEqual(m.letters(), [])
        with mock.patch.object(m, 'execute_query', return_value=[]):
            self.assertIsNone(m.lexicon_menahem('H887'))


class FindTests(SimpleTestCase):
    IDX = [{'name': 'Alef', 'letter': 'א', 'href': '/library/menahem/alef/', 'entries': [
        {'n': 21, 'headword': 'אד', 'gloss': 'mist', 'href': '/library/menahem/alef/#e21'},
        {'n': 127, 'headword': 'ארן', 'gloss': '', 'href': '/library/menahem/alef/#e127'}]}]

    def test_find(self):
        with mock.patch.object(m, 'letters', return_value=self.IDX):
            self.assertEqual([e['n'] for e in m.find('אָרֶן')], [127])       # points and final letters do not matter
            self.assertEqual([e['n'] for e in m.find('אידם')], [])
            self.assertEqual([e['n'] for e in m.find('Mist')], [21])


class PageTests(SimpleTestCase):
    databases = {'default'}      # the site's middleware reads the cache table

    def test_404(self):
        self.assertEqual(self.client.get('/library/menahem/omega/').status_code, 404)
        with mock.patch.object(m, 'letters', return_value=[]):
            self.assertEqual(self.client.get('/library/menahem/').status_code, 404)
            self.assertEqual(self.client.get('/library/menahem/alef/').status_code, 404)

    def test_pages(self):
        with mock.patch.object(m, 'letters', return_value=FindTests.IDX), \
                mock.patch.object(m, 'stats', return_value={'entries': 2, 'quotes': 3, 'remarks': 1}):
            r = self.client.get('/library/menahem/', {'q': 'mist'})
            self.assertContains(r, 'noindex, follow')
            self.assertContains(r, '/library/menahem/alef/#e21')
            page = {'name': 'Alef', 'letter': 'א', 'href': '/library/menahem/alef/', 'prev': None, 'next': None,
                    'entries': [{'n': 4, 'headword': 'באש', 'gloss': 'thorns', 'senses': m.build(SENSES, {})}]}
            with mock.patch.object(m, 'letter_page', return_value=page):
                r = self.client.get('/library/menahem/alef/')
            self.assertContains(r, 'id="e4"')
            self.assertContains(r, 'ענין קוצים הם.')
