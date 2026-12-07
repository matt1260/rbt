"""The verse page's study layout helpers (search/verse_study.py) and its renderings endpoint."""
import json
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from search import verse_study as vs
from search.views import word_views

IMG = ('<div class="tooltip-container"><img src="https://x/a.jpg"/><div class="tooltip">'
       '<b>Title</b> notes <div class="tooltip-container"><img src="https://x/inner.jpg"/></div></div></div>')


class SplitSignsTests(SimpleTestCase):
    def test_pulls_media_out_and_lists_each_once(self):
        (lit, tr), signs = vs.split_signs('Words ' + IMG + '<br/> more', 'Other ' + IMG)
        self.assertEqual(len(signs), 1)
        self.assertIn('a.jpg', signs[0])
        self.assertIn('inner.jpg', signs[0])          # a note's own picture stays in its note
        self.assertNotIn('tooltip-container', lit)
        self.assertNotIn('<br', lit)                 # no blank line left behind
        self.assertEqual(tr.strip(), 'Other')

    def test_text_without_media_is_untouched(self):
        (text, empty), signs = vs.split_signs('<span style="color: blue;">the Angel</span>', None)
        self.assertEqual(text, '<span style="color: blue;">the Angel</span>')
        self.assertIsNone(empty)
        self.assertEqual(signs, [])


PARAPHRASE = (
    '<h5>The Mother</h5>'
    '<p class="pp-lead" data-v="1-2"><span class="pp-anchor" id="v1"></span>One and two. '
    '<button class="pp-cue" data-media="1">x</button></p>'
    '<p data-v="3"><span class="pp-anchor" id="v3"></span>Three.</p>'
    '<div class="pp-media-store" hidden><template data-media="1"><img src="a"/></template></div>'
)


@mock.patch.object(vs.paraphrase, 'published_for', return_value=SimpleNamespace(html=PARAPHRASE))
class ParaphrasePassageTests(SimpleTestCase):
    def test_range_paragraph_with_its_heading(self, _published):
        got = vs.paraphrase_passage('John', 1, 2)
        self.assertEqual(got['verses'], '1–2')
        self.assertIn('<h5 class="vs-pp-head">The Mother</h5>', got['html'])
        self.assertIn('One and two.', got['html'])
        for gone in ('pp-cue', 'pp-anchor', 'data-v', 'template'):
            self.assertNotIn(gone, got['html'])

    def test_single_verse_paragraph(self, _published):
        got = vs.paraphrase_passage('John', 1, 3)
        self.assertEqual(got['verses'], '')
        self.assertNotIn('h5', got['html'])          # the heading belongs to the paragraph before
        self.assertIn('Three.', got['html'])

    def test_uncovered_or_bad_verse(self, _published):
        self.assertIsNone(vs.paraphrase_passage('John', 1, 9))
        self.assertIsNone(vs.paraphrase_passage('John', 1, 'x'))

    def test_no_published_paraphrase(self, published):
        published.return_value = None
        self.assertIsNone(vs.paraphrase_passage('Ezekiel', 1, 22))


