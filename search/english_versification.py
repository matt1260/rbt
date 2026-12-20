"""
Which English-numbered verse (LITV, Julia Smith) belongs beside an Old Testament verse of the reader.

The reader numbers verses as the Hebrew text does (Psalm titles are verses; Hosea 12:1 is English
11:12); LITV and Smith use the English numbers. search/data/english_versification.json lists the
reader verses whose English number differs; it is made by `manage.py build_english_versification`.
"""
import json
import os
from functools import lru_cache

from django.conf import settings

TABLE_PATH = os.path.join(settings.BASE_DIR, 'search', 'data', 'english_versification.json')


@lru_cache(maxsize=1)
def _table():
    try:
        with open(TABLE_PATH, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def english_reference(book, chapter, verse):
    """(chapter, verse) as strings in the English numbering, for a reader verse."""
    try:
        key = f'{int(chapter)}:{int(verse)}'
    except (TypeError, ValueError):
        return str(chapter), str(verse)
    entry = _table().get(book, {}).get(key)
    if not entry:
        return str(int(chapter)), str(int(verse))
    eng_chapter, eng_verse = entry.split(':', 1)
    return eng_chapter, eng_verse


def english_note(book, chapter, verse):
    """' <span class="lxx-ref">(Eng. 8:4)</span>' when the English number differs, else ''."""
    eng_chapter, eng_verse = english_reference(book, chapter, verse)
    try:
        same = (int(eng_chapter), int(eng_verse)) == (int(chapter), int(verse))
    except (TypeError, ValueError):
        same = True
    return '' if same else f' <span class="lxx-ref">(Eng. {eng_chapter}:{eng_verse})</span>'


def hebrew_reference(book, chapter, verse):
    """(chapter, verse) in the Hebrew numbering for a reader verse. The reader follows the Hebrew
    text except in four places where its verses were renumbered the English way (the inverse of
    search.library.reader_verse): Exodus 22:1-31, Isaiah 9:1-21, Joel 2:28-3:21, Malachi 4."""
    c, v = int(chapter), int(verse)
    if book == 'Exodus' and c == 22:
        return (21, 37) if v == 1 else (22, v - 1)
    if book == 'Isaiah' and c == 9:
        return (8, 23) if v == 1 else (9, v - 1)
    if book == 'Joel' and c == 2 and v >= 28:
        return 3, v - 27
    if book == 'Joel' and c == 3:
        return 4, v
    if book == 'Malachi' and c == 4:
        return 3, v + 18
    return c, v


def other_numbering(book, chapter, verse):
    """How the other tradition numbers a reader verse, when it differs: {'system': 'English' or
    'Hebrew', 'ref': '12:10', 'note': ...}, else None. Old Testament only."""
    try:
        c, v = int(chapter), int(verse)
    except (TypeError, ValueError):
        return None
    hc, hv = hebrew_reference(book, c, v)
    if (hc, hv) != (c, v):
        return {'system': 'Hebrew', 'ref': f'{hc}:{hv}',
                'note': f'The Hebrew text numbers this verse {hc}:{hv}; here the reader follows the English numbering.'}
    ec, ev = english_reference(book, c, v)
    if (int(ec), int(ev)) != (c, v):
        return {'system': 'English', 'ref': f'{ec}:{ev}',
                'note': f'English Bibles number this verse {ec}:{ev}; the reader follows the Hebrew text.'}
    return None
