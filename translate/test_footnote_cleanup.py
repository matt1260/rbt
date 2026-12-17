from django.test import SimpleTestCase

from translate.footnote_cleanup import normalize, normalize_html, visible_text


class NormalizeFootnoteTests(SimpleTestCase):
    def assertClean(self, before, after):
        result = normalize(before)
        self.assertEqual(result.html, after)
        self.assertFalse(result.text_changed)
        # A second pass never changes anything more.
        self.assertEqual(normalize(result.html).html, after)

    def test_old_span_class_and_new_p_class_end_up_the_same(self):
        self.assertClean('<p><span class="rbt_footnote">Old style.</span></p>', '<p>Old style.</p>')
        self.assertClean('<p class="rbt_footnote">New style.</p>', '<p>New style.</p>')
        self.assertClean('<ul class="rbt_footnote"><li class="rbt_footnote">Item</li></ul>', '<ul><li>Item</li></ul>')

    def test_empty_header_from_the_add_form_is_removed_but_a_real_one_kept(self):
        self.assertClean('<p><span class="footnote_header"></span></p> <p class="rbt_footnote">Body.</p>', '<p>Body.</p>')
        self.assertClean('<p><span class="footnote_header">Title<br/></span></p> <p>Body.</p>',
                         '<p><span class="footnote_header">Title</span></p>\n<p>Body.</p>')

    def test_aside_wrapper_is_unwrapped_and_its_table_kept(self):
        html = ('<!-- note --><aside class="scholarly-footnote" style="font-family: Georgia; color: #2c3e50;">'
                '<p style="margin-bottom: 1rem;">Intro.</p><div style="overflow-x: auto;"><table style="width: 100%;">'
                '<thead><tr><th style="padding: 10px;">A</th></tr></thead><tbody><tr><td>1</td></tr></tbody></table></div>'
                '</aside>')
        self.assertClean(html, '<p>Intro.</p>\n<table style="width: 100%;"><thead><tr><th>A</th></tr></thead>'
                               '<tbody><tr><td>1</td></tr></tbody></table>')
        self.assertClean('<aside>Just a line.</aside>', '<p>Just a line.</p>')

    def test_browser_translation_popup_is_removed(self):
        html = ('<p>Note.</p><div class="simple-translate-system-theme" id="simple-translate"><div>'
                '<div class="simple-translate-panel" style="top: 0px"><p class="simple-translate-result">Nota.</p></div></div></div>')
        self.assertClean(html, '<p>Note.</p>')

    def test_paste_attributes_and_classes_are_dropped(self):
        self.assertClean('<p data-start="1" data-end="9" dir="ltr"><strong data-path-to-node="3">Bold</strong> text</p>',
                         '<p><strong>Bold</strong> text</p>')
        self.assertClean('<div class="flex flex-col w-full"><div class="break-words">Chat answer.</div></div>', '<p>Chat answer.</p>')

    def test_fonts_and_sizes_go_but_meaningful_styles_stay(self):
        self.assertClean('<p style="padding-left: 40px; font-size: 13px;">Indented <span style="color: #ff00aa;">pink</span></p>',
                         '<p style="padding-left: 40px;">Indented <span style="color: #ff00aa;">pink</span></p>')
        self.assertClean('<p>See <span style="font-variant: small-caps;">Pl.</span></p>',
                         '<p>See <span style="font-variant: small-caps;">Pl.</span></p>')

    def test_sized_hebrew_and_fonted_greek_words_get_their_class(self):
        self.assertClean('<p>The word <span style="font-size: 18pt;">התברכו</span> here.</p>',
                         '<p>The word <span class="hebrew">התברכו</span> here.</p>')
        self.assertClean('<p><span style="font-family: \'Times New Roman\',serif;">λόγος</span></p>',
                         '<p><span class="greek">λόγος</span></p>')
        self.assertClean('<p><span class="hebrew_footnote">אמן</span> and <span class="greek2">ἀμήν</span></p>',
                         '<p><span class="hebrew">אמן</span> and <span class="greek">ἀμήν</span></p>')

    def test_b_and_i_become_strong_and_em_but_icons_stay(self):
        self.assertClean('<p><b>B</b> <i>I</i></p>', '<p><strong>B</strong> <em>I</em></p>')
        html = '<div class="tooltip-container"><img src="x.png"/><i class="touch-indicator fas fa-hand-pointer"></i><div class="tooltip">Notes.</div></div>'
        self.assertEqual(normalize_html(html), html)

    def test_loose_text_double_breaks_and_trailing_breaks(self):
        self.assertClean('Loose text <strong>here</strong>.', '<p>Loose text <strong>here</strong>.</p>')
        self.assertClean('<p>One<br/><br/>Two<br/></p>', '<p>One</p>\n<p>Two</p>')
        self.assertClean('<p>Line one<br/>line two</p>', '<p>Line one<br/>line two</p>')

    def test_list_item_paragraphs_and_empty_paragraphs(self):
        self.assertClean('<ul><li><p>Item</p></li></ul><p>&nbsp;</p><p></p>', '<ul><li>Item</li></ul>')

    def test_spacing(self):
        self.assertClean('<p>&nbsp;Too  many\xa0 spaces&nbsp;</p>', '<p>Too many spaces</p>')
        self.assertClean('<p>Keep\xa0this</p>', '<p>Keep\xa0this</p>')

    def test_rendered_maths_is_left_alone_and_flagged(self):
        html = '<p>Formula <span class="katex"><span class="mord mathnormal" style="margin-right: 0.05em;">β</span></span></p>'
        result = normalize(html)
        self.assertIn('<span class="katex"><span class="mord mathnormal" style="margin-right: 0.05em;">β</span></span>', result.html)
        self.assertTrue(any('maths' in r for r in result.review))

    def test_clean_note_is_untouched(self):
        html = '<p><span class="footnote_header">Title</span></p>\n<p>Body with <a href="https://x.org" target="_blank">link</a>.</p>'
        result = normalize(html)
        self.assertFalse(result.changed)
        self.assertEqual(result.html, html)

    def test_visible_text_ignores_extension_junk(self):
        self.assertEqual(visible_text('<p>A</p><div id="simple-translate">B</div>'), 'A')


