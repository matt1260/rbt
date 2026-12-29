"""Data for the Translation Updates page (/updates/).

work_rhythm() turns the edit log into *times of work*, not numbers of saves. Every ten
minutes in which something was saved counts once, so a correction run across hundreds of
verses at once weighs the same as one verse saved by hand, and the picture cannot be
inflated by a script.
"""

import base64
import re
from collections import OrderedDict
from datetime import date, datetime, timedelta

from django.core.cache import cache

from search.db_utils import execute_query
from search.seo_utils import _get_verse_url, book_to_slug
from translate.translator import convert_book_name

RHYTHM_CACHE_KEY = 'updates_work_rhythm_v1'
SLOTS_PER_DAY = 144          # ten-minute stretches
DAY_STARTS_AT = 4            # 04:00 UTC: work after midnight belongs to the day before


def work_day(when):
    """The working day a moment belongs to; it runs from 04:00 to 04:00 UTC."""
    return (when - timedelta(hours=DAY_STARTS_AT)).date()


def day_start(day):
    return datetime(day.year, day.month, day.day, DAY_STARTS_AT)


def rhythm_from_slots(slots, today):
    """Year strips from ten-minute slot numbers (Unix time // 600)."""
    shift = DAY_STARTS_AT * 6
    days = {}
    for slot in slots:
        day_number, position = divmod(int(slot) - shift, SLOTS_PER_DAY)
        days.setdefault(date(1970, 1, 1) + timedelta(days=day_number), set()).add(position)
    if not days:
        return None

    years = []
    for year in range(min(days).year, today.year + 1):
        first, length = date(year, 1, 1), (date(year + 1, 1, 1) - date(year, 1, 1)).days
        bits = bytearray(length * SLOTS_PER_DAY // 8)
        worked = 0
        for offset in range(length):
            marks = days.get(first + timedelta(days=offset), ())
            worked += bool(marks)
            for position in marks:
                index = offset * SLOTS_PER_DAY + position
                bits[index // 8] |= 128 >> (index % 8)
        years.append({'year': year, 'days': length, 'worked': worked,
                      'bits': base64.b64encode(bytes(bits)).decode('ascii')})

    marks = sum(len(v) for v in days.values())
    return {
        'years': years,
        'first_day': min(days),
        'day_starts_at': DAY_STARTS_AT,
        'days_worked': len(days),
        'days_total': (max(today, max(days)) - min(days)).days + 1,
        'hours': round(marks / 6, -2),
    }


def work_rhythm(today=None):
    """Cached for 12 hours; None when the log cannot be read (the page shows without it)."""
    rhythm = cache.get(RHYTHM_CACHE_KEY)
    if rhythm is None:
        rows = execute_query(
            "SELECT DISTINCT floor(extract(epoch FROM date) / 600)::bigint FROM translation_updates",
            fetch='all',
        ) or []
        rhythm = rhythm_from_slots([r[0] for r in rows], today or work_day(datetime.now()))
        if rhythm:
            cache.set(RHYTHM_CACHE_KEY, rhythm, 12 * 60 * 60)
    return rhythm


def parse_month(value, today):
    """First day of the month asked for: 'YYYY-MM', or the older '?month=11' form,
    which means the latest November that has already begun. None if it makes no sense."""
    match = re.fullmatch(r'(?:(\d{4})-)?(\d{1,2})', (value or '').strip())
    if not match or not 1 <= int(match[2]) <= 12:
        return None
    month = int(match[2])
    year = int(match[1]) if match[1] else today.year - (month > today.month)
    return date(year, month, 1) if 1 <= year <= 9999 else None


def reference_link(reference):
    """URL of the verse a log entry is about, or None ('[]', 'Gospel of Judas Codex 33' …)."""
    reference = (reference or '').strip()
    dotted = re.match(r'^(\w+)\.(\d+)\.(\d+)', reference)
    if dotted:
        book = convert_book_name(dotted[1])
        chapter, verse = dotted[2], dotted[3]
    else:
        spaced = re.match(r'^(.+?)\s+(\d+):(\d+)', reference)
        if not spaced:
            return None
        book, chapter, verse = spaced.groups()
        if not book_to_slug(book):
            book = convert_book_name(book.replace('_footnotes', '').capitalize())
    if not book or not book_to_slug(book):
        return None
    return _get_verse_url('en', book, int(chapter), int(verse))


def group_updates(rows):
    """[(datetime, version, reference), …] → days, newest first, each with one line per kind
    of text and every reference once, with the number of times it was saved."""
    days = OrderedDict()
    for when, version, reference in sorted(rows, key=lambda r: r[0], reverse=True):
        worked = work_day(when)
        day = days.setdefault(worked, {'date': worked, 'count': 0, 'groups': OrderedDict()})
        day['count'] += 1
        reference = re.sub(r'\s+-\s+\S+$', '', reference or '').strip()
        if reference in ('', '[]'):
            continue
        refs = day['groups'].setdefault(version or 'Other', OrderedDict())
        refs[reference] = refs.get(reference, 0) + 1
    links = {}
    result = []
    for day in days.values():
        groups = []
        for version, refs in day['groups'].items():
            items = []
            for reference, times in refs.items():
                if reference not in links:
                    links[reference] = reference_link(reference)
                items.append({'reference': reference, 'times': times, 'url': links[reference]})
            groups.append({'version': version, 'shown': items[:40], 'more': items[40:]})
        result.append({'date': day['date'], 'count': day['count'], 'groups': groups})
    return result
