"""
Verse references as an editor types them: "1 peter", "1pet", "ps", "first john", "gen 3:15".

The editors look books up by their exact names, so a name typed any other way has to be turned into
the site's own ("1 Peter") before it can be told which editor the verse belongs to.
"""
import difflib
import re
from urllib.parse import quote

from django.urls import reverse

from search.chapter_verses import chapter_verse_numbers
from translate.translator import book_abbreviations, convert_book_name, new_testament_books

# Forms that are neither a stored abbreviation nor the beginning of the book's name.
_EXTRA_NAMES = {
    'Genesis': 'gn', 'Exodus': 'ex', 'Leviticus': 'lv', 'Numbers': 'nm nb', 'Deuteronomy': 'dt',
    'Joshua': 'jsh', 'Judges': 'jg judg', 'Ruth': 'rt', '1 Samuel': '1sm', '2 Samuel': '2sm',
    '1 Kings': '1kgs', '2 Kings': '2kgs', '1 Chronicles': '1chron', '2 Chronicles': '2chron',
    'Psalms': 'ps pss psalm', 'Proverbs': 'prv', 'Ecclesiastes': 'qoh qoheleth',
    'Song of Solomon': 'song songofsongs sos canticles sng', 'Ezekiel': 'ezk', 'Joel': 'jl joe',
    'Amos': 'am', 'Obadiah': 'ob', 'Jonah': 'jnh', 'Nahum': 'nah', 'Matthew': 'mt', 'Mark': 'mk',
    'Luke': 'lk', 'John': 'jn jhn', 'Philippians': 'phil', 'Philemon': 'phlm philem',
    'James': 'jas jm', '1 Peter': '1pt', '2 Peter': '2pt', '1 John': '1jn 1jhn', '2 John': '2jn 2jhn',
    '3 John': '3jn 3jhn', '1 Timothy': '1tm', '2 Timothy': '2tm', 'Revelation': 'rv apocalypse',
}
_NUMERALS = (
    (r'(?:iii\b|third\b|3rd\b)', '3'), (r'(?:ii\b|second\b|2nd\b)', '2'), (r'(?:i\b|first\b|1st\b)', '1'),
)


def _key(text):
    """'1 Peter', '1peter', 'I Peter' and 'Peter_1' → '1peter'."""
    text = re.sub(r'[._\s]+', ' ', str(text or '').lower()).strip()
    for pattern, digit in _NUMERALS:
        text, found = re.subn(rf'^{pattern}\s*(?=[a-z])', digit, text)
        if found:
            break
    return re.sub(r'[^a-z0-9]', '', text)


def _build_index():
    names, full = {}, {}
    for name, code in book_abbreviations.items():
        book = convert_book_name(code)
        names[_key(name)] = names[_key(code)] = book
        full[_key(book)] = book
    for book, forms in _EXTRA_NAMES.items():
        for form in forms.split():
            names.setdefault(form, book)
    return names, full


_NAMES, _FULL = _build_index()


def resolve_book(text):
    """The site's name for a typed book ('1 peter' → '1 Peter'), or None."""
    key = _key(text)
    if key in _NAMES:
        return _NAMES[key]
    if len(key) < 2:
        return None
    starts = {book for name, book in _FULL.items() if name.startswith(key)}
    return starts.pop() if len(starts) == 1 else None


def is_new_testament(book):
    return book in new_testament_books


def _suggestion(text):
    close = difflib.get_close_matches(_key(text), list(_FULL), n=1, cutoff=0.6)
    return f' Did you mean {_FULL[close[0]]}?' if close else ''


_REFERENCE = re.compile(r'^\s*(?P<book>.*?[a-z.])\s*(?:(?P<chapter>\d+)(?:\s*[:.,\s]\s*(?P<verse>\d+))?.*)?$', re.I | re.S)


def find_verse(book_text, chapter='', verse=''):
    """
    (book, chapter, verse, problem) for a typed verse. The book field may hold the whole
    reference ('1 peter 3:4'); it then wins over the chapter and verse fields. A missing chapter or
    verse is 1. When there is no such verse, problem says so and the rest is None.
    """
    book_text = str(book_text or '').strip()
    match = _REFERENCE.match(book_text)
    if not match:
        return None, None, None, f'No book matches “{book_text}”.' if book_text else 'Type a book to go to.'
    name = match['book']
    if match['chapter']:
        chapter, verse = match['chapter'], match['verse'] or ''
    book = resolve_book(name)
    if not book:
        return None, None, None, f'No book matches “{name}”.{_suggestion(name)}'
    chapter, verse = (str(value or '').strip() or '1' for value in (chapter, verse))
    if not (chapter.isdecimal() and verse.isdecimal()):
        return None, None, None, f'{book} {chapter}:{verse} is not a verse.'
    chapter, verse = str(int(chapter)), str(int(verse))
    verses = chapter_verse_numbers(book, chapter)
    if not verses:
        return None, None, None, f'{book} has no chapter {chapter}.'
    if verse not in verses:
        end = f'; it ends at verse {verses[-1]}' if int(verse) > int(verses[-1]) else ''
        return None, None, None, f'{book} {chapter} has no verse {verse}{end}.'
    return book, chapter, verse, ''


def editor_url(book, chapter, verse, nt_path='/translate/edit/'):
    """The editor a verse is edited in: Old Testament books, Genesis included, have the OT editor."""
    path = nt_path if is_new_testament(book) else reverse('ot_editor')
    return f'{path}?book={quote(str(book))}&chapter={quote(str(chapter))}&verse={quote(str(verse))}'
