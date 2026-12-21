"""The Dead Sea Scrolls beside the Masoretic text (search/scrolls.py)."""
from unittest import mock

from django.http import Http404
from django.test import RequestFactory, SimpleTestCase

from search import scrolls
from search.views import word_views


def tok(letters, mask=None):
    return {'t': letters, 'm': mask or 'p' * len(letters)}


class SpellingTests(SimpleTestCase):
    def test_kinds(self):
        k = scrolls.kind_of
        self.assertEqual(k('לוא', 'לא'), 'spelling')            # Qumran's long form
        self.assertEqual(k('אלוהיכה', 'אלהיך'), 'spelling')
        self.assertEqual(k('תעובדמה', 'תעבדם'), 'spelling')
        self.assertEqual(k('ברשית', 'בראשית'), 'spelling')       # a quiescent aleph
        self.assertEqual(k('עוזיה', 'עזיהו'), 'spelling')
        self.assertEqual(k('מצותי', 'מצותו'), 'different')       # "my" against "his"
        self.assertEqual(k('על', 'ועל'), 'different')            # without "and"
        self.assertEqual(k('יהוה', 'אדני'), 'different')
        self.assertEqual(k('פוקד', 'פקד'), 'spelling')
        self.assertEqual(k('עד', 'עד'), 'same')

    def test_unreadable_letters_fit_any_letter(self):
        self.assertEqual(scrolls.kind_of('תשבי?', 'תשביע'), 'same')
        self.assertEqual(scrolls.kind_of('??ד', 'עד'), 'different')    # one letter too many
        self.assertEqual(scrolls.kind_of('?ד', 'עד'), 'same')


class AlignTests(SimpleTestCase):
    MT = ['מעמל', 'נפשו', 'יראה', 'ישבע', 'בדעתו', 'יצדיק']

    def test_an_added_word_does_not_shift_the_rest(self):
        # Isa 53:11 in 1QIsa-a: "he will see light"
        out, per_mt = scrolls.align(self.MT, [tok(w) for w in ['מעמל', 'נפשוה', 'יראה', 'אור', 'וישבע', 'ובדעתו', 'יצדיק']])
        self.assertEqual([(t['t'], t['k'], t['i']) for t in out], [
            ('מעמל', 'same', 0), ('נפשוה', 'spelling', 1), ('יראה', 'same', 2), ('אור', 'plus', None),
            ('וישבע', 'different', 3), ('ובדעתו', 'different', 4), ('יצדיק', 'same', 5)])
        self.assertEqual(per_mt[3], 'different')

    def test_reconstructed_words_are_lost_not_evidence(self):
        out, per_mt = scrolls.align(self.MT, [tok('מעמל', 'rrrr'), tok('נפשו', 'rrpp'), tok('יראה')])
        self.assertEqual([t['k'] for t in out], ['lost', 'same', 'same'])
        self.assertTrue(out[1]['partial'])
        self.assertNotIn(0, per_mt)

    def test_minus_only_between_surviving_words(self):
        mt = ['אבן', 'בית', 'גמל', 'דלת']
        out, per_mt = scrolls.align(mt, [tok('אבן'), tok('גמל'), tok('דלת')])
        self.assertEqual([t['k'] for t in out], ['same', 'minus', 'same', 'same'])
        self.assertEqual(per_mt[1], 'minus')
        # the same gap inside the editor's reconstruction says nothing about the scroll
        out, per_mt = scrolls.align(mt, [tok('אבן', 'rrr'), tok('גמל', 'rrr'), tok('דלת')])
        self.assertNotIn('minus', [t['k'] for t in out])

    def test_word_division(self):
        out, _ = scrolls.align(['עמנו', 'אל', 'הנה'], [tok('עמנואל'), tok('הנה')])
        self.assertEqual(out[0]['k'], 'division')


