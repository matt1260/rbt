"""Tests for the search page's index (search/search_index.py): no database, a tiny fake corpus."""

import os
import tempfile

from django.test import SimpleTestCase

from search import search_index as si


def _book(slug):
    return si.BOOK_BY_SLUG[slug]


class TextTests(SimpleTestCase):
    def test_plain_text_drops_footnotes_headings_and_captions(self):
        html = ('<h5>The Twins</h5><span style="color: blue;">The Logos</span> was within'
                '<a class="sdfootnoteanc" href="?footnote=1-1-1&amp;book=Joh"><sup>1</sup></a> an origin.'
                '<div class="tooltip-container"><img src="x.jpg"><div class="tooltip"><b>Caption</b></div></div>')
        self.assertEqual(si.plain_text(html), 'The Logos was within an origin.')

    def test_normalize_folds_accents_points_case_and_final_letters(self):
        self.assertEqual(si.normalize('Λόγος'), ' λογοσ ')
        self.assertEqual(si.normalize('וַיְהִי־אוֹר'), ' ויהי אור ')
        self.assertEqual(si.normalize('אֱלֹהִים'), ' אלהימ ')
        self.assertEqual(si.normalize("Don't stop!"), ' don t stop ')

    def test_highlight_marks_whole_words_and_escapes(self):
        q = si.Query('light')
        self.assertEqual(si.highlight('the lightened <light>', q),
                         'the <mark>lightened</mark> &lt;<mark>light</mark>&gt;')
        self.assertNotIn('<mark>', si.highlight('delight', q))

    def test_highlight_hebrew_keeps_points(self):
        q = si.Query('אור')
        self.assertEqual(si.highlight('וַיְהִי־אוֹר', q), 'וַיְהִי־<mark>אוֹר</mark>')

    def test_highlight_window_centres_on_the_match(self):
        text = ('word ' * 200) + 'phrase here ' + ('more ' * 200)
        out = si.highlight(text, si.Query('phrase'), width=120)
        self.assertTrue(out.startswith('…') and out.endswith('…'))
        self.assertIn('<mark>phrase</mark>', out)


class QueryTests(SimpleTestCase):
    def test_words_match_from_word_start(self):
        q = si.Query('light')
        self.assertEqual(q.needles, [' light'])
        self.assertIn(q.needles[0], si.normalize('they gave lights'))
        self.assertNotIn(q.needles[0], si.normalize('a delight'))

    def test_quoted_phrase_is_exact(self):
        q = si.Query('"the heavens"')
        self.assertEqual(q.needles, [' the heavens '])
        self.assertIsNone(q.phrase)

    def test_one_letter_words_stay_in_the_phrase(self):
        q = si.Query('I am')
        self.assertEqual(q.phrase, ' i am')
        self.assertIn(' i am', q.needles)

    def test_hebrew_matches_inside_words(self):
        self.assertEqual(si.Query('אוֹר').needles, ['אור'])

    def test_too_short(self):
        self.assertFalse(si.Query('a').ok)
        self.assertFalse(si.Query('   ').ok)


class ReferenceTests(SimpleTestCase):
    def go(self, text):
        return si.parse_reference(text)

    def test_verse_chapter_and_aliases(self):
        self.assertEqual(self.go('John 3:16')[0]['url'], '/john/3/16/')
        self.assertEqual(self.go('jn 3 16')[0]['url'], '/john/3/16/')
        self.assertEqual(self.go('ps 23')[0]['url'], '/psalms/23/')
        self.assertEqual(self.go('1 cor 13:4')[0]['url'], '/1-corinthians/13/4/')
        self.assertEqual(self.go('first john 4.8')[0]['url'], '/1-john/4/8/')
        self.assertEqual(self.go('Gen 1:1-5')[0]['url'], '/genesis/1/1/')

    def test_rbt_titles(self):
        self.assertEqual(self.go('In the Summit 2')[0]['url'], '/genesis/2/')

    def test_storehouse(self):
        self.assertEqual(self.go('aseneth 3')[0]['url'], '/aseneth/3/')
        self.assertEqual(self.go('judas 49')[0]['url'], '/judas/49/')

    def test_out_of_range(self):
        self.assertIn('has 21 chapters', self.go('john 40')[0]['sub'])
        self.assertIn('has 36 verses', self.go('john 3:99')[0]['sub'])

    def test_strongs(self):
        self.assertEqual(self.go('H1961')[0]['url'], '/word/hebrew/1961/')
        self.assertEqual(self.go('g26')[0]['url'], '/word/greek/26/')

    def test_plain_words_are_not_references(self):
        self.assertEqual(self.go('love'), [])
        self.assertEqual(self.go('the'), [])
        self.assertEqual(self.go('light')[0]['label'], 'Luke')      # "Light Giver"

    def test_greek_translit(self):
        self.assertEqual(si.greek_translit('λόγος'), 'logos')
        self.assertEqual(si.greek_translit('ἀγάπη'), 'agape')
        self.assertEqual(si.greek_translit('ἁμαρτία'), 'hamartia')
        self.assertEqual(si.greek_translit('ἄγγελος'), 'angelos')


