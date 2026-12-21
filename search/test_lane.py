"""Tests for Lane's Arabic-English Lexicon in the library (search/lane.py)."""
import os
import tempfile
import unicodedata
from unittest import mock

from django.test import SimpleTestCase

from search import lane


def nfc(s):
    return unicodedata.normalize('NFC', s)

SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<TEI.2><teiHeader><fileDesc><titleStmt><title>An Arabic-English Lexicon</title>
<title><foreign lang="ar">$</foreign></title></titleStmt></fileDesc></teiHeader>
<text><body><div1 part="N" n="$" type="alphabetical letter">
<div2 n="$ms" type="root" part="N"><head><foreign lang="ar">$ms</foreign></head>
<entryFree id="n100" key="$amasa" type="main"><form><itype>1</itype>
<orth extent="full" lang="ar">$amasa</orth><orth extent="full" lang="ar">*</orth></form>, aor. <foreign lang="ar">ya$omusu</foreign>,
<hi rend="ital">It</hi> (a day) <hi rend="ital">was sunny.</hi> -A2- <hi rend="ital">He</hi> (a horse) <hi rend="ital">refused to be ridden.</hi>
<pb n="1597"/> And ↓ <orth type="arrow" lang="ar">Al$~amosu</orth>.</entryFree>
<entryFree id="n101" key="$amsN" type="main"><form><orth extent="full" lang="ar">A^a$omasa</orth></form>
: see <foreign lang="ar">$amasa</foreign>.</entryFree>
</div2></div1></body></text></TEI.2>"""


class ArabicTests(SimpleTestCase):
    def test_transliteration(self):
        self.assertEqual(lane.to_arabic('kataba'), nfc('كَتَبَ'))
        self.assertEqual(lane.to_arabic('A^ano'), nfc('أَنْ'))                 # hamza above composes with alif
        self.assertEqual(lane.to_arabic('A_in~a'), nfc('إِنَّ'))
        self.assertEqual(lane.to_arabic('jarobaA=\'i'), nfc('جَرْبَآءِ'))
        self.assertEqual(lane.to_arabic('A@ll~`hu'), nfc('ٱللّٰهُ'))
        self.assertEqual(lane.to_arabic('tay^iymuhu'), nfc('تَئِيمُهُ'))
        self.assertEqual(lane.to_arabic('kaA^okaA^apN'), nfc('كَأْكَأَةٌ'))

    def test_key_folds_signs_and_seats(self):
        self.assertEqual(lane.ar_key('أَنِفَ'), 'انف')
        self.assertEqual(lane.ar_key('قِثَّآءٌ'), 'قثاء')
        self.assertEqual(lane.ar_key('حَيَاةٌ'), 'حياه')
        self.assertEqual(lane.ar_key('مُوسَى'), 'موسي')
        self.assertEqual(lane.ar_key('ٱللّٰهُ'), 'الله')

    def test_root_fits(self):
        self.assertTrue(lane._fits('سبح', 'سبح'))
        self.assertTrue(lane._fits('علم', 'معلوم'))
        self.assertFalse(lane._fits('حمد', 'سبح'))
        self.assertFalse(lane._fits('اي', 'بعده'))         # a root of weak letters only fits itself
        self.assertTrue(lane._fits('اي', 'اي'))


class ParseTests(SimpleTestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix='.xml')
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(SAMPLE)
        self.addCleanup(os.remove, self.path)

    def test_entries(self):
        roots = list(lane.parse_file(self.path))
        self.assertEqual(len(roots), 1)
        r = roots[0]
        self.assertEqual((r['root'], r['letter']), ('شمس', 'ش'))
        first, second = r['entries']
        self.assertEqual(first['headword'], nfc('شَمَسَ'))
        self.assertEqual(first['itype'], '1')
        self.assertEqual(first['gloss'], 'It (a day) was sunny')
        self.assertEqual(first['pages'], ['1597'])
        self.assertIn('<i>refused to be ridden.</i>', first['html'])
        self.assertIn('lane-sep', first['html'])              # -A2- starts a new group of meanings
        self.assertIn(('الشمس', 1), [(lane.ar_key(f), rank) for f, rank in first['forms']])
        self.assertEqual(second['page'], '1597')              # starts after the page break
        self.assertEqual(second['gloss'], nfc('see شَمَسَ'))

    def test_gloss_idem_quod(self):
        html = '<span lang="ar" dir="rtl">وَاكِتٌ</span> <i>i. q.</i> <span lang="ar" dir="rtl">وَكْتٌ</span> (K.)'
        self.assertEqual(lane._gloss(html), 'same as وَكْتٌ')

    def test_file_order(self):
        self.assertEqual(lane.file_order(self.path)[0], lane.ALPHABET.index('ش'))


class LookupTests(SimpleTestCase):
    # rows: form_key, form, rank, id, source_id, headword, section, gloss, page, base
    ROWS = [('سبح', 'سَبَحَ', 3, 900, 'n900', 'حَمْدٌ', 'حمد', 'Praise', '640', 'حمد'),
            ('سبح', 'سَبَحَ', 0, 1200, 'n1200', 'سَبَحَ', 'سبح', 'He swam', '1287', 'سبح')]

    def test_prefers_the_root_the_word_comes_from(self):
        with mock.patch.object(lane, 'execute_query', side_effect=[self.ROWS, []]):
            hit = lane.lookup(['سبح'])['سبح']
        self.assertEqual((hit['root'], hit['gloss'], hit['page']), ('سبح', 'He swam', '1287'))
        self.assertEqual(hit['href'], '/library/lane/%D8%B3%D8%A8%D8%AD/#n1200')

    def test_word_only_quoted_under_another_root_is_not_linked(self):
        with mock.patch.object(lane, 'execute_query', side_effect=[self.ROWS[:1], []]):
            self.assertEqual(lane.lookup(['سبح']), {})

    def test_link_arabic(self):
        html = 'to float <span lang="ar" dir="rtl">سبح</span>; <span lang="he" dir="rtl">שׂחה</span>'
        with mock.patch.object(lane, 'execute_query', side_effect=[self.ROWS, []]):
            out = lane.link_arabic([html, ''])
        self.assertIn('<a class="lib-lane" href="/library/lane/%D8%B3%D8%A8%D8%AD/#n1200" title="Lane: He swam (root سبح, p. 1287)">سبح</a>', out[0])
        self.assertIn('שׂחה', out[0])
        self.assertEqual(out[1], '')

    def test_no_tables(self):
        with mock.patch.object(lane, 'execute_query', side_effect=Exception('relation does not exist')):
            self.assertEqual(lane.lookup(['سبح']), {})
            self.assertEqual(lane.link_arabic(['<span lang="ar" dir="rtl">سبح</span>']),
                             ['<span lang="ar" dir="rtl">سبح</span>'])


class PageTests(SimpleTestCase):
    databases = {'default'}      # the site's middleware reads the cache table

    def test_unknown_root_and_letter_404(self):
        with mock.patch.object(lane, 'root_page', return_value=None):
            self.assertEqual(self.client.get('/library/lane/%D8%B3%D8%A8%D8%AD/').status_code, 404)
        with mock.patch.object(lane, 'letters', return_value=[{'letter': 'ا', 'href': '/x/', 'roots': []}]):
            self.assertEqual(self.client.get('/library/lane/letter/%D8%B2/').status_code, 404)
