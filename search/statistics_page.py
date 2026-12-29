"""Data for the statistics page (/statistics/) and for the figures the front page shows.

Progress is counted from the texts themselves, never from the edit log: the log also holds
footnotes, other books and entries without a reference.
"""

import re
from datetime import date, datetime

from django.core.cache import cache
from django.urls import reverse

from search.db_utils import execute_query
from search.seo_utils import book_to_slug
from search.updates_page import reference_link
from translate.translator import convert_book_name

PROGRESS_CACHE_KEY = 'statistics_progress_v2'
WORK_CACHE_KEY = 'statistics_work_v1'
CACHE_SECONDS = 60 * 60

# This many saves inside one minute is a correction run over many verses. No minute before
# October 2026 reaches it, so it separates those runs from verses saved one at a time.
BULK_PER_MINUTE = 20

_TEXT = "btrim(regexp_replace(regexp_replace(coalesce({col}, ''), '<[^>]*>', ' ', 'g'), '(&nbsp;|\\s)+', ' ', 'g'))"
# Some OT verses hold only a word or two left by a word replacement ("upon"): not a translation.
_SENTENCE = "array_length(string_to_array(" + _TEXT + ", ' '), 1) > 3"


# Verses the oldest manuscripts leave out. The Greek table keeps their numbers; they count
# only where they have been translated all the same.
_LATER_VERSES = (
    "('Mat',17,21),('Mat',18,11),('Mat',23,14),('Mar',7,16),('Mar',9,44),('Mar',9,46),('Mar',11,26),('Mar',15,28),"
    "('Luk',17,36),('Luk',23,17),('Joh',5,4),('Act',8,37),('Act',15,34),('Act',24,7),('Act',28,29),('Rom',16,24)")


def _shade(total, done, words):
    """Map shade of a chapter: 0 nothing, 1 the Hebrew literal only, 2 under half,
    3 half or more, 4 all but one or two verses, 5 all."""
    if done >= total > 0:
        return 5
    if done * 2 >= total > 0:
        return 4 if total - done <= 2 else 3
    if done:
        return 2
    return 1 if words else 0


def summarize_chapters(rows):
    """Rows (testament, book code, chapter, verses, translated, in the Hebrew literal only,
    numbers of the verses not translated), in Bible order → totals, testaments and books with
    their chapters."""
    testaments = []
    for testament, code, chapter, total, done, words, missing in rows:
        if not testaments or testaments[-1]['key'] != testament:
            testaments.append({'key': testament, 'total': 0, 'done': 0, 'words': 0, 'books': []})
        section = testaments[-1]
        if not section['books'] or section['books'][-1]['code'] != code:
            name = convert_book_name(code) or code
            section['books'].append({'code': code, 'name': name, 'slug': book_to_slug(name),
                                     'total': 0, 'done': 0, 'words': 0, 'chapters': []})
        book = section['books'][-1]
        shade = _shade(total, done, words)
        book['chapters'].append({
            'number': chapter, 'total': total, 'done': done, 'shade': shade,
            'missing': ' and '.join(str(v) for v in missing or ()) if shade == 4 else '',
            'url': reverse('chapter_seo_view', args=[book['slug'], chapter]) if book['slug'] else None,
        })
        for level in (section, book):
            level['total'] += total
            level['done'] += done
            level['words'] += words
    for level in testaments + [b for t in testaments for b in t['books']]:
        level['percent'] = percent(level['done'], level['total'])
    total, done = sum(t['total'] for t in testaments), sum(t['done'] for t in testaments)
    books = [b for t in testaments for b in t['books']]
    return {
        'testaments': testaments,
        'total': total,
        'done': done,
        'words': sum(t['words'] for t in testaments),
        'percent': round(100 * done / total, 2) if total else 0,
        'chapters_done': sum(c['shade'] == 5 for b in books for c in b['chapters']),
        'chapters_total': sum(len(b['chapters']) for b in books),
        'books_done': sum(b['done'] == b['total'] for b in books),
    }


def percent(done, total):
    """Whole percent that says 100 only when everything is done and 0 only when nothing is."""
    if not total or not done:
        return 0
    return 100 if done >= total else min(99, max(1, round(100 * done / total)))


