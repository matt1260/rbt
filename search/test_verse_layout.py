"""search/verse_layout.py: which verses end a chapter line with <br>.

    python manage.py test search.test_verse_layout
"""
from django.test import SimpleTestCase

from search.verse_layout import verse_close


class VerseCloseTests(SimpleTestCase):
    def test_plain_verse_gets_a_break(self):
        self.assertEqual(verse_close('He was within the Order.'), '<br>')
        self.assertEqual(verse_close(''), '<br>')

    def test_colour_and_editor_spans_get_a_break(self):
        # John 1:9 after an inline edit: rbt-run wrappers used to make verse 10 run on.
        john_1_9 = ('<span class="rbt-run">The Real/True One which is illuminating every <span style="color: blue;">human</span>'
                    '<span class="rbt-run" data-pm-slice="1 1 []"> was the Daylight.</span></span>')
        self.assertEqual(verse_close(john_1_9), '<br>')
        self.assertEqual(verse_close('of <span style="color: blue;">these,</span>'), '<br>')

    def test_poetry_line_gets_none(self):
        self.assertEqual(verse_close('mega things, <span class="poetry-indent">and the Name of himself is a holy one!</span>'), '')
        self.assertEqual(verse_close('<span class="poetry-indent">the <span style="color: blue;">Name</span></span>\n'), '')
        self.assertEqual(verse_close('<span style="display: block; margin-left: 20px">a line</span>'), '')

    def test_poetry_earlier_in_the_verse_does_not_count(self):
        self.assertEqual(verse_close('<span class="poetry-indent">a line</span> then <span style="color: blue;">him</span>'), '<br>')


class LiteralStandinTests(SimpleTestCase):
    def test_how_much_of_a_chapter_is_the_hebrew_literal(self):
        from search.templatetags.custom_tags import literal_standin
        verse = '<span class="verse_ref"></span>word for word'
        literal = '<div class="rbt-wfw-literal"><span class="verse_ref"></span>literal</div>'
        self.assertEqual([literal_standin(h) for h in (None, verse, literal * 2, literal + verse)], ['', '', 'all', 'some'])
