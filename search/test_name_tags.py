from django.test import SimpleTestCase

from search.name_tags import add_original, pair_html, tag_html, visible
from search.paraphrase import _keep_output_attr, prepare_source

PAUL = pair_html('Small One', ' ("Paul")', 'm')


class TagHtmlTests(SimpleTestCase):
    def tag(self, html):
        new, tagged, left = tag_html(html)
        self.assertEqual(sorted(visible(new).replace(' ', '')), sorted(visible(html).replace(' ', '')))
        return new, len(tagged), len(left)

    def test_a_coloured_name_and_its_original_become_a_pair(self):
        self.assertEqual(self.tag('And <span style="color: blue;">Small One</span> ("Paul") went'), (f'And {PAUL} went', 1, 0))

    def test_tagging_again_changes_nothing(self):
        self.assertEqual(self.tag(f'And {PAUL} went'), (f'And {PAUL} went', 0, 0))

    def test_an_uncoloured_name_is_left_for_the_caller(self):
        self.assertEqual(self.tag('And Small One ("Paul") went')[1:], (0, 1))

    def test_headings_and_notes_are_left_alone(self):
        html = '<h5><span style="color: blue;">Small One</span> ("Paul")</h5><div class="tooltip"><span style="color: blue;">Small One</span> ("Paul")</div>'
        self.assertEqual(self.tag(html), (html, 0, 0))

    def test_a_footnote_mark_goes_behind_the_pair(self):
        note = '<a class="sdfootnoteanc" href="?footnote=1-1-1"><sup>1</sup></a>'
        new = self.tag(f'<span style="color: blue;">Small One</span>{note} ("Paul") went')[0]
        self.assertEqual(new, f'{PAUL}{note} went')

    def test_brackets_and_quotes_of_other_languages(self):
        new = self.tag('<span style="color: #ff00aa;">la Titanide</span> (« l’Asie »),')[0]
        self.assertEqual(new, '<span class="rbt-name" style="color: #ff00aa;"><span class="name-rbt">la Titanide</span>'
                              '<span class="name-orig"> (« l’Asie »)</span></span>,')


class AddOriginalTests(SimpleTestCase):
    def test_the_whole_colour_span_becomes_the_pair(self):
        html = 'And <span style="color: blue;">Small One</span> went'
        self.assertEqual(add_original(html, html.index('One') + 3, 'Small One', 'Paul', 'm'), f'And {PAUL} went')

    def test_a_name_in_a_longer_coloured_phrase_keeps_that_colour(self):
        html = '<span style="color: blue;">Small One the messenger</span>'
        self.assertEqual(add_original(html, html.index('One') + 3, 'Small One', 'Paul', 'f'),
                         '<span style="color: blue;"><span class="rbt-name"><span class="name-rbt">Small One</span>'
                         '<span class="name-orig"> ("Paul")</span></span> the messenger</span>')


class ParaphraseKeepsNamesTests(SimpleTestCase):
    def test_the_model_sees_the_pairs(self):
        self.assertIn(PAUL, prepare_source([('1', f'{PAUL} went')])[0])

    def test_the_cleaner_keeps_the_classes(self):
        for name in ('rbt-name', 'name-rbt', 'name-orig'):
            self.assertEqual(_keep_output_attr('span', 'class', f'{name} other'), name)
