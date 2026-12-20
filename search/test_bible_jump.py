"""The verse page's "go to" picker: static/data/bible-index.json and the header include."""
import json
import os

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from search.seo_utils import slug_to_book

INDEX = os.path.join(settings.BASE_DIR, 'static', 'data', 'bible-index.json')


class BibleIndexTests(SimpleTestCase):
    def setUp(self):
        with open(INDEX, encoding='utf-8') as handle:
            self.books = json.load(handle)

    def test_every_book_with_its_chapters(self):
        self.assertEqual(len(self.books), 66)
        self.assertEqual(sum(len(b['v']) for b in self.books), 1189)
        self.assertEqual([b['slug'] for b in self.books[:2]], ['genesis', 'exodus'])
        self.assertEqual(self.books[39]['slug'], 'matthew')
        self.assertEqual({b['t'] for b in self.books[:39]}, {'ot'})
        for book in self.books:
            self.assertTrue(slug_to_book(book['slug']), book['slug'])     # every slug is a reader URL
            self.assertTrue(all(n > 0 for n in book['v']), book['slug'])

    def test_reader_numbering(self):
        by_slug = {b['slug']: b['v'] for b in self.books}
        self.assertEqual(by_slug['genesis'][0], 31)
        self.assertEqual(by_slug['psalms'][2], 9)          # Hebrew numbering: the title is verse 1
        self.assertEqual(len(by_slug['joel']), 3)          # Joel and Malachi use the English chapters
        self.assertEqual(len(by_slug['malachi']), 4)
        self.assertEqual(by_slug['luke'][2], 38)


class PickerTemplateTests(SimpleTestCase):
    def test_renders_the_current_reference(self):
        html = render_to_string('components/bible_jump.html', {
            'jump_label': 'Luke 3:3', 'jump_slug': 'luke', 'jump_chapter': 3, 'jump_verse': 3,
            'jump_prefix': '/es', 'jump_names': {'luke': 'Lucas'}})
        self.assertIn('<span>Luke 3:3</span>', html)
        self.assertIn('data-slug="luke" data-chapter="3" data-verse="3"', html)
        self.assertIn('data-prefix="/es"', html)
        self.assertIn('bible-index.json', html)
        self.assertIn('"luke": "Lucas"', html)
        self.assertIn('data-num="english" aria-pressed="false"', html)     # Hebrew/English verse numbers
