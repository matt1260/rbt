from django.test import SimpleTestCase

from translate.highlight_colours import normalize_html, other_colours


class NormalizeHighlightTests(SimpleTestCase):
    def test_exact_blue_spellings_become_blue(self):
        html = 'Honor ("Timothy") and <span style="color: #0000ff;">Desirable</span> ("Erastus"), <span style="color: rgb(0, 0, 255);">two</span>'
        new, changes = normalize_html(html)
        self.assertEqual(new, 'Honor ("Timothy") and <span style="color: blue;">Desirable</span> ("Erastus"), <span style="color: blue;">two</span>')
        self.assertEqual(changes, [('#0000ff', 'blue'), ('rgb(0, 0, 255)', 'blue')])

    def test_magenta_spellings_and_near_pinks(self):
        new, _ = normalize_html('<span style="color: rgb(255, 0, 170);">a</span> <span style="color:#FF1493">b</span> <span style="color: #ff00ff;">c</span>')
        self.assertEqual(new, '<span style="color: #ff00aa;">a</span> <span style="color:#ff00aa">b</span> <span style="color: #ff00aa;">c</span>')

    def test_standard_forms_and_other_colours_are_untouched(self):
        html = '<span style="color: blue;">x</span><span style="color: #ff00aa;">y</span><span style="color: #000000;">z</span><span style="background-color: #0000ff;">w</span>'
        self.assertEqual(normalize_html(html), (html, []))
        self.assertEqual(other_colours(html), ['#000000'])

    def test_font_tags_become_spans(self):
        new, changes = normalize_html('in <font color="#ff32cc">themselves</font>, <font face="x">kept</font>')
        self.assertEqual(new, 'in <span style="color: #ff00aa;">themselves</span>, <font face="x">kept</font>')
        self.assertEqual(changes, [('<font color="#ff32cc">', '#ff00aa')])

    def test_note_commentary_keeps_its_pinks_but_exact_spellings_are_fixed(self):
        html = ('<div class="tooltip-container"><img src="a.jpg"><div class="tooltip"><p><span style="color: #FF1493;">Adamah</span> '
                '<span style="color: #0000ff;">x</span></p></div></div> after <span style="color:#ff1493">y</span>')
        new, _ = normalize_html(html)
        self.assertIn('<span style="color: #FF1493;">Adamah</span>', new)
        self.assertIn('<span style="color: blue;">x</span>', new)
        self.assertIn('after <span style="color:#ff00aa">y</span>', new)

    def test_other_attributes_stay(self):
        new, _ = normalize_html('<span class="k" style="font-weight: bold; color: #0000FF" data-x="1">a</span>')
        self.assertEqual(new, '<span class="k" style="font-weight: bold; color: blue" data-x="1">a</span>')
