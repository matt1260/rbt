"""Tests for the Greek lexicon (search/greek_lexicon.py, lexicon/greek.py, /word/greek/entries/)."""
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from lexicon import bridge, greek
from search import greek_lexicon as gl

ROWS = [
    ('middle-liddell', 'σώφρων', 'of sound mind', '<p>of sound mind</p>', '', '', '', 'same', 'n1'),
    ('lsj', 'ἄδηλος', '', '<p>unseen</p>', '', '', '', 'form', 'n3'),
    ('lsj', 'σώφρων', 'of sound mind', '<p>of sound mind</p>', '', '', '', 'same', 'n2'),
]


class CacheMixin:
    def setUp(self):
        self.cache = {}
        bridge._kept.update(until=0, table=None)
        for module in (gl, greek, bridge):
            mock.patch.object(module, 'safe_cache_get', side_effect=lambda k, d=None: self.cache.get(k, d)).start()
            mock.patch.object(module, 'safe_cache_set', side_effect=lambda k, v, t=None: self.cache.__setitem__(k, v)).start()
        self.addCleanup(mock.patch.stopall)


class LookupTests(CacheMixin, SimpleTestCase):
    def test_number_of(self):
        self.assertEqual([gl.number_of(x) for x in ('4998', 'G4998', 'g04998', 4998)], ['4998'] * 4)
        self.assertEqual([gl.number_of(x) for x in ('0', 'H430', '5625', '4998a', '', None)], [''] * 6)

    def test_tab_order_and_filed_under(self):
        with mock.patch.object(gl, 'execute_query', side_effect=[ROWS, [('lsj', 'credit')]]) as q:
            works = gl.entries('G4998')
            self.assertEqual(gl.entries(4998), works)                    # the second time from the cache
        self.assertEqual(q.call_count, 2)
        self.assertEqual(q.call_args_list[0][0][1][0], 'G4998')
        self.assertEqual([w['key'] for w in works], ['lsj', 'middle-liddell'])
        self.assertEqual([e['headword'] for e in works[0]['entries']], ['σώφρων', 'ἄδηλος'])
        self.assertEqual([e['note'] for e in works[0]['entries']], ['', 'Filed under ἄδηλος'])
        self.assertEqual(works[0]['credit'], 'credit')

    def test_uses_come_right_after_the_card(self):
        rows = [('lsj', 'λόγος', '', '<p>x</p>', '', '', '', 'same', 'n1'), ('uses', 'λόγος', '', '<p class="gl-u">x</p>', '', '', '', 'same', 'u'),
                ('cards', 'λόγος', '', '<p class="gl-k">x</p>', '', '', '', 'same', 'c')]
        with mock.patch.object(gl, 'execute_query', side_effect=[rows, []]), mock.patch.object(gl, '_rbt_line', return_value=''):
            self.assertEqual([(w['key'], w['label']) for w in gl.entries('3056')], [('cards', 'Card'), ('uses', 'Uses'), ('lsj', 'LSJ')])

    def test_papyri_come_after_the_uses(self):
        rows = [('lsj', 'σεισμός', '', '<p>x</p>', '', '', '', 'same', 'n1'),
                ('moulton-milligan', 'σεισμός', '', '<p>“earthquake”</p>', '', '571', 'https://archive.org/details/x/page/571/mode/1up', 'same', '571-1'),
                ('uses', 'σεισμός', '', '<p class="gl-u">x</p>', '', '', '', 'same', 'u')]
        with mock.patch.object(gl, 'execute_query', side_effect=[rows, []]):
            works = gl.entries('4578')
        self.assertEqual([w['label'] for w in works], ['Uses', 'Papyri', 'LSJ'])
        self.assertEqual((works[1]['entries'][0]['page'], works[1]['entries'][0]['link']), ('571', 'https://archive.org/details/x/page/571/mode/1up'))

    def test_later_greek_comes_between_the_papyri_and_lsj(self):
        rows = [(w, 'ἀγάπη', '', '<p>x</p>', '', '', '', 'same', w) for w in ('lsj', 'sophocles', 'moulton-milligan')]
        with mock.patch.object(gl, 'execute_query', side_effect=[rows, []]):
            self.assertEqual([w['label'] for w in gl.entries('26')], ['Papyri', 'Later Greek', 'LSJ'])

    def test_etymology_says_which_word_it_explains(self):
        """Boisacq files most words under the word they are made from; the French stays beside the English."""
        rows = [('boisacq', 'φρήν', '', '<p>x</p>', '<p>le français</p>', '1038', '', 'root2', 'b2'), ('boisacq', 'σῶς, σάος', '', '<p>x</p>', '<p>y</p>', '944', '', 'root', 'b1'),
                ('lsj', 'σώφρων', '', '<p>x</p>', '<p>z</p>', '', '', 'same', 'l'), ('sophocles', 'σώφρων', '', '<p>x</p>', '', '', '', 'same', 's')]
        with mock.patch.object(gl, 'execute_query', side_effect=[rows, []]):
            works = gl.entries('4998')
        self.assertEqual([w['label'] for w in works], ['Later Greek', 'Etymology', 'LSJ'])
        self.assertEqual([e['note'] for e in works[1]['entries']], ['From σῶς', 'From φρήν'])
        self.assertEqual((works[1]['entries'][0]['original_lang'], works[1]['entries'][0]['original_title']), ('fr', 'The French, as printed'))
        self.assertEqual((works[2]['entries'][0]['original_lang'], works[2]['entries'][0]['original_title']), ('grc', 'The original'))
        kin = [(*rows[0][:7], 'kin', 'b3'), (*rows[1][:7], 'family', 'b4')]                   # the word's own entry stands before its root's
        with mock.patch.object(gl, 'execute_query', side_effect=[kin, []]):
            self.assertEqual([e['note'] for e in gl.entries('4999')[0]['entries']], ['Explained under σῶς', 'Root explained under φρήν'])
        self.assertEqual([gl._note('boisacq', 'ἅγιος', m) for m in ('same', 'family', 'kin')], ['', 'Explained under ἅγιος', 'Root explained under ἅγιος'])

    def test_the_dutch_dictionary_keeps_its_dutch_and_says_where_a_word_is_filed(self):
        rows = [('lsj', 'χάρις', '', '<p>x</p>', '', '', '', 'same', 'l'), ('leiden', 'χάρις', '', '<p>x</p>', '<p>gunst</p>', '', '', 'same', 'n1'),
                ('leiden', 'χάρισμα', '', '<p>x</p>', '<p>gave</p>', '', '', 'form', 'n2')]
        with mock.patch.object(gl, 'execute_query', side_effect=[rows, []]):
            works = gl.entries('5485')
        self.assertEqual([w['label'] for w in works], ['Leiden', 'LSJ'])
        self.assertEqual([e['note'] for e in works[0]['entries']], ['', 'Filed under χάρισμα'])
        self.assertEqual((works[0]['entries'][0]['original_lang'], works[0]['entries'][0]['original_title']), ('nl', 'The Dutch, as published'))

    def test_the_spanish_dictionary_stands_after_the_dutch_with_its_spanish(self):
        rows = [('lsj', 'ἀγάπη', '', '<p>x</p>', '', '', '', 'same', 'l'), ('dge', 'ἀγάπη', '', '<p>x</p>', '<p>amor</p>', '', '', 'same', 'd1'),
                ('leiden', 'ἀγάπη', '', '<p>x</p>', '<p>liefde</p>', '', '', 'same', 'n1'), ('dge', 'ἀγαπάω', '', '<p>x</p>', '', '', '', 'form', 'd2')]
        with mock.patch.object(gl, 'execute_query', side_effect=[rows, []]):
            works = gl.entries('26')
        self.assertEqual([w['label'] for w in works], ['Leiden', 'DGE', 'LSJ'])
        self.assertEqual([e['note'] for e in works[1]['entries']], ['', 'Filed under ἀγαπάω'])
        self.assertEqual((works[1]['entries'][0]['original_lang'], works[1]['entries'][0]['original_title']), ('es', 'The Spanish, as published'))

    def test_clean_html_keeps_the_later_greek_markup(self):
        html = ('<p class="gl-mm gl-so gl-so-s"><b>2</b> <i>Love,</i> = <span lang="grc">ἔρως</span>. <abbr class="gl-au" title="Epiphanius, A.D. 402">'
                '<i>Epiph.</i></abbr> I, 337 C</p><p class="gl-so-w"><b>Oldest first</b> Epiphanius <span class="gl-c">A.D. 402</span></p>')
        self.assertEqual(gl.clean_html(html), html)
        self.assertNotIn('onclick', gl.clean_html('<abbr title="x" onclick="y()">z</abbr>'))

    def test_clean_html_keeps_the_papyri_markup(self):
        html = ('<p class="gl-mm">“earthquake” (<a class="gl-nt" href="/matthew/24/7/">Mt 24<sup>7</sup></a>): cf. <i>Syll</i> 744<sup>5</sup> '
                '<span lang="grc">τ[οὺ]ς̣ δὲ</span></p><p class="gl-mm gl-v"><span lang="grc">ἄρτι</span></p>')
        self.assertEqual(gl.clean_html(html), html)

    def test_clean_html_keeps_the_uses_markup(self):
        html = ('<p class="gl-when"><span class="gl-w gl-wnt"><span class="gl-b gl-h10"></span><b>45</b><span class="gl-wl">NT</span></span></p>'
                '<p class="gl-u"><span class="gl-ue">his <b>will</b></span><span class="gl-ug" lang="grc">τὸ <b>θέλημα</b></span>'
                '<span class="gl-uc"><a href="https://scaife.perseus.org/reader/urn:cts:greekLit:tlg0527.tlg019.1st1K-grc1:1.8/">Esther 1:8</a></span></p>')
        self.assertEqual(gl.clean_html(html), html)

    def test_missing_tables(self):
        with mock.patch.object(gl, 'execute_query', side_effect=Exception('relation does not exist')):
            self.assertEqual(gl.entries('4998'), [])
            self.assertEqual(gl.stats(), [])
        self.assertEqual(self.cache, {})                                 # a missing table is not remembered

    def test_for_words_is_limited(self):
        with mock.patch.object(gl, 'entries', side_effect=lambda n: [n]) as e:
            out = gl.for_words([str(n) for n in range(1, 40)] + ['1', 'x'])
        self.assertEqual(len(out), gl.MAX_NUMBERS)
        self.assertEqual(e.call_count, gl.MAX_NUMBERS)

    def test_clean_html(self):
        out = gl.clean_html('<p class="gl-s" onclick="x()"><i>life</i> <a class="gl-nt" href="/mark/8/37/">Ev.Marc. 8.37</a>'
                            '<a href="javascript:x()">x</a><script>x</script></p>')
        self.assertIn('<a class="gl-nt" href="/mark/8/37/">', out)
        self.assertNotIn('onclick', out)
        self.assertNotIn('javascript', out)
        self.assertNotIn('script', out)