class HouseStyleTests(SimpleTestCase):
    """The house form static/rbt-notes.css draws (headings, quotations, figures, scripts)."""

    def assertClean(self, before, after):
        result = normalize(before)
        self.assertEqual(result.html, after)
        self.assertFalse(result.text_changed)
        self.assertEqual(normalize(result.html).html, after)

    def test_heading_levels(self):
        self.assertClean('<h2>Section</h2><p>Text.</p><h5>Sub</h5><p>More.</p>',
                         '<h3>Section</h3>\n<p>Text.</p>\n<h4>Sub</h4>\n<p>More.</p>')

    def test_title_split_into_pieces_is_joined_and_kept_first(self):
        self.assertClean('<p class="rbt_footnote"><span class="footnote_header">To</span> '
                         '<span class="footnote_header">Speak</span></p><p>Body.</p>',
                         '<p><span class="footnote_header">To Speak</span></p>\n<p>Body.</p>')

    def test_title_running_into_text_gets_its_own_line(self):
        self.assertClean('<p><span class="footnote_header">Title</span> Body starts here.</p>',
                         '<p><span class="footnote_header">Title</span></p>\n<p>Body starts here.</p>')

    def test_later_title_line_and_bold_line_become_section_headings(self):
        self.assertClean('<p><span class="footnote_header">Title</span></p><p>Body.</p>'
                         '<p><span class="footnote_header">Second part</span></p><p>More.</p>'
                         '<p><strong>The Mystery of ברא</strong></p><p>Text.</p>',
                         '<p><span class="footnote_header">Title</span></p>\n<p>Body.</p>\n<h3>Second part</h3>\n'
                         '<p>More.</p>\n<h3>The Mystery of <span class="hebrew">ברא</span></h3>\n<p>Text.</p>')

    def test_bold_lines_that_are_not_headings_stay(self):
        # A sentence, a lead-in, a Hebrew-only line, and a bold last line are not headings.
        for html in ('<p>A.</p><p><strong>This is a sentence.</strong></p><p>B.</p>',
                     '<p>A.</p><p><strong>Examples:</strong></p><p>B.</p>',
                     '<p>A.</p><p><strong>Closing words</strong></p>'):
            self.assertNotIn('<h3>', normalize(html).html)

    def test_lone_picture_becomes_a_figure(self):
        self.assertClean('<p>Text.</p><center><img src="https://x.org/a.jpg">&nbsp;</center><p>More.</p>',
                         '<p>Text.</p>\n<figure><img src="https://x.org/a.jpg"/></figure>\n<p>More.</p>')
        self.assertClean('<p><img src="https://x.org/a.jpg" style="display: block; margin-left: auto; margin-right: auto;" width="200"></p>',
                         '<figure><img src="https://x.org/a.jpg" width="200"/></figure>')

    def test_picture_within_text_keeps_centring_as_a_class(self):
        self.assertClean('<p>Before <img src="https://x.org/a.png" style="display: block; margin-left: auto;"> after</p>',
                         '<p>Before <img class="img-center" src="https://x.org/a.png"/> after</p>')

    def test_rbt_colours_are_unified(self):
        self.assertClean('<p><span style="color: #fb37bb;">a</span> <span style="color: rgb(5, 0, 196);">b</span>'
                         ' <span style="color: #ff9900;">c</span></p>',
                         '<p><span style="color: #ff00aa;">a</span> <span style="color: blue;">b</span>'
                         ' <span style="color: #ff9900;">c</span></p>')

    def test_hebrew_and_greek_are_marked(self):
        self.assertClean('<p>Strong’s #203, <span lang="ar-SA">אָוֶן </span>on, from רֹאשׁ and ἐν ἀρχῇ, π.</p>',
                         '<p>Strong’s #203, <span class="hebrew">אָוֶן </span>on, from <span class="hebrew">רֹאשׁ</span>'
                         ' and <span class="greek">ἐν ἀρχῇ</span>, π.</p>')

    def test_indented_quotation_with_source_line(self):
        self.assertClean('<p>Lead.</p><p style="padding-left: 40px;">Who is this that obscures counsel?</p>'
                         '<p style="padding-left: 40px;">(Job 38:2 RBT)</p>',
                         '<p>Lead.</p>\n<blockquote><p>Who is this that obscures counsel?</p>'
                         '<p class="fn-cite">(Job 38:2 RBT)</p></blockquote>')

    def test_indented_examples_that_are_not_quotations_stay(self):
        html = '<p style="padding-left: 2em;"><strong>בְּרֵאשִׁית — Within the Origin.</strong></p><p>Text.</p>'
        self.assertNotIn('<blockquote>', normalize(html).html)

    def test_quotation_followed_by_its_reference(self):
        self.assertClean('<p>“A hope [miqveh] of Israel, his savior in time of trouble…” (Jer. 14:8 RBT)</p>',
                         '<blockquote><p>“A hope [miqveh] of Israel, his savior in time of trouble…” (Jer. 14:8 RBT)</p></blockquote>')
        # A paragraph that only starts with a quoted word is not a quotation.
        self.assertNotIn('<blockquote>', normalize('<p>“Dabar” is common: it appears 1144 times in many verses, see Gen 1:3.</p>').html)

    def test_paragraphs_holding_only_line_breaks_go(self):
        self.assertClean('<p>A.</p><p class="rbt_footnote"><br></p><br><p>B.</p>', '<p>A.</p>\n<p>B.</p>')

    def test_underlined_links(self):
        self.assertClean('<p><u><a href="https://x.org">ba’ar</a></u></p>', '<p><a href="https://x.org">ba’ar</a></p>')


    def test_running_text_in_a_hebrew_span_is_taken_out_and_its_hebrew_marked_again(self):
        # Genesis 2:4: English paragraphs wrapped (twice) in Hebrew spans showed at 1.44×.
        self.assertClean('<p><span class="hebrew"><span class="hebrew">And Deuteronomy says “not <strong>elah</strong>”.</span></span></p>',
                         '<p>And Deuteronomy says “not <strong>elah</strong>”.</p>')
        self.assertClean('<p><span class="hebrew"><span class="hebrew">לאלה שמיא</span> “to the elah” (Ezra 5:12)</span></p>',
                         '<p><span class="hebrew">לאלה שמיא</span> “to the elah” (Ezra 5:12)</p>')
        self.assertClean('<p><span class="hebrew"><span class="hebrew">ואשביעך ביהוה</span></span></p>',
                         '<p><span class="hebrew">ואשביעך ביהוה</span></p>')
        # A translation's prose is not Hebrew either.
        self.assertClean('<p><span class="hebrew">Второзаконие</span></p>', '<p>Второзаконие</p>')
        self.assertClean('<p>Word <span class="hebrew">אלה</span>.</p>', '<p>Word <span class="hebrew">אלה</span>.</p>')

    def test_relative_wordpress_links_go_to_the_article_on_www(self):
        self.assertClean('<p>See <a href="../../mighty-ones/">this</a>.</p>',
                         '<p>See <a href="https://www.realbible.tech/mighty-ones/" rel="noopener" target="_blank">this</a>.</p>')
        self.assertClean('<p><a href="/genesis/1/1/">Gen 1:1</a></p>', '<p><a href="/genesis/1/1/">Gen 1:1</a></p>')
        # Lexicon scans and old reader addresses go to the reader.
        self.assertClean('<p><a href="../lexicon/fuerst/fuerst_lex_0196.jpg">Fürst</a></p>',
                         '<p><a href="https://read.realbible.tech/lexicon/fuerst/fuerst_lex_0196.jpg" rel="noopener" target="_blank">Fürst</a></p>')
        self.assertClean('<p><a href="../edit/?book=Genesis&amp;chapter=3&amp;verse=10">Gen 3:10</a></p>',
                         '<p><a href="https://read.realbible.tech/genesis/3/10/">Gen 3:10</a></p>')
        self.assertClean('<p><a href="../?book=Song%20of%20Solomon&amp;chapter=8">Song 8</a></p>',
                         '<p><a href="https://read.realbible.tech/song-of-solomon/8/">Song 8</a></p>')

