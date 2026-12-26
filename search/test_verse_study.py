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

    def test_gender_is_the_words_own_not_its_suffixs(self):
        sfx = 'Suffix pronominal second person masculine singular'
        fem = 'Suffix pronominal third person feminine singular'
        for morph, gender in (
            (f'Noun common feminine plural construct, {sfx}', 'f'),      # the fingers of yourself
            (f'Noun common masculine singular construct, {fem}', 'm'),
            (f'Noun common masculine singular construct {fem}', 'm'),    # stored without the comma
            (f'Noun common both singular construct, {sfx}', ''),
            (f'Verb Qal perfect first person common singular, {sfx}', ''),
            (f'Conjunction, Preposition, {fem}', 'f'),                   # and to her
            (f'Direct object eternal self, {sfx}', 'm'),
            ('Noun common feminine singular absolute, Suffix directional he', 'f'),
            ('Conjunction, Noun common masculine singular absolute', 'm'),
        ):
            self.assertEqual(vs.morph_info(morph)['gender'], gender, morph)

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

    def test_hebrew_word_info_takes_the_stem_when_a_suffix_follows(self):
        entry = '<div class="strongs-entry"><div class="strongs-headword">{}</div><div class="strong-xlit">{}</div></div>'
        card = {'strongs': entry.format('ל', 'l') + entry.format('שׁמר', 'shamar') + entry.format('ה', 'h')}
        self.assertEqual(vs.hebrew_word_info(card)['lemma'], 'ה')            # no parts: the last entry
        info = vs.hebrew_word_info(card, main=1)
        self.assertEqual((info['lemma'], info['xlit']), ('שׁמר', 'shamar'))
        self.assertEqual(vs.hebrew_word_info(card, main=7)['lemma'], 'ה')    # out of range: fall back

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


class WordPartsTests(SimpleTestCase):
    """word_parts(): the 'exploded' word from hebrewdata heb1..heb6 and its Strong's segments."""

    def row(self, parts, strongs, morphology=''):
        return {'parts': [(p, p) for p in parts], 'strongs_raw': strongs, 'morphology_raw': morphology}

    def test_prefixes_stem_and_suffix_with_marks_dropped(self):
        out = vs.word_parts(self.row(
            ['וּ', 'לְ', 'שָׁמְרָ', 'הּ', '׃'],
            'H9002=ו=and/H9005=ל=to/H8104=שָׁמַר=to keep_§2_guard/H9034=Os3f=her/H9016=׃=verseEnd',
            'Conjunction, Preposition, Verb Qal infinitive construct common, '
            'Suffix pronominal third person feminine singular'))
        self.assertEqual([p['kind'] for p in out], ['prefix', 'prefix', 'stem', 'suffix'])
        self.assertEqual([p['gloss'] for p in out], ['and', 'to', 'to keep', 'her'])
        stem, suffix = out[2], out[3]
        self.assertEqual(stem['roots'][0]['lemma'], 'שָׁמַר')
        self.assertEqual((stem['roots'][0]['sense'], stem['roots'][0]['link']), ('guard', '/word/hebrew/8104/'))
        self.assertEqual((suffix['role'], suffix['pgn'], suffix['gender']),
                         ('Object suffix', '3rd feminine singular', 'f'))
        self.assertEqual(stem['morph'], 'Verb Qal infinitive construct common')
        # each part points at its own entry in the Strong's popup (marks have none)
        self.assertEqual([p['lex'] for p in out], [0, 1, 2, 3])
        self.assertEqual(vs.stem_entry(out), 2)

    def test_a_stem_read_as_several_roots(self):
        out = vs.word_parts(self.row(
            ['הָ', 'אֵלֶּה'], 'H9009=ה=the/H0423=אלה=oath/H0424=אלה=mighty one/H0428=אלה=these'))
        self.assertEqual(len(out), 2)
        self.assertEqual(out[1]['role'], 'Stem · read as 3 roots')
        self.assertEqual([r['code'] for r in out[1]['roots']], ['H423', 'H424', 'H428'])
        self.assertEqual([r['lex'] for r in out[1]['roots']], [1, 2, 3])

    def test_aramaic_alternates_count_as_two_lexicon_entries(self):
        out = vs.word_parts(self.row(['בַּיְתָ', 'א'], 'H1004b«H1005=בַּ֫יִת=house_§1_home|temple/H9010=a=the'))
        self.assertEqual(out[0]['roots'][0]['code'], 'H1004')
        self.assertEqual(out[1]['kind'], 'suffix')
        self.assertEqual(out[1]['lex'], 2)              # H1004b and H1005 both have entries

    def test_parse_is_left_off_when_its_segments_do_not_line_up(self):
        out = vs.word_parts(self.row(['בְּ', 'רֵאשׁית'], 'H9003=ב=in/H7225=רֵאשִׁית=first_§1_beginning',
                                     'Preposition'))
        self.assertEqual([p['morph'] for p in out], ['', ''])

    def test_one_piece_words_are_a_single_stem_with_their_meaning(self):
        out = vs.word_parts(self.row(['בָּרָא'], 'H1254a=בָּרָא=to create'))
        self.assertEqual([(p['kind'], p['gloss']) for p in out], [('stem', 'to create')])
        self.assertEqual(vs.lexical_gloss(out), 'to create')
        out = vs.word_parts(self.row(['אֶרֶץ', '׃'], 'H0776=אֶ֫רֶץ=land/H9016=׃=verseEnd'))
        self.assertEqual([p['gloss'] for p in out], ['land'])            # the sof pasuq is dropped
        # a maqaf part without its own segment is still a mark
        out = vs.word_parts(self.row(['אֶת', '־'], 'H0854=את=with/H0853=את=self'))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['role'], 'Stem · read as 2 roots')
        self.assertEqual(vs.word_parts({}), [])
        self.assertEqual(vs.lexical_gloss([]), '')
        # no stem: a preposition carrying a pronoun reads as its pieces
        out = vs.word_parts(self.row(['וְ', 'לָ', 'הֶם'], 'H9002=ו=and/H9005=ל=to/H9038=Op3m=them'))
        self.assertEqual(vs.lexical_gloss(out), 'and to them')
