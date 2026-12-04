"""
Every NT occurrence of a Greek Strong's number: the counts behind the small bar beside "Strongs N"
in the interlinear, and the public word page /word/greek/<N>/ that lists the verses.

Both read rbt_greek.strongs_greek (the interlinear's words), which has no index on strongs, and the
reader is scraped continuously, so a scan happens at most once per number per cache period.
"""
import math
import re
from collections import Counter

from bs4 import BeautifulSoup
from django.core.cache import cache
from django.db import connection

from search.greek_variants import _MARKS

CACHE_SECONDS = 7 * 24 * 60 * 60
COUNTS_KEY = 'nt_strongs_counts_v1'
VERSES_KEY = 'nt_strongs_verses_v1_{}'
_counts = None


def strongs_counts():
    """{'2424': 917, ...}: how many interlinear words carry each Strong's number."""
    global _counts
    if _counts is None:
        counts = cache.get(COUNTS_KEY)
        if counts is None:
            with connection.cursor() as cursor:
                cursor.execute('SELECT strongs, COUNT(*) FROM rbt_greek.strongs_greek GROUP BY strongs')
                counts = {str(s).strip(): n for s, n in cursor.fetchall() if s and str(s).strip()}
            cache.set(COUNTS_KEY, counts, CACHE_SECONDS)
        _counts = counts
    return _counts


def occurrence_bar(strongs):
    """(count, bar width in %) for a Strong's number, or None. The bar is on a log scale, so a word
    found twice still shows and the article (some 20,000 times) does not flatten the rest."""
    number = re.sub(r'[^0-9]', '', str(strongs or '')).lstrip('0')
    counts = strongs_counts()
    count = counts.get(number)
    if not count:
        return None
    most = max(counts.values())
    return count, max(6, round(100 * math.log(count + 1) / math.log(most + 1)))


def occurrence_link(strongs, href=None):
    """The count and bar as a link to the word's occurrences page ('' when the number is unknown)."""
    bar = occurrence_bar(strongs)
    if not bar:
        return ''
    count, width = bar
    number = re.sub(r'[^0-9]', '', str(strongs)).lstrip('0')
    href = href or f'/word/greek/{number}/'
    title = f'{count:,} {"occurrence" if count == 1 else "occurrences"} in the New Testament'
    return (f'<a class="nt-occ" href="{href}" title="{title}" aria-label="{title}">'
            f'<span class="nt-occ-bar"><span style="width: {width}%"></span></span>'
            f'<span class="nt-occ-n">{count:,}</span></a>')


def _plain(word):
    return _MARKS.sub('', word or '').strip(' ,.;·:')


def strongs_verses(strongs):
    """
    The verses an NT Strong's number occurs in, in canon order: [{'ref': 'Mat.1.1', 'book': 'Mat',
    'chapter': 1, 'verse': 1, 'forms': ['Ἰησοῦ'], 'glosses': ['of Jesus'], 'count': 1}], or [].
    """
    number = re.sub(r'[^0-9]', '', str(strongs or '')).lstrip('0')
    if not number:
        return []
    key = VERSES_KEY.format(number)
    verses = cache.get(key)
    if verses is not None:
        return verses
    with connection.cursor() as cursor:
        cursor.execute('SELECT verse, lemma, english FROM rbt_greek.strongs_greek '
                       'WHERE strongs = %s ORDER BY id', [number])
        rows = cursor.fetchall()
    verses, by_ref = [], {}
    for token, lemma, english in rows:
        ref = token.rsplit('-', 1)[0]
        try:
            book, chapter, verse = ref.split('.')
            chapter, verse = int(chapter), int(verse)
        except ValueError:
            continue
        entry = by_ref.get(ref)
        if entry is None:
            entry = by_ref[ref] = {'ref': ref, 'book': book, 'chapter': chapter, 'verse': verse,
                                   'forms': [], 'glosses': [], 'count': 0}
            verses.append(entry)
        entry['count'] += 1
        form, gloss = _plain(lemma), (english or '').replace('\xa0', ' ').strip()
        if form and form not in entry['forms']:
            entry['forms'].append(form)
        if gloss and gloss not in entry['glosses']:
            entry['glosses'].append(gloss)
    cache.set(key, verses, CACHE_SECONDS)
    return verses


def form_summary(verses):
    """[(form, count)] of the word's forms, most frequent first."""
    counts = Counter()
    for entry in verses:
        for form in entry['forms']:
            counts[form] += 1
    return counts.most_common()


_KEEP_TAGS = {'span', 'strong', 'b', 'em', 'i'}
_DROP_TAGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'img', 'video', 'iframe', 'script', 'style', 'sup'}
_COLOR = re.compile(r'^\s*color\s*:\s*(#[0-9a-fA-F]{3,6}|[a-z]+)\s*;?\s*$')


def verse_text_html(rbt_html):
    """A verse's RBT English for a list: the verse text only (no section headings, pictures, video
    or footnote marks), keeping the coloured names and bold, and no other markup."""
    soup = BeautifulSoup(rbt_html or '', 'html.parser')
    for tag in soup.find_all(class_='tooltip-container'):
        tag.decompose()
    for tag in soup.find_all('a', class_='sdfootnoteanc'):
        tag.decompose()
    for tag in soup.find_all(_DROP_TAGS):
        tag.decompose()
    for tag in soup.find_all(True):
        if tag.name not in _KEEP_TAGS or (tag.name == 'i' and tag.get('class')):
            tag.unwrap()
            continue
        style = tag.get('style', '')
        tag.attrs = {}
        if tag.name == 'span' and _COLOR.match(style or ''):
            tag['style'] = 'color: ' + _COLOR.match(style).group(1)
    return str(soup).strip()