class WordTests(SimpleTestCase):
    def test_short_morph(self):
        self.assertEqual(vs.short_morph('Verb Qal perfect third person feminine singular'), 'V Qal Perf 3fs')
        self.assertEqual(vs.short_morph('Conjunction, Particle definite article, Noun common both singular absolute'),
                         'Conj + Art + N cs abs')
        self.assertEqual(vs.short_morph('Noun common masculine plural construct, Suffix pronominal third person masculine plural'),
                         'N mp cst + Sfx 3mp')

    def test_hebrew_word_info_reads_the_card(self):
        card = {
            'morph': '<span style="color:#FF1493;">Verb Qal perfect third person feminine singular</span>',
            'strongs': ('<span class="popup-container strongs-popup"><span class="strongs-trigger">STRONGS</span>'
                        '<div class="popup-content strongs-popup-content"><div class="strongs-entry">'
                        '<div class="strongs-headword">ו</div></div><div class="strongs-entry">'
                        '<div class="strongs-headword">היה</div><div class="strong-xlit">hâyâh</div></div></div></span>'
                        '<a class="nt-occ" href="/word/hebrew/1961/"><span class="nt-occ-bar"><span style="width: 88%">'
                        '</span></span><span class="nt-occ-n">3,561</span></a>'),
        }
        info = vs.hebrew_word_info(card)
        self.assertEqual((info['number'], info['count'], info['bar']), ('1961', '3,561', '88'))
        self.assertEqual((info['lemma'], info['xlit']), ('היה', 'hâyâh'))      # the word, not its prefix
        self.assertEqual(info['morph_text'], 'Verb Qal perfect third person feminine singular')
        self.assertEqual((info['short_morph'], info['gender']), ('V Qal Perf 3fs', 'f'))

    def test_greek_words_from_the_interlinear_tables(self):
        html = ('<table class="tablefloat"><tbody><tr><td class="interlinear">'
                '<span class="pos"><a href="https://biblehub.com/greek/5485.htm">Strongs 5485</a></span>'
                '<a class="nt-occ" href="/word/greek/5485/"><span class="nt-occ-bar"><span style="width: 40%"></span>'
                '</span><span class="nt-occ-n">166</span></a><br>'
                '<div class="strongsnt2"> <a href="https://logeion.uchicago.edu/χάρις" title="χάρις">Λογεῖον</a></div>'
                '<span class="strongsnt2"> <a href="https://www.perseus.tufts.edu/hopper/morph?l=χάριν">Perseus</a></span><br>'
                '<span class="translit">charin</span><br><span class="greek">χάριν</span><br>'
                '<span class="eng" data-strongs="5485" data-lemma="χάριν">gracious/kind one</span><br>'
                '<a href="#"><span class="morph" title="Noun - Accusative Feminine Singular">N-AFS</span></a>'
                '</td></tr></tbody></table>')
        [w] = vs.greek_words(html)
        self.assertEqual((w['greek'], w['translit'], w['english']), ('χάριν', 'charin', 'gracious/kind one'))
        self.assertEqual((w['number'], w['count'], w['bar'], w['lemma']), ('5485', '166', '40', 'χάρις'))
        self.assertEqual((w['morph'], w['gender']), ('N-AFS', 'f'))
        self.assertEqual(w['morph_parts'], ['Noun', 'Accusative Feminine Singular'])
        self.assertIn('perseus', w['perseus'])


VERSES = [
    {'glosses': ['She who flutters']}, {'glosses': ['flutter', 'she who flutters']}, {'glosses': []},
]


class RenderingsTests(SimpleTestCase):
    @mock.patch.object(vs, 'strongs_verses', return_value=VERSES)
    @mock.patch.object(vs.cache, 'get', return_value=None)
    @mock.patch.object(vs, 'safe_cache_set')
    def test_counts_glosses_per_verse(self, _set, _get, _verses):
        got = vs.renderings(['H7363', '7363', 'H9002'], 'hebrew')
        self.assertEqual(list(got), ['7363'])                     # deduplicated; ו has no page
        self.assertEqual(got['7363'], {'verses': 3, 'forms': 2, 'rows': [['she who flutters', 2], ['flutter', 1]]})

    @mock.patch.object(vs, 'renderings', return_value={'7363': {'verses': 3, 'forms': 1, 'rows': []}})
    def test_endpoint(self, renderings):
        response = word_views.word_renderings(RequestFactory().get('/word/hebrew/renderings/', {'n': '7363,4325'}), 'hebrew')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)['7363']['verses'], 3)
        renderings.assert_called_once_with(['7363', '4325'], 'hebrew')
        self.assertIn('max-age', response['Cache-Control'])

    def test_endpoint_rejects_other_languages(self):
        from django.http import Http404
        with self.assertRaises(Http404):
            word_views.word_renderings(RequestFactory().get('/word/latin/renderings/'), 'latin')
