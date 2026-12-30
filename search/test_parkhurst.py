"""Tests for Parkhurst's Hebrew and English Lexicon, without Points, in the library (search/parkhurst.py)."""
import json
from unittest import mock

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from search import parkhurst as pk

A, M, Z, TURN, SPLIT = '\ue010', '\ue011', '\ue012', pk.TURN, pk.SPLIT


class RendererTests(SimpleTestCase):
    def html(self, text, notes=None, hrefs=None):
        return pk.Renderer(hrefs).inline(text, 7, notes)

    def test_links(self):
        out = self.html(f'occ. {A}/job/32/19/{M}Job xxxii. 19{Z}; see under {A}@K002-01{M}אבה{Z} and {A}@K999-01{M}אבב{Z}',
                        hrefs={'K002-01': '/library/parkhurst/2/#K002-01'})
        self.assertIn('<a class="lib-ref" href="/job/32/19/">Job xxxii. 19</a>', out)
        self.assertIn('<a class="pk-x" href="/library/parkhurst/2/#K002-01"><span lang="he" dir="rtl">אבה</span></a>', out)
        self.assertEqual(out.count('<a'), 2)                      # an entry that is not there stays plain
        self.assertEqual(out.count('</a>'), 2)

    def test_italics_misprints_and_doubts(self):
        out = self.html('*a & b* <x> {*Boehart*>*Bochart*} {?word} {סלך>סלד}')
        self.assertIn('<i>a &amp; b</i> &lt;x&gt;', out)
        self.assertIn('title="Misprint set right; the page has “Boehart”"><i>Bochart</i></span>', out)
        self.assertIn('title="Uncertain reading">word</span>', out)
        self.assertNotIn('*', out)

    def test_footnote_marks(self):
        out = self.html('*Maundrell* [*], who [†] says', {'*': ('K001-01-n1', '*')})
        self.assertIn('<i>Maundrell</i><sup class="pk-fn"><a href="#K001-01-n1">*</a></sup>,', out)
        self.assertIn('<sup class="pk-fn">†</sup>', out)

    def test_what_is_left_out_opens_the_scan(self):
        out = pk.Renderer().block({'t': 'cut', 'text': 'the serpent as a type'}, 734)
        self.assertIn('Doctrine left out here: the serpent as a type.', out)
        self.assertIn(pk.scan_url(734), out)
        self.assertIn(pk.scan_url(7), self.html('so far […]'))
        blocks = [{'t': 'para', 'text': '[…]'}, {'t': 'cut', 'text': 'x'}, {'t': 'para', 'text': 'y […]'}]
        self.assertEqual([b['text'] for b in pk.shown(blocks)], ['x', 'y […]'])

    def test_page_turns(self):
        self.assertEqual(pk.pieces(f'*a tra{SPLIT}dition* of{TURN}old [*] *men*'), ['*a tra-*', '*dition* of', 'old [*] *men*'])
        self.assertEqual(self.html(f'tra{SPLIT}dition of{TURN}old'), 'tradition of old')

    def test_an_entry_over_two_pages(self):
        e = {'source_id': 'K001-01', 'headword': 'אב', 'pages': [1, 2], 'notes': [{'mark': '*', 'page': 2, 'pages': [2], 'text': 'Journey / March'}],
             'blocks': [{'t': 'sense', 'n': 'I', 'printed': 'II', 'text': f'one{TURN}two [*].', 'at': [[1, 0], [2, 0]]},
                        {'t': 'verse', 'text': 'a / b', 'at': [[2, 1]]}, {'t': 'der', 'text': 'Lat. *Obba*', 'at': [[2, 2]]}]}
        r = pk.Renderer()
        first, = pk.page_chunks([{'entry': 'K001-01', 'cont': False}], {'K001-01': e}, 1, r)
        letter, second = pk.page_chunks([{'title': 'ב'}, {'entry': 'K001-01', 'cont': True}], {'K001-01': e}, 2, r)
        self.assertEqual(letter, {'letter': 'ב'})
        self.assertIn('title="Printed II.">I.</b>one</p>', first['html'])
        self.assertNotIn('two', first['html'])
        self.assertEqual((second['id'], second['from']), ('K001-01-c', '/library/parkhurst/1/#K001-01'))
        self.assertTrue(second['html'].startswith('<p class="pk-p">two<sup'))
        self.assertIn('id="K001-01-n1"><sup>*</sup> Journey<br>March', second['html'])
        whole = r.entry(e)
        self.assertIn('one two<sup class="pk-fn"><a href="#wK001-01-n1">1</a></sup>.', whole)
        self.assertIn('<blockquote class="pk-v">a<br>b</blockquote>', whole)
        self.assertIn('>Der.</b>Lat. <i>Obba</i>', whole)

    def test_the_other_lexicons(self):
        out = pk.link_others([('fuerst', 'אָב', None, '1', 'P0001-02', '1'), ('gesenius-buhl', 'אֵב*', 2, '3', 'x', '1'),
                              ('klein', 'אָב', None, None, 'U1', '1'), ('klein', 'אבב', None, None, 'U2', None)])
        self.assertEqual([o['name'] for o in out], ['Gesenius–Buhl', 'Klein', 'Fürst'])
        self.assertEqual(out[0]['items'], [{'word': 'אֵב', 'hom': 'II', 'href': '/library/gesenius-buhl/3/#x'}])
        self.assertEqual([i['href'] for i in out[1]['items']], ['/lexicon/hebrew/h1/#klein'])