class VerseWitnessesTests(SimpleTestCase):
    def setUp(self):
        self.cache = {}
        mock.patch('search.db_utils.safe_cache_get', side_effect=lambda k, d=None: self.cache.get(k, d)).start()
        mock.patch('search.db_utils.safe_cache_set', side_effect=lambda k, v, t=None: self.cache.__setitem__(k, v)).start()
        self.addCleanup(mock.patch.stopall)

    def test_witnesses_lined_up_and_cached(self):
        rows = [('1Qisaa', '44', '19', 'יראה', 'pppp', False, 'the Great Isaiah Scroll', 'http://x'),
                ('1Qisaa', '44', '19', 'אור', 'ppp', False, 'the Great Isaiah Scroll', 'http://x'),
                ('4Q58', '8', '20', 'יראה', 'rrrr', False, 'Isaiah', None)]       # only the editor's fill
        mt = [('יִרְאֶה', 'יראה')]
        with mock.patch.object(scrolls, 'execute_query', side_effect=[rows, mt]) as q:
            out = scrolls.verse_witnesses('Isaiah', 53, 11)
            again = scrolls.verse_witnesses('Isaiah', 53, 11)
        self.assertEqual(q.call_count, 2)
        self.assertEqual(out, again)
        self.assertEqual([w['scroll'] for w in out['witnesses']], ['1QIsaᵃ'])
        w = out['witnesses'][0]
        self.assertEqual(w['where'], 'col. 44, line 19')
        self.assertEqual([t['k'] for t in w['tokens']], ['same', 'plus'])
        self.assertEqual(w['counts'], {'same': 1, 'plus': 1})
        self.assertIn('Abegg', out['credit'])

    def test_missing_tables(self):
        with mock.patch.object(scrolls, 'execute_query', side_effect=Exception('relation does not exist')):
            self.assertEqual(scrolls.verse_witnesses('Genesis', 1, 1)['witnesses'], [])

    def test_mt_words_stop_at_sof_pasuq(self):
        with mock.patch.object(scrolls, 'execute_query', return_value=[('לְשֹׁמְרֵי', 'לשמרי'), ('מִצְוֹתוֹ׃ס', 'מצותוס')]) as q:
            self.assertEqual(scrolls.mt_words('Deuteronomy', 5, 10), ['לשמרי', 'מצותו'])
        self.assertEqual(q.call_args[0][1], ('Deu.5.10-%',))


class LabelsTests(SimpleTestCase):
    def test_scroll_label(self):
        self.assertEqual(scrolls.scroll_label('4Q51', {'1 Samuel': 50, '2 Samuel': 60}), '1–2 Samuel')
        self.assertEqual(scrolls.scroll_label('4Q137', {'Deuteronomy': 9}), 'Deuteronomy · phylactery')
        self.assertEqual(scrolls.scroll_label('4Q150', {'Deuteronomy': 9}), 'Deuteronomy · mezuzah')
        self.assertEqual(scrolls.scroll_label('8Q3', {'Exodus': 5, 'Deuteronomy': 5}, '8Q Phylacteries'),
                         'Exodus, Deuteronomy · phylactery')
        self.assertEqual(scrolls.scroll_label('1Qisaa', {'Isaiah': 99}), 'the Great Isaiah Scroll')

    def test_reader_numbering(self):
        self.assertEqual(scrolls.reader_ref('Ex', 21, 37), ('Exodus', 22, 1))
        self.assertEqual(scrolls.reader_ref('Gen', 1, 1), ('Genesis', 1, 1))
        self.assertIsNone(scrolls.reader_ref('4Q23', 1, 1))


class EndpointTests(SimpleTestCase):
    def test_json(self):
        req = RequestFactory().get('/word/hebrew/scrolls/', {'slug': 'isaiah', 'c': '53', 'v': '11'})
        with mock.patch('search.scrolls.verse_witnesses', return_value={'mt': [], 'witnesses': [], 'credit': ''}) as f:
            resp = word_views.word_scrolls(req, 'hebrew')
        f.assert_called_once_with('Isaiah', 53, 11)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['X-Robots-Tag'], 'noindex')

    def test_bad_requests_are_404(self):
        for params in ({'slug': 'nope', 'c': '1', 'v': '1'}, {'slug': 'isaiah', 'c': 'x', 'v': '1'}, {}):
            with self.assertRaises(Http404):
                word_views.word_scrolls(RequestFactory().get('/', params), 'hebrew')
        with self.assertRaises(Http404):
            word_views.word_scrolls(RequestFactory().get('/', {'slug': 'isaiah', 'c': '1', 'v': '1'}), 'greek')
