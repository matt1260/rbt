"""
The verse numbers of one chapter, for the verse strip: every verse of the chapter one click away,
on the public verse page (search/templates/verse.html) and the NT verse editor
(translate/templates/edit_nt_verse.html). The OT editor has its own copy (translate/ot_editor.py).

One indexed query per chapter, cached for a day: the reader is scraped continuously, so a verse
request must not pay for it.
"""
import logging

from django.core.cache import cache

from search.db_utils import execute_query, safe_cache_set
from translate.translator import book_abbreviations, new_testament_books

CACHE_SECONDS = 24 * 3600
CACHE_VERSION = 1


def chapter_verse_numbers(book, chapter, reader=False):
    """['1', '2', ...] for a chapter in reading order; [] when the chapter is unknown. An Old Testament
    chapter is numbered as old_testament.ot's chapter and verse columns have it (the OT editor's
    numbering), or with reader=True as the reader has it, from the verse's ref: in Joel the columns
    have four chapters and the reader three (Joel 4:6 is Joe.3.6)."""
    code = book_abbreviations.get(book) or book_abbreviations.get(book.replace(' ', '')) or book
    key = f'chapter_verses:v{CACHE_VERSION}:{"reader:" if reader else ""}{code}:{chapter}'
    numbers = cache.get(key)
    if numbers is not None:
        return numbers
    try:
        if book in new_testament_books or book.replace(' ', '') in new_testament_books:
            rows = execute_query(
                "SELECT startverse FROM new_testament.nt WHERE book = %s AND chapter = %s ORDER BY nt_id;",
                (code, int(chapter)), fetch='all') or []
        elif reader:
            rows = execute_query(
                "SELECT split_part(ref, '.', 3) FROM old_testament.ot "
                "WHERE book = %s AND split_part(ref, '.', 2) = %s ORDER BY id;",
                (code, str(chapter)), fetch='all') or []
        else:
            rows = execute_query(
                "SELECT verse FROM old_testament.ot WHERE book = %s AND chapter = %s ORDER BY id;",
                (code, str(chapter)), fetch='all') or []
    except Exception:
        logging.exception('chapter_verse_numbers failed for %s %s', book, chapter)
        return []
    numbers, seen = [], set()
    for (value,) in rows:
        number = str(value).strip()
        if number.isdigit() and number not in seen:
            seen.add(number)
            numbers.append(number)
    if numbers:  # an empty answer is usually a failed query (execute_query returns None): retry next time
        safe_cache_set(key, numbers, CACHE_SECONDS)
    return numbers


def verse_strip(book, chapter, current, href_for):
    """[(number, href, is current)] for the strip; href_for(number) builds each link."""
    current = str(current).strip()
    return [(n, href_for(n), n == current) for n in chapter_verse_numbers(book, chapter, reader=True)]
