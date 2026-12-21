"""Tests for the cognate table (search/cognates.py)."""
from unittest import mock

from django.test import SimpleTestCase

from search import cognates

BDB = """<div class="bdb-entry"><div class="cognates"><p><strong>Cognates:</strong></p><ul>
<li>Arabic <span class="script-text rtl">برأ</span> probably loan-word, <em>form, fashion by cutting</em></li>
<li>Assyrian <span class="translit">barû</span>, <em>make, create</em></li>
<li>Sabean <span class="hebrew">ברא</span> <em>found, build</em>, synonym <span class="hebrew">בנה</span></li>
<li>Aramaic <span class="hebrew">בְּרָא</span>, <em>create</em></li>
</ul></div></div>"""

BUHL = [{'body': 'I. <span lang="he" dir="rtl">ברא</span> Aramaic <span lang="he" dir="rtl">ברא</span>, '
                 '<span lang="syc" dir="rtl">ܒܪܐ</span>; Arabic (Aramaic loanword) <span lang="ar" dir="rtl">'
                 '<a class="lib-lane" href="/x">بَرَأَ</a></span>, (South Arabic <span lang="he" dir="rtl">ברא</span> '
                 'to build, make, Růžička, KD 68 f.); cf. Wellh. on <span lang="he" dir="rtl">בנה</span>'
                 '<br>Qal perfect <span lang="he" dir="rtl">בָּרָא</span>'}]


class CognateTests(SimpleTestCase):
    def test_bdb(self):
        with mock.patch.object(cognates, 'execute_query', return_value=(BDB,)):
            out = cognates.bdb_cognates('1254')
        self.assertIn(('Arabic', 'برأ', 'form, fashion by cutting'), out)
        self.assertIn(('Akkadian', 'barû', 'make, create'), out)
        self.assertIn(('South Arabian', 'ברא', 'found, build'), out)
        self.assertNotIn('בנה', [f for _, f, _ in out])          # "synonym בנה" is Hebrew, not a cognate

    def test_buhl(self):
        out = cognates.buhl_cognates(BUHL)
        self.assertIn(('Aramaic', 'ברא', ''), out)
        self.assertIn(('Aramaic', 'ܒܪܐ', ''), out)
        self.assertIn(('Arabic', 'بَرَأَ', ''), out)
        self.assertIn(('South Arabian', 'ברא', 'to build'), out)
        self.assertNotIn('בנה', [f for _, f, _ in out])          # after "cf.": not a cognate
        self.assertNotIn('בָּרָא', [f for _, f, _ in out])       # the senses are not read

    def test_glosses(self):
        self.assertEqual(cognates._clean_gloss(' to build, make'), 'to build, make')
        self.assertEqual(cognates._clean_gloss('[tomb'), '')
        self.assertEqual(cognates._clean_gloss('Lidz. 244 means engraver'), '')

    def test_merged(self):
        with mock.patch.object(cognates, 'bdb_cognates', return_value=[('Aramaic', 'בְּרָא', 'create')]), \
                mock.patch('search.library.lexicon_buhl', return_value={'entries': BUHL}), \
                mock.patch('search.lane.lookup', return_value={'بَرَأَ': {'root': 'برأ', 'page': '179'}}), \
                mock.patch('search.db_utils.safe_cache_get', return_value=None), \
                mock.patch('search.db_utils.safe_cache_set'):
            out = cognates.cognates('H1254')
        rows = {r['lang']: r['forms'] for r in out['rows']}
        self.assertEqual([r['lang'] for r in out['rows']], ['Arabic', 'South Arabian', 'Aramaic', 'Syriac'])
        self.assertEqual(rows['Aramaic'][0]['sources'], ['BDB', 'Buhl'])       # בְּרָא and ברא are one form
        self.assertEqual(rows['Syriac'][0]['form'], 'ܒܪܐ')
        self.assertEqual(rows['Arabic'][0]['lane']['page'], '179')
