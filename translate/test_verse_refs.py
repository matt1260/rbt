"""Going to a typed verse in the editors (translate/verse_refs.py, the "Go" boxes)."""
from unittest import mock

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from search.views import utils  # noqa: F401  (loads the view modules in their usual order)
from translate import ot_editor, verse_refs, views
from translate.translator import book_abbreviations, convert_book_name

VERSES = {('1 Peter', '1'): 25, ('John', '3'): 36, ('Genesis', '1'): 31, ('Isaiah', '28'): 29, ('Titus', '2'): 15,
          ('Psalms', '119'): 176, ('1 Peter', '3'): 22, ('Jude', '1'): 25}


def _verses(book, chapter):
    return [str(n) for n in range(1, VERSES.get((book, chapter), 0) + 1)]


class ResolveBookTests(SimpleTestCase):
    def test_every_stored_name_and_code(self):
        for name, code in book_abbreviations.items():
            for typed in (name, name.lower(), name.upper(), code, code.lower()):
                self.assertEqual(verse_refs.resolve_book(typed), convert_book_name(code), typed)

    def test_typed_forms(self):
        for typed, book in {
            '1 peter': '1 Peter', '1peter': '1 Peter', ' 1  Pet. ': '1 Peter', 'I Peter': '1 Peter', '1st peter': '1 Peter',
            'first john': '1 John', 'iii john': '3 John', 'II Kings': '2 Kings', '2 cor': '2 Corinthians',
            'ps': 'Psalms', 'psalm': 'Psalms', 'song of songs': 'Song of Solomon', 'isa': 'Isaiah', 'isaiah': 'Isaiah',
            'mt': 'Matthew', 'jn': 'John', 'phil': 'Philippians', 'philem': 'Philemon', 'jude': 'Jude',
            'judg': 'Judges', 'gene': 'Genesis', 'rev': 'Revelation',
        }.items():
            self.assertEqual(verse_refs.resolve_book(typed), book, typed)

    def test_unknown_or_ambiguous(self):
        for typed in ('', None, 'j', 'jo', 'peter', 'xyz', '4 john', '1'):
            self.assertIsNone(verse_refs.resolve_book(typed), typed)


@mock.patch('translate.verse_refs.chapter_verse_numbers', side_effect=_verses)
class FindVerseTests(SimpleTestCase):
    def test_fields_and_whole_references(self, _):
        self.assertEqual(verse_refs.find_verse('1 peter', '1', '1'), ('1 Peter', '1', '1', ''))
        self.assertEqual(verse_refs.find_verse('1 peter 3:4', '1', '1'), ('1 Peter', '3', '4', ''))
        self.assertEqual(verse_refs.find_verse('1pet3.4'), ('1 Peter', '3', '4', ''))
        self.assertEqual(verse_refs.find_verse('john 3', '9', '9'), ('John', '3', '1', ''))
        self.assertEqual(verse_refs.find_verse('jude', '', ''), ('Jude', '1', '1', ''))
        self.assertEqual(verse_refs.find_verse('Genesis 1:1-3'), ('Genesis', '1', '1', ''))

    def test_problems(self, _):
        self.assertIn('Did you mean 1 Peter?', verse_refs.find_verse('1 petr', '1', '1')[3])
        self.assertIn('ends at verse 25', verse_refs.find_verse('1 peter', '1', '26')[3])
        self.assertIn('has no chapter 9', verse_refs.find_verse('1 peter', '9', '1')[3])
        for bad in ('', '12', None):
            self.assertTrue(verse_refs.find_verse(bad, '1', '1')[3])
        self.assertTrue(verse_refs.find_verse('john', 'x', '1')[3])


@mock.patch('translate.verse_refs.chapter_verse_numbers', side_effect=_verses)
class GoToVerseTests(SimpleTestCase):
    def _request(self, method, path, data):
        request = getattr(RequestFactory(), method)(path, data)
        request.user = mock.Mock(is_authenticated=True)
        request.session = {}
        return request

    def _go(self, book, chapter='1', verse='1', path='/translate/edit/'):
        return views.edit(self._request('post', path, {
            'from_book': 'Titus', 'from_chapter': '2', 'from_verse': '5',
            'book': book, 'chapter': chapter, 'verse_input': verse}))

    def test_go_box_opens_the_right_editor(self, _):
        self.assertEqual(self._go('1 peter').url, '/translate/edit/?book=1%20Peter&chapter=1&verse=1')
        self.assertEqual(self._go('john', '3', '16', '/edit/').url, '/edit/?book=John&chapter=3&verse=16')
        self.assertEqual(self._go('genesis').url, '/translate/ot/?book=Genesis&chapter=1&verse=1')
        self.assertEqual(self._go('isa', '28', '16').url, '/translate/ot/?book=Isaiah&chapter=28&verse=16')

    def test_a_verse_that_does_not_exist_stays_put(self, _):
        with mock.patch.object(views, 'get_context', side_effect=lambda *ref: {'ref': ref}), \
                mock.patch.object(views, '_apply_gemini_preferences', side_effect=lambda r, c: c), \
                mock.patch.object(views, 'render', side_effect=lambda r, t, c=None: HttpResponse(f'{t} {c}')):
            page = self._go('1 petr').content.decode()
        self.assertIn('edit_nt_verse.html', page)
        self.assertIn("('Titus', '2', '5')", page)
        self.assertIn('Did you mean 1 Peter?', page)

    def test_links_to_old_testament_verses_open_the_ot_editor(self, _):
        for book in ('Genesis', 'isaiah'):
            response = views.edit(self._request('get', '/edit/', {'book': book, 'chapter': '1', 'verse': '1'}))
            self.assertEqual(response.url, f'/translate/ot/?book={book.title()}&chapter=1&verse=1')

    def test_ot_editor_sends_nt_references_on(self, _):
        for query in ({'q': '1 peter 1:1'}, {'book': '1Peter', 'chapter': '1', 'verse': '1'}):
            response = ot_editor.ot_editor(self._request('get', '/translate/ot/', query))
            self.assertEqual(response.url, '/translate/edit/?book=1%20Peter&chapter=1&verse=1')

    def test_ot_editor_stays_put_on_a_bad_reference(self, _):
        with mock.patch.object(ot_editor, 'execute_query', return_value=None):
            location = ot_editor._resolve_location(
                self._request('get', '/translate/ot/', {'q': 'isaih 99:1', 'at': 'Isaiah 28:16'}))
        self.assertEqual(location[:3], ('Isaiah', '28', '16'))
        self.assertIn('Did you mean Isaiah?', location[4])