class PageTests(SimpleTestCase):
    def setUp(self):
        self.client.defaults['REMOTE_ADDR'] = '10.18.23.1'
        for name in ('safe_cache_get', 'safe_cache_set'):
            p = mock.patch(f'search.db_utils.{name}', return_value=None)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(pk, 'execute_query', side_effect=self.db)
        p.start()
        self.addCleanup(p.stop)

    def db(self, sql, params=(), fetch=None):
        if 'first_head' in sql:
            return [('1', 'אב', 'אב'), ('2', None, None), ('3', 'ב', 'באר')]
        if 'SELECT chunks' in sql:
            return (json.dumps([{'letter': 'א'}, {'id': 'K001-01', 'headword': 'אב', 'continued': False, 'html': '<p>To swell</p>',
                                 'strongs': [{'n': 1, 'g': 'father'}], 'others': [{'name': 'Klein', 'items': [{'word': 'אָב', 'hom': '', 'href': '/k/'}]}]}]),)
        if 'SELECT (SELECT count' in sql:
            return (2275, 5954)
        if "section = 'roots'" in sql:
            return [('K001-01', '1', 'אב'), ('K002-01', '2', 'גב'), ('K003-01', '3', 'ב'), ('K004-01', '3', 'באר')]
        if 'es.strongs' in sql:
            return [('נגף', 'To hit', '<p>body</p>', '[405, 406]', 'verses', 'K405-05', 'IX'), ('גף', '', 'x', [98], 'root', 'K098-01', None)]
        if 'e.gloss ILIKE' in sql:
            return [('נגף', 'To hit', '405', 'K405-05')]
        return []

    def test_a_page(self):
        r = self.client.get('/library/parkhurst/1/')
        for text in (pk.LABEL, '/library/parkhurst/introduction/', 'parkhurst_001.jpg', 'The same root in', 'href="/library/parkhurst/2/"', 'H1<span>father'):
            self.assertContains(r, text)
        self.assertEqual(self.client.get('/library/parkhurst/760/').status_code, 404)
        self.assertRedirects(self.client.get('/library/parkhurst/001/'), '/library/parkhurst/1/', 301, fetch_redirect_response=False)

    def test_the_book_and_its_introduction(self):
        r = self.client.get('/library/parkhurst/')
        self.assertContains(r, pk.LABEL)
        self.assertEqual(pk.letters(), [('א', '1', 'K001-01'), ('ב', '3', 'K003-01')])       # גב out of its place opens no letter
        self.assertRedirects(self.client.get('/library/parkhurst/?q=3'), '/library/parkhurst/3/', fetch_redirect_response=False)
        found = self.client.get('/library/parkhurst/?q=hit')
        self.assertContains(found, '/library/parkhurst/405/#K405-05')
        self.assertContains(found, 'noindex')
        self.assertContains(self.client.get('/library/parkhurst/introduction/'), 'Hutchinson')

    def test_the_lexicon_word_page(self):
        with mock.patch.object(pk, 'execute_query', side_effect=self.db):
            data = pk.lexicon_parkhurst('H1612')
        self.assertEqual([(e['sense'], e['note'], [p['href'] for p in e['pages']]) for e in data['entries']],
                         [('IX', False, ['/library/parkhurst/405/#K405-05', '/library/parkhurst/406/#K405-05-c']),
                          (None, True, ['/library/parkhurst/98/#K098-01'])])
        html = render_to_string('_lexicon_parkhurst.html', {'parkhurst': data})
        for text in ('id="parkhurst"', pk.LABEL, 'under IX', 'its root'):
            self.assertIn(text, html)

    def test_the_verse_panel(self):
        rows = [('H1612', 'K405-05', 'נגף', '<p>body</p>', '[405, 406]', 'verses', 'IX'), ('H5062', 'K405-05', 'נגף', '<p>body</p>', '[405, 406]', 'form', None),
                ('H1612', 'K098-01', 'גף', 'x', [98], 'root', None)]
        with mock.patch.object(pk, 'execute_query', return_value=rows):
            data = self.client.get('/word/hebrew/parkhurst/?n=1612,5062').json()
            self.assertEqual(self.client.get('/word/greek/parkhurst/?n=1612').status_code, 404)
        self.assertEqual(data['label'], pk.LABEL)
        self.assertEqual(data['words'], {'1612': [['K405-05', 'IX', False], ['K098-01', None, True]], '5062': [['K405-05', None, False]]})
        self.assertEqual(data['entries']['K405-05']['pages'][1], {'label': '406', 'href': '/library/parkhurst/406/#K405-05-c'})
        self.assertEqual(len(data['entries']), 2)
        with mock.patch.object(pk, 'execute_query', side_effect=Exception('no table')):
            self.assertEqual(self.client.get('/word/hebrew/parkhurst/?n=1612').json(), {'words': {}, 'entries': {}})

    def test_sitemap(self):
        from search.sitemaps import LibraryParkhurstSitemap
        self.assertEqual(LibraryParkhurstSitemap().items()[:3], ['/library/parkhurst/', '/library/parkhurst/introduction/', '/library/parkhurst/1/'])

    def test_nothing_shows_before_the_import(self):
        with mock.patch.object(pk, 'execute_query', side_effect=Exception('no table')):
            self.assertEqual(self.client.get('/library/parkhurst/').status_code, 404)
            self.assertEqual(self.client.get('/library/parkhurst/introduction/').status_code, 404)
            self.assertIsNone(pk.lexicon_parkhurst('H1'))
