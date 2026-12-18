"""Proofreading the Genesis Hebrew literal (translate/genesis_literal_proof.py)."""
from django.test import SimpleTestCase

from translate.genesis_literal_proof import proof

ET = '<font face="Times New Roman"><font size="2" style="font-size: 11pt"><span lang="ar-SA">{}</span></font></font>'


def marker(fid, n):
    return f'<a class="sdfootnoteanc" href="?footnote={fid}"><sup>{n}</sup></a>'


class EtTests(SimpleTestCase):
    def test_points_removed_from_et_only(self):
        html = ET.format('אֶת') + '-the Earth, ' + ET.format('אֵת') + '-him, to-himself [לְמוֹ]'
        r = proof(html)
        self.assertEqual(r.html, ET.format('את') + '-the Earth, ' + ET.format('את') + '-him, to-himself [לְמוֹ]')
        self.assertEqual(r.changes['את points removed'], 2)

    def test_other_hebrew_words_with_alef_tav_untouched(self):
        self.assertEqual(proof('the word אתה here').html, 'the word אתה here')

    def test_backwards_and_spaced_joins(self):
        self.assertEqual(proof('has generated -אתRaised-Father,').html, 'has generated את-Raised-Father,')
        self.assertEqual(proof(ET.format('אֶת') + '- himself,').html, ET.format('את') + '-himself,')

    def test_marker_between_hyphen_and_word_moves_onto_et(self):
        html = ET.format('את') + '-' + marker('12-4-471', 471) + 'himself,'
        self.assertEqual(proof(html).html, ET.format('את') + marker('12-4-471', 471) + '-himself,')


class QuoteTests(SimpleTestCase):
    def test_backticks_open_and_close(self):
        self.assertEqual(proof('saying, `Bear fruit.` And').html, 'saying, “Bear fruit.” And')

    def test_close_before_marker(self):
        html = 'are dying."' + marker('3-3-111', 111)
        self.assertEqual(proof(html).html, 'are dying.”' + marker('3-3-111', 111))

    def test_open_with_stray_space(self):
        self.assertEqual(proof('he is saying, ` Do not').html, 'he is saying, “Do not')

    def test_glued_close(self):
        self.assertEqual(proof('to-myself.`And he').html, 'to-myself.” And he')

    def test_open_across_tag(self):
        self.assertEqual(proof('woman, `<font color="#ff00aa">Himself</font> is.`').html,
                         'woman, “<font color="#ff00aa">Himself</font> is.”')


class SpaceTests(SimpleTestCase):
    def test_double_spaces_and_across_tags(self):
        self.assertEqual(proof('<p>And he  is <font>a fish </font> of the Sea.  </p>').html,
                         '<p>And he is <font>a fish </font>of the Sea. </p>')

    def test_trailing_space_kept(self):
        # Verses without <p> run on in the literal pane: the trailing space is the gap.
        self.assertEqual(proof('Behold-me. ').html, 'Behold-me. ')

    def test_space_before_marker(self):
        self.assertEqual(proof('put in front ' + marker('3-11-120', 120) + ' to-yourself').html,
                         'put in front' + marker('3-11-120', 120) + ' to-yourself')

    def test_punctuation(self):
        self.assertEqual(proof('Dumb Leg ("Damaseq") ;').html, 'Dumb Leg (“Damaseq”);')
        self.assertEqual(proof('And Melchizedek,king of').html, 'And Melchizedek, king of')


class MarkerAndFixTests(SimpleTestCase):
    def test_dead_marker_removed_known_kept(self):
        html = 'seed' + marker('Gen-1-29-10', 2) + ' which' + marker('1-29-52b', '52b')
        r = proof(html, known_notes={'1-29-52b'})
        self.assertEqual(r.html, 'seed which' + marker('1-29-52b', '52b'))

    def test_book_qualified_links_left_alone(self):
        html = 'x<a class="sdfootnoteanc" href="?footnote=2-4-8&amp;book=Mat"><sup>8</sup></a> y'
        self.assertEqual(proof(html, known_notes=set()).html, html)

    def test_by_hand_fix_only_in_its_verse(self):
        text = 'Bonded-one, Heel. and I am saying, Behold-me.'
        self.assertEqual(proof(text, 31, 11).html, 'Bonded-one, “Heel.” And I am saying, “Behold-me.”')
        self.assertEqual(proof(text, 31, 12).html, text)