class IndexTests(SimpleTestCase):
    """A Builder with a handful of verses, written to a temp file and searched."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        b = si.Builder()
        gen, exo, john = _book('genesis'), _book('exodus'), _book('john')
        b.put(gen, 1, 3, si._F['Literal'], 'And he is saying elohim, he is becoming a daylight.')
        b.put(gen, 1, 3, si._F['Paraphrase'], 'Let there be light! And there was light.')
        b.put(gen, 1, 3, si._F['Hebrew'], 'וַיֹּאמֶר אֱלֹהִים יְהִי אוֹר וַיְהִי־אוֹר׃')
        b.put(exo, 3, 14, si._F['Literal'], 'and he is saying I am who I am')
        b.put(exo, 3, 14, si._F['Paraphrase'], 'He said, "I am the one who I am!" Delight.')
        b.put(john, 1, 1, si._F['RBT'], 'The Logos Ratio was within an origin, and the light shone.')
        b.put(john, 1, 1, si._F['Greek'], 'Ἐν ἀρχῇ ἦν ὁ λόγος, καὶ ὁ λόγος ἦν πρὸς τὸν θεόν')
        b.notes.append((john, 1, 1, 'Logos: ratio, reckoning; the light of the mind.'))
        b.heb[216] = [121, {'אוֹר': 121}, {'light': 100}, {'light': 80, 'the light': 20}, {'אור', 'והאור'}]
        b.grk[3056] = [330, {'λόγος': 200, 'λόγον': 130}, {'logos': 200}, {'word': 200, 'Logos Ratio': 100},
                       {'λογοσ', 'λογον'}]
        from collections import Counter
        for w in list(b.heb.values()) + list(b.grk.values()):
            for k in (1, 2, 3):
                w[k] = Counter(w[k])
        b.heb_translit = {216: 'ʼôwr'}
        b.greek_heads = {'3056': 'λόγος'}
        fd, cls.path = tempfile.mkstemp(suffix='.bin')
        os.close(fd)
        b.write(cls.path)
        cls.index = si.Index(cls.path)
        si._match_cache.clear()

    @classmethod
    def tearDownClass(cls):
        os.unlink(cls.path)
        super().tearDownClass()

    def find(self, q, **kw):
        return si.search(self.index, q, **kw)

    def refs(self, data, tab='verses'):
        return [it['ref'] for it in data[tab]['items']]

    def test_word_start_matching(self):
        data = self.find('light')
        self.assertEqual(self.refs(data), ['Genesis 1:3', 'John 1:1'])          # not Exodus' "Delight"
        self.assertEqual(data['verses']['total'], 2)
        self.assertEqual(data['notes']['total'], 1)

    def test_phrase_ranks_first_and_is_flagged(self):
        data = self.find('who I am')
        self.assertEqual(self.refs(data), ['Exodus 3:14'])
        self.assertTrue(data['verses']['items'][0]['phrase'])

    def test_quoted_phrase(self):
        self.assertEqual(self.refs(self.find('"there was light"')), ['Genesis 1:3'])
        self.assertEqual(self.find('"was light there"')['verses']['total'], 0)

    def test_hebrew_without_points_and_with_prefixes(self):
        data = self.find('אור')
        self.assertEqual(self.refs(data), ['Genesis 1:3'])
        self.assertIn('<mark>', data['verses']['items'][0]['texts'][0]['html'])
        self.assertEqual(data['words'][0]['strongs'], 'H216')

    def test_greek_without_accents(self):
        data = self.find('λογος')
        self.assertEqual(self.refs(data), ['John 1:1'])
        self.assertEqual(data['words'][0]['strongs'], 'G3056')

    def test_transliterations_find_words(self):
        self.assertEqual(self.find('logos')['words'][0]['strongs'], 'G3056')
        self.assertEqual(self.find('or')['words'][0]['strongs'], 'H216')        # 'ʼôwr' -> owr / or

    def test_exact_marks_the_word_itself(self):
        # the page explains a transliteration with no English hits by the 'exact' word
        self.assertTrue(self.find('logos')['words'][0]['exact'])
        self.assertTrue(self.find('H216')['words'][0]['exact'])
        light = self.find('light')['words']
        self.assertTrue(light)
        self.assertFalse(any(w['exact'] for w in light))                      # only a rendering

    def test_filters_and_counts(self):
        data = self.find('light', t='nt')
        self.assertEqual(self.refs(data), ['John 1:1'])
        self.assertEqual(data['by_t'], {'all': 2, 'ot': 1, 'nt': 1, 'apoc': 0})
        self.assertEqual(self.refs(self.find('light', book='genesis')), ['Genesis 1:3'])

    def test_notes_tab(self):
        data = self.find('reckoning', tab='notes')
        self.assertEqual(self.refs(data, 'notes'), ['John 1:1'])
        self.assertEqual(data['notes']['items'][0]['url'], '/john/1/1/')

    def test_paging(self):
        self.assertEqual(self.refs(self.find('light', offset=1, limit=1)), ['John 1:1'])

    def test_reference_goes_with_preview(self):
        data = self.find('gen 1:3')
        self.assertEqual(data['verses']['total'], 0)
        self.assertEqual(data['go'][0]['preview']['text'], 'Let there be light! And there was light.')

    def test_strongs_number(self):
        data = self.find('G3056')
        self.assertEqual(data['go'][0]['url'], '/word/greek/3056/')
        self.assertEqual(data['words'][0]['lemma'], 'λόγος')

    def test_escaping(self):
        data = self.find('<script>alert(1)</script> light')
        for item in data['verses']['items']:
            for text in item['texts']:
                self.assertNotIn('<script', text['html'])