class ProofreadTests(SimpleTestCase):
    def test_listed_corrections(self):
        from translate.footnote_proofread import proofread
        html, changes = proofread('<p>An absract idea, see the the Strongs # 7225 and Strong\'s Hebrew #6256 (Feurst).</p>')
        self.assertEqual(html, '<p>An abstract idea, see the Strong’s #7225 and Strong’s #6256 (Fuerst).</p>')
        self.assertTrue(changes)

    def test_quotes_and_apostrophes(self):
        from translate.footnote_proofread import proofread
        html, _ = proofread('<p>He said "it\'s <em>here</em>" about the \'real\' one, אל\'</p>')
        self.assertEqual(html, '<p>He said “it’s <em>here</em>” about the ‘real’ one, אל\'</p>')
        # A lone mark before a transliteration is an elision, not an opening quote.
        self.assertEqual(proofread("<p>From 'achar; properly, behind.</p>")[0], '<p>From ’achar; properly, behind.</p>')

    def test_markup_is_untouched(self):
        from translate.footnote_proofread import proofread
        html = '<p><a href="https://x.org/a\'b">link</a></p>'
        self.assertEqual(proofread(html), (html, proofread(html)[1]))
        self.assertFalse(proofread(html)[1])

    def test_space_only_formatting_keeps_the_space(self):
        result = normalize('<p>Out of this were<em> </em>made vessels.</p>')
        self.assertEqual(result.html, '<p>Out of this were made vessels.</p>')
        self.assertFalse(result.text_changed)

    def test_title_pieces_with_a_separator(self):
        self.assertEqual(
            normalize('<p><span class="footnote_header">The Ark</span>⇒<span class="footnote_header">Wooden Chest</span></p><p>Body.</p>').html,
            '<p><span class="footnote_header">The Ark⇒Wooden Chest</span></p>\n<p>Body.</p>')
