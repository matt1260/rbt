"""Renumbering Genesis's footnotes (translate/genesis_footnote_renumber.py)."""
from django.test import SimpleTestCase

from translate.genesis_footnote_renumber import HREF_RE, numbering, renumber_links


def marker(fid, number):
    return f'<a class="sdfootnoteanc" href="?footnote={fid}"><sup>{number}</sup></a>'


class RenumberLinksTests(SimpleTestCase):
    def test_marker_gets_new_id_and_number(self):
        html = f'the lights{marker("1-14-30", 30)} in'
        self.assertEqual(renumber_links(html, {'1-14-30': '1-14-29'}), f'the lights{marker("1-14-29", 29)} in')

    def test_whole_ids_only(self):
        html = marker('1-14-3', 3) + marker('1-14-30', 30)
        self.assertEqual(renumber_links(html, {'1-14-3': '1-14-2'}), marker('1-14-2', 2) + marker('1-14-30', 30))

    def test_no_double_renumbering(self):
        # 1 → 2 and 2 → 3 in one pass: the renamed 2 is not renamed again
        html = marker('1-1-1', 1) + marker('1-1-2', 2)
        self.assertEqual(renumber_links(html, {'1-1-1': '1-1-2', '1-1-2': '1-1-3'}), marker('1-1-2', 2) + marker('1-1-3', 3))

    def test_other_link_keeps_its_text(self):
        html = '<a href="?footnote=1-14-30">see the note</a>'
        self.assertEqual(renumber_links(html, {'1-14-30': '1-14-29'}), '<a href="?footnote=1-14-29">see the note</a>')

    def test_new_testament_links_left_alone(self):
        html = '<a class="sdfootnoteanc" href="?footnote=1-14-30&amp;book=Joh"><sup>30</sup></a>'
        self.assertIsNone(HREF_RE.search(html))
        self.assertEqual(renumber_links(html, {'1-14-30': '1-14-29'}), html)

    def test_lettered_ids(self):
        html = marker('1-4-15b', '15b')
        self.assertEqual(renumber_links(html, {'1-4-15b': '1-4-14'}), marker('1-4-14', 14))


class NumberingTests(SimpleTestCase):
    def test_reading_order_then_unlinked(self):
        order = ['1-1-1', '1-1-3', '1-4-15b', '1-5-15b', '2-1-54']
        places = {'1-1-1': (1, 1), '1-1-3': (1, 1), '1-4-15b': (1, 4), '1-5-15b': (1, 5), '2-1-54': (2, 1)}
        stored = set(order) | {'1-1-5'}
        self.assertEqual(numbering(order, places, stored), {
            '1-1-1': '1-1-1', '1-1-3': '1-1-2', '1-4-15b': '1-4-3', '1-5-15b': '1-5-4', '2-1-54': '2-1-5',
            '1-1-5': '1-1-6',   # no marker: numbered after the rest, keeps its verse
        })

    def test_marker_in_another_verse_moves_the_id(self):
        self.assertEqual(numbering(['1-2-9'], {'1-2-9': (1, 3)}, {'1-2-9'}), {'1-2-9': '1-3-1'})