def progress():
    """What is translated, by chapter. Cached for an hour.

    A verse of the OT counts when it has its word-for-word text (Genesis: rbt_reader). The
    Hebrew literal, which stands in for it in the reader, does not count.
    """
    data = cache.get(PROGRESS_CACHE_KEY)
    if data is None:
        def counts(done, literal, verse):
            return ("COUNT(*), COUNT(*) FILTER (WHERE " + done + "), "
                    "COUNT(*) FILTER (WHERE " + literal + " AND (" + done + ") IS NOT TRUE), "
                    "array_agg(" + verse + " ORDER BY " + verse + ") FILTER (WHERE (" + done + ") IS NOT TRUE) ")

        genesis = execute_query(
            "SELECT 'OT', 'Gen', chapter, " + counts(_SENTENCE.format(col='rbt_reader'), _SENTENCE.format(col='html'), 'verse')
            + "FROM public.genesis GROUP BY chapter ORDER BY chapter", fetch='all') or []
        hebrew = execute_query(
            "SELECT 'OT', book, chapter::int, " + counts(_SENTENCE.format(col='html'), _SENTENCE.format(col='literal'), 'verse::int')
            + "FROM old_testament.ot WHERE book <> 'Gen' GROUP BY book, chapter::int "
            "ORDER BY MIN(MIN(id)) OVER (PARTITION BY book), chapter::int", fetch='all') or []
        translated = _TEXT.format(col='rbt') + " <> ''"
        greek = execute_query(
            "SELECT 'NT', book, chapter, " + counts(translated, 'FALSE', 'startverse')
            + "FROM new_testament.nt WHERE " + translated + " OR (book, chapter, startverse) NOT IN (" + _LATER_VERSES + ") GROUP BY book, chapter "
            "ORDER BY MIN(MIN(canon_order)) OVER (PARTITION BY book), chapter", fetch='all') or []
        data = summarize_chapters(list(genesis) + list(hebrew) + list(greek))
        if genesis and hebrew and greek:
            cache.set(PROGRESS_CACHE_KEY, data, CACHE_SECONDS)
    return data


def _scale(highest):
    """(top of the axis, its gridlines) in round steps."""
    for step in (5, 10, 25, 50, 100, 200, 500, 1000, 2000, 5000, 10000):
        if highest <= step * 5:
            break
    count = max(1, -(-highest // step))
    top = step * count
    return top, [{'value': step * i, 'at': round(100 * i / count, 2)} for i in range(count + 1)]


def monthly_work(rows, today):
    """Rows ('YYYY-MM', saved one at a time, saved in runs, ten-minute stretches) → every
    month up to now, months without work included."""
    found = {r[0]: r for r in rows}
    if not found:
        return None
    first = min(found)
    year, month, months = int(first[:4]), int(first[5:7]), []
    while (year, month) <= (today.year, today.month):
        _, single, bulk, slots = found.get(f'{year}-{month:02d}', ('', 0, 0, 0))
        months.append({'date': date(year, month, 1), 'single': int(single or 0), 'bulk': int(bulk or 0),
                       'hours': round(slots / 6), 'current': (year, month) == (today.year, today.month)})
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    hours_top, hours_grid = _scale(max(m['hours'] for m in months))
    saves_top, saves_grid = _scale(max(m['single'] + m['bulk'] for m in months))
    for m in months:
        m['hours_h'] = round(100 * m['hours'] / hours_top, 2)
        m['single_h'] = round(100 * m['single'] / saves_top, 2)
        m['bulk_h'] = round(100 * m['bulk'] / saves_top, 2)
    return {'months': months, 'hours_grid': hours_grid, 'saves_grid': saves_grid}


def top_verses(rows, limit=20):
    """Rows (reference, saves) → the verses gone back to most, a verse's footnotes counted
    with the verse. Entries that are not a verse of the Bible are left out."""
    counts, names = {}, {}
    for reference, saves in rows:
        reference = re.sub(r'\s+-\s+\S+$', '', (reference or '').strip())
        url = reference_link(reference)
        if url:
            counts[url] = counts.get(url, 0) + saves
            if ':' in reference:
                names.setdefault(url, reference)
    ranked = sorted(counts.items(), key=lambda item: -item[1])
    ranked = [(url, saves) for url, saves in ranked if url in names][:limit]
    most = ranked[0][1] if ranked else 1
    return [{'reference': names[url], 'url': url, 'saves': saves, 'width': round(100 * saves / most, 1)}
            for url, saves in ranked]


def work():
    """Work by month and the verses gone back to most. Cached for an hour."""
    data = cache.get(WORK_CACHE_KEY)
    if data is None:
        months = execute_query(
            "SELECT to_char(minute, 'YYYY-MM'), SUM(n) FILTER (WHERE n < %s), SUM(n) FILTER (WHERE n >= %s), "
            "COUNT(DISTINCT floor(extract(epoch FROM minute) / 600)) "
            "FROM (SELECT date_trunc('minute', date) AS minute, COUNT(*) AS n FROM translation_updates "
            "WHERE date IS NOT NULL GROUP BY 1) AS minutes GROUP BY 1",
            (BULK_PER_MINUTE, BULK_PER_MINUTE), fetch='all') or []
        # "John 1:1 - Joh-3" is a footnote of John 1:1. The limit leaves room for entries that
        # are not a verse, which top_verses drops.
        references = execute_query(
            "SELECT regexp_replace(btrim(reference), '\\s+-\\s+\\S+$', ''), COUNT(*) FROM translation_updates "
            "WHERE reference <> '' AND reference <> '[]' GROUP BY 1 ORDER BY 2 DESC LIMIT 200", fetch='all') or []
        data = {'by_month': monthly_work(months, datetime.now().date()), 'verses': top_verses(references)}
        if months:
            cache.set(WORK_CACHE_KEY, data, CACHE_SECONDS)
    return data
