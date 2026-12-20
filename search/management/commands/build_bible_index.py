"""
Write static/data/bible-index.json: every book in reader order with its URL slug and the number of
verses in each chapter, for the verse page's "go to" picker.

The counts come from the reader's own tables (old_testament.hebrewdata refs, new_testament.nt), so they
follow the reader's numbering (Hebrew, except where hebrewdata was converted: Exodus 21-22, Isaiah 8-9,
Joel, Malachi). Re-run if a chapter's verses are ever renumbered.
"""
import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from search.seo_utils import book_to_slug
from translate.translator import convert_book_name

# hebrewdata codes convert_book_name does not know
BOOK_CODES = {'Joe': 'Joel', 'Nah': 'Nahum'}
NT_ORDER = ['Mat', 'Mar', 'Luk', 'Joh', 'Act', 'Rom', '1Co', '2Co', 'Gal', 'Eph', 'Php', 'Col', '1Th',
            '2Th', '1Ti', '2Ti', 'Tit', 'Phm', 'Heb', 'Jam', '1Pe', '2Pe', '1Jo', '2Jo', '3Jo', 'Jud', 'Rev']
OUTPUT = os.path.join(settings.BASE_DIR, 'static', 'data', 'bible-index.json')


def _chapters(rows):
    """[(book, chapter, verses)] -> {book: [verses in chapter 1, chapter 2, ...]}"""
    books = {}
    for book, chapter, verses in rows:
        counts = books.setdefault(book, [])
        while len(counts) < chapter:
            counts.append(0)
        counts[chapter - 1] = verses
    return books


def _english(book, counts):
    """The English numbering of an OT book, where it differs from the reader's, for the picker's
    English mode: 'ev' = verses per English chapter, 'e' = {English 'c:v': reader 'c:v'}."""
    from search.english_versification import english_reference, hebrew_reference
    eng_of = {}
    for c, n in enumerate(counts, 1):
        for v in range(1, n + 1):
            hc, hv = hebrew_reference(book, c, v)
            if (hc, hv) != (c, v):              # the reader already numbers this verse the English way
                eng_of[(c, v)] = (c, v)
                continue
            ec, ev = english_reference(book, c, v)
            eng_of[(c, v)] = (int(ec), int(ev))
    to_reader = {}
    for reader, eng in eng_of.items():
        # several reader verses can share one English verse: Psalm titles (keep the last, the verse
        # itself) and Hebrew verses that English joins (keep the first)
        if eng not in to_reader or book == 'Psalms':
            to_reader[eng] = reader
    english_counts = []
    for (ec, ev) in eng_of.values():
        while len(english_counts) < ec:
            english_counts.append(0)
        english_counts[ec - 1] = max(english_counts[ec - 1], ev)
    out = {}
    diff = {f'{e[0]}:{e[1]}': f'{r[0]}:{r[1]}' for e, r in to_reader.items() if e != r}
    if diff:
        out['e'] = diff
    if english_counts != counts:
        out['ev'] = english_counts
    return out


class Command(BaseCommand):
    help = "Write static/data/bible-index.json (books, slugs and verse counts) for the verse page's picker."

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute(r"""
                SELECT split_part(ref, '.', 1) AS book, split_part(ref, '.', 2)::int AS chapter,
                       MAX(split_part(split_part(ref, '.', 3), '-', 1)::int) AS verses, MIN(id) AS first
                FROM old_testament.hebrewdata WHERE ref ~ '^\w+\.\d+\.\d+-'
                GROUP BY 1, 2 ORDER BY first""")
            ot_rows = cursor.fetchall()
            cursor.execute('SELECT book, chapter, MAX(startverse) FROM new_testament.nt '
                           'GROUP BY 1, 2 ORDER BY 1, 2')
            nt = _chapters(cursor.fetchall())
        ot_order = list(dict.fromkeys(row[0] for row in ot_rows))
        ot = _chapters(row[:3] for row in ot_rows)

        books = []
        for testament, order, counts in (('ot', ot_order, ot), ('nt', NT_ORDER, nt)):
            for code in order:
                if code not in counts:
                    raise CommandError(f'{code}: no verses found')
                name = convert_book_name(code) or BOOK_CODES.get(code)
                slug = book_to_slug(name or code)
                if not slug:
                    raise CommandError(f'{code}: no URL slug')
                if 0 in counts[code]:
                    raise CommandError(f'{code}: chapter {counts[code].index(0) + 1} has no verses')
                book = {'slug': slug, 'name': slug.replace('-', ' ').title().replace(' Of ', ' of '),
                        't': testament, 'v': counts[code]}
                if testament == 'ot':
                    book.update(_english(name or code, counts[code]))
                books.append(book)

        os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
        with open(OUTPUT, 'w', encoding='utf-8') as handle:
            json.dump(books, handle, ensure_ascii=False, separators=(',', ':'))
            handle.write('\n')
        chapters = sum(len(b['v']) for b in books)
        verses = sum(sum(b['v']) for b in books)
        self.stdout.write(f'{len(books)} books, {chapters} chapters, {verses} verses -> {OUTPUT}')
