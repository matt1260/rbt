"""The OT editor's page data (translate/ot_editor.py), which it shares with the reader's verse page."""
from unittest import mock

from django.test import SimpleTestCase

from search import verse_study
from translate import ot_editor


class CompareColumnsTests(SimpleTestCase):
    def _columns(self, slt, lxx, litv):
        with mock.patch('search.views.chapter_views_part1.parallel_translations', return_value=(slt, lxx, litv)):
            return ot_editor._compare_columns('Isaiah', '28', '16')

    def test_short_headings_in_the_readers_order(self):
        columns = self._columns(
            '<div class="single_verse"><strong>Julia Smith Literal 1876 Translation:</strong><br> For this</div>',
            '<div class="single_verse"><strong>Brenton Septuagint Translation:</strong><br> Therefore</div>',
            '<div class="single_verse"><strong>LITV Translation:</strong><br> So</div>')
        self.assertEqual([c.split('</strong>')[0].split('<strong>')[1] for c in columns],
                         ['Julia Smith Literal 1876', 'LITV', 'Brenton Septuagint'])

    def test_missing_translations_are_left_out(self):
        columns = self._columns(
            '<div class="single_verse"><strong>Julia Smith Literal 1876 Translation:</strong><br>None</div>', '',
            '<div class="single_verse"><strong>LITV Translation:</strong><br> None</div>')
        self.assertEqual(columns, [])


class WordFieldTests(SimpleTestCase):
    def test_morph_info_reads_a_stored_or_a_typed_parse(self):
        coloured = 'Preposition, <span style="color: #FF1493;">Noun common feminine singular construct</span>'
        info = verse_study.morph_info(coloured)
        self.assertEqual(info['morph_text'], 'Preposition, Noun common feminine singular construct')
        self.assertEqual(info['gender'], 'f')
        self.assertEqual(info, verse_study.morph_info('Preposition, Noun common feminine singular construct'))
        self.assertEqual(verse_study.morph_info(''), {'morph_text': '', 'short_morph': '', 'gender': ''})

    def test_literal_joins_glosses_in_order(self):
        self.assertEqual(ot_editor._literal_of(['and', None, 'he said', '']), 'and he said')