class EndpointTests(SimpleTestCase):
    databases = {'default'}

    def test_entries_address(self):
        with mock.patch('search.greek_lexicon.entries', return_value=[{'key': 'lsj'}]):
            r = self.client.get('/word/greek/entries/?n=4998', REMOTE_ADDR='10.9.8.1')
        self.assertEqual(r.json(), {'words': {'4998': [{'key': 'lsj'}]}})
        self.assertEqual(r['Cache-Control'], 'public, no-cache')
        # An unchanged word costs a 304; after an import the same request brings the new entries.
        with mock.patch('search.greek_lexicon.entries', return_value=[{'key': 'lsj'}]):
            same = self.client.get('/word/greek/entries/?n=4998', REMOTE_ADDR='10.9.8.1', HTTP_IF_NONE_MATCH=r['ETag'])
        with mock.patch('search.greek_lexicon.entries', return_value=[{'key': 'uses'}]):
            new = self.client.get('/word/greek/entries/?n=4998', REMOTE_ADDR='10.9.8.1', HTTP_IF_NONE_MATCH=r['ETag'])
        self.assertEqual((same.status_code, new.status_code), (304, 200))
        self.assertEqual(self.client.get('/word/hebrew/entries/?n=430', REMOTE_ADDR='10.9.8.1').status_code, 404)


WORDS = [
    {'number': '417', 'slug': 'g417', 'lemma': 'ἄνεμος', 'key': 'ανεμοσ', 'xlit': 'anemos', 'gloss': 'wind', 'liddell': 'wind, a squall', 'count': 31},
    {'number': '4151', 'slug': 'g4151', 'lemma': 'πνεῦμα', 'key': 'πνευμα', 'xlit': 'pneuma', 'gloss': 'wind/breath', 'liddell': 'a blowing, a wind', 'count': 379},
    {'number': '4998', 'slug': 'g4998', 'lemma': 'σώφρων', 'key': 'σωφρων', 'xlit': 'sōphrōn', 'gloss': 'self-controlled', 'liddell': 'of sound mind', 'count': 4},
]
VERSES = [{'ref': 'Tit.2.5', 'book': 'Tit', 'chapter': 2, 'verse': 5, 'forms': ['σώφρονας'], 'glosses': ['self-controlled'], 'count': 1}]


class PageTests(CacheMixin, SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.cache[greek.CACHE_KEY] = WORDS
        greek._said.update(until=0, table=None)
        self.cache[greek.RENDERINGS_KEY] = {'417': {'wind': 20, 'a wind': 11}, '4151': {'wind/breath': 300, 'of wind': 60}}
        self.addCleanup(lambda: greek._said.update(until=0, table=None))

    def test_transliterate(self):
        for word, latin in {'σώφρων': 'sōphrōn', 'ὑποτάσσω': 'hypotassō', 'ἄγγελος': 'angelos', 'Ἰησοῦς': 'Iēsous', 'ῥῆμα': 'rhēma',
                            'υἱός': 'huios', 'Ἑβραῖος': 'Hebraios', 'εὐχή': 'euchē', 'ψυχή': 'psychē', 'ὁ': 'ho'}.items():
            self.assertEqual(greek.transliterate(word), latin)

    def test_search(self):
        found = lambda q: [w['number'] for w in greek.search_words(q)]
        self.assertEqual(found('G4998'), ['4998'])
        self.assertEqual(found('σωφρων'), ['4998'])
        self.assertEqual(found('sophron'), ['4998'])
        self.assertEqual(found('wind'), ['4151', '417'])
        self.assertEqual(found('sound mind'), ['4998'])
        self.assertEqual([found(q) for q in ('', '(', 'x', '...')], [[], [], [], []])

    def test_search_counts_every_rendering(self):
        greek._said.update(until=0, table=None)
        self.cache[greek.RENDERINGS_KEY] = {'4151': {'wind/breath': 300}, '4998': {'was bringing the squall': 9}, '417': {'squall': 5, 'wind': 20}}
        self.assertEqual([w['number'] for w in greek.search_words('squall')], ['417', '4998'])

    def test_search_counts_the_dictionarys_senses(self):
        greek._said.update(until=0, table=None)
        words = [dict(WORDS[0], number='5457', gloss='daylight', liddell='light, daylight', count=72), dict(WORDS[0], number='5338', gloss='light', liddell='light', count=3)]
        self.cache[greek.CACHE_KEY] = words
        self.cache[greek.RENDERINGS_KEY] = {'5457': {'daylight': 72}, '5338': {'light': 3}}
        self.assertEqual([w['number'] for w in greek.search_words('light')], ['5457', '5338'])
        words[0]['everyday'], words[1]['everyday'] = 'word', 'light'
        self.assertEqual(greek.search_words('word'), [])

    def test_search_knows_the_words_of_the_english_bibles(self):
        greek._said.update(until=0, table=None)
        self.cache[greek.RENDERINGS_KEY] = {'1577': {'assembly': 100}}
        self.cache[greek.CACHE_KEY] = [dict(WORDS[0], number='1577', gloss='assembly', liddell='an assembly', count=114)]
        self.assertEqual([w['number'] for w in greek.search_words('Church')], ['1577'])

    def test_the_short_meaning_comes_from_the_words_own_entry(self):
        rows = [('G5457', 'middle-liddell', 'a man', 'spelling'), ('G5457', 'lsj', 'light', 'same'), ('G1', 'lsj', 'x', 'same'), ('G1', 'middle-liddell', 'y', 'same')]
        with mock.patch.object(greek, 'execute_query', return_value=rows):
            self.assertEqual(greek._dictionary_glosses(), {'5457': 'light', '1': 'y'})

    def test_word_page(self):
        works = [{'key': 'lsj', 'label': 'LSJ', 'title': 'Liddell-Scott-Jones, Greek-English Lexicon', 'credit': 'the credit',
                  'entries': [{'headword': 'σώφρων', 'gloss': '', 'html': '<p>of sound mind</p>', 'original': '', 'page': '', 'link': '', 'note': ''}]}]
        with mock.patch.object(gl, 'entries', return_value=works), mock.patch.object(greek, 'strongs_verses', return_value=VERSES), \
                mock.patch('search.verse_study.renderings', return_value={'4998': {'rows': [['self-controlled', 4]]}}), \
                mock.patch.object(greek, 'render') as render:
            greek.greek_word(RequestFactory().get('/lexicon/greek/g4998/'), 'g4998')
        context = render.call_args[0][2]
        self.assertEqual((context['prev_word']['number'], context['next_word']), ('4151', None))
        self.assertEqual(context['books'][0]['verses'][0]['url'], '/titus/2/5/')
        self.assertIn('σώφρων', context['meta_title'])

    def test_word_address_is_canonical(self):
        r = greek.greek_word(RequestFactory().get('/'), 'G04998')
        self.assertEqual((r.status_code, r['Location']), (301, '/lexicon/greek/g4998/'))
        from django.http import Http404
        for bad in ('g9999', 'h430', 'x'):
            with self.assertRaises(Http404):
                greek.greek_word(RequestFactory().get('/'), bad)

    def test_sitemap(self):
        from lexicon.sitemaps import GreekLexiconSitemap
        s = GreekLexiconSitemap()
        self.assertEqual([s.location(i) for i in s.items()][:2], ['/lexicon/greek/', '/lexicon/greek/g417/'])

    def test_front_page_shelf_shows_what_is_loaded(self):
        stats = [{'key': 'cards', 'words': '5,349', 'text': ''}, {'key': 'lsj', 'words': '4,913', 'text': 'with Liddell–Scott–Jones'}]
        with mock.patch.object(gl, 'stats', return_value=stats), mock.patch.object(greek, 'render') as render:
            greek.greek_index(RequestFactory().get('/lexicon/greek/'))
        context = render.call_args[0][2]
        self.assertEqual([c['href'] for c in context['shelf']], ['/lexicon/greek/g5590/#cards', '/lexicon/greek/g4982/#lsj', '/interlinear/'])
        self.assertIn('4,913 words', context['shelf'][1]['text'])
        self.assertEqual([s['key'] for s in context['stats']], ['lsj'])
        self.assertEqual(greek._shelf([]), [])


PAIRS = [('G4151', {'hebrew': [['H7307', 'רוּחַ', 'wind', 265]]}), ('G417', '{"hebrew": [["H7307", "רוּחַ", "wind", 46], ["H5591", "סַ֫עַר", "storm", 2]]}'),
         ('G9', {'hebrew': [['H1', 'אָב', 'father', 1]]})]                    # G9 is not among the words: left out
HEBREW = [{'strong_number': 'H7307', 'slug': 'h7307', 'lemma': 'רוּחַ', 'xlit': 'rûwach', 'strongs_def': 'wind'}]


class TwoLexiconsTests(CacheMixin, SimpleTestCase):
    """The Septuagint pairs (lexicon/bridge.py) and the search box that looks in both lexicons."""
    def setUp(self):
        super().setUp()
        self.cache[greek.CACHE_KEY] = WORDS
        greek._said.update(until=0, table=None)
        self.cache[greek.RENDERINGS_KEY] = {'417': {'wind': 20, 'a wind': 11}, '4151': {'wind/breath': 300, 'of wind': 60}}
        self.addCleanup(lambda: greek._said.update(until=0, table=None))
        self.addCleanup(lambda: bridge._kept.update(until=0, table=None))

    def test_pairs_read_both_ways(self):
        with mock.patch.object(bridge, 'execute_query', return_value=PAIRS) as query:
            self.assertEqual([(g['slug'], g['count']) for g in bridge.greek_for('H7307')], [('g4151', 265), ('g417', 46)])
            self.assertEqual([(h['slug'], h['gloss']) for h in bridge.hebrew_for('417')], [('h7307', 'wind'), ('h5591', 'storm')])
            self.assertEqual((bridge.greek_for('H1'), bridge.hebrew_for('4998'), bridge.counts()), ([], [], ('2', '2')))
        self.assertEqual(query.call_count, 1)

    def test_before_the_import(self):
        with mock.patch.object(bridge, 'execute_query', side_effect=RuntimeError('no such table')):
            self.assertEqual((bridge.greek_for('H7307'), bridge.counts()), ([], ('', '')))
        self.assertNotIn(bridge.CACHE_KEY, self.cache)

    def search(self, term, first='hebrew', hebrew=()):
        import json
        from lexicon import views
        with mock.patch.object(bridge, 'execute_query', return_value=PAIRS), mock.patch.object(views, '_search_words', return_value=list(hebrew)), \
                mock.patch.object(views, '_all_dictionary_words', return_value=HEBREW), mock.patch.object(views, 'lexicon_library_map', return_value={}):
            return json.loads(views.lexicon_search_both(RequestFactory().get('/lexicon/search/', {'term': term, 'first': first})).content)

    def test_one_search_finds_both(self):
        found = self.search('wind', hebrew=HEBREW)
        self.assertEqual(([w['slug'] if 'slug' in w else w['url'] for w in found['hebrew']], [w['number'] for w in found['greek']], found['via']),
                         (['h7307'], ['4151', '417'], {}))
        self.assertEqual(self.search('x'), {'hebrew': [], 'greek': [], 'via': {}})

    def test_a_word_finds_its_partners_in_the_septuagint(self):
        found = self.search('רוח', hebrew=HEBREW)
        self.assertEqual(([w['number'] for w in found['greek']], found['via']), (['4151', '417'], {'greek': 'רוּחַ'}))
        found = self.search('πνευμα', 'greek')
        self.assertEqual(([w['strong_number'] for w in found['hebrew']], found['via']), (['H7307'], {'hebrew': 'πνεῦμα'}))
