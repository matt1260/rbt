"""
Every occurrence of a Strong's number: the counts behind the small bar beside the Strong's number
in the NT and OT interlinears, and the public word pages /word/greek/<N>/ and /word/hebrew/<N>/.

NT words come from rbt_greek.strongs_greek (no index on strongs); OT words from
old_testament.hebrewdata, whose strongs field holds every morpheme of a word
('H9003=ב=in/H7225=רֵאשִׁית=first'). The reader is scraped continuously, so the counts and each
word's verse list are cached: a scan happens at most once per number per cache period.
"""
import math
import re
from collections import Counter

from bs4 import BeautifulSoup
from django.core.cache import cache
from django.db import connection

from search.db_utils import safe_cache_set
from search.greek_variants import _MARKS

CACHE_SECONDS = 7 * 24 * 60 * 60
LANGUAGES = ('greek', 'hebrew')
# OT prefixes, suffixes and typographic marks (H9000-H9018: ו, ב, ה, sof pasuq …) have no page or
# bar of their own; the word they are attached to carries it.
HEBREW_PARTICLES = range(9000, 10000)
_counts = {}


def _number(strongs):
    """'H0430', '2424', 'G03588', 'H1254a' -> '430', '2424', '3588', '1254'; '' when none."""
    m = re.search(r'\d+', str(strongs or ''))
    return str(int(m.group(0))) if m else ''


def has_page(strongs, language):
    number = _number(strongs)
    return bool(number) and not (language == 'hebrew' and int(number) in HEBREW_PARTICLES)


def main_strongs(strong_refs):
    """The OT word's own Strong's number among its morphemes (['H9003', 'H7225'] -> 'H7225'), or ''."""
    return next((ref for ref in strong_refs if has_page(ref, 'hebrew')), '')


def _count_rows(language):
    with connection.cursor() as cursor:
        if language == 'greek':
            cursor.execute('SELECT strongs, COUNT(*) FROM rbt_greek.strongs_greek GROUP BY strongs')
        else:
            cursor.execute(r"SELECT m[1], COUNT(*) FROM old_testament.hebrewdata, "
                           r"regexp_matches(strongs, 'H(\d+)[a-z]?=', 'g') AS m GROUP BY 1")
        return cursor.fetchall()


def strongs_counts(language='greek'):
    """{'2424': 917, ...}: how many words carry each Strong's number (an OT word counts once
    for each Strong's number in it, so בְּרֵאשִׁית counts for רֵאשִׁית)."""
    if language not in _counts:
        key = f'{language}_strongs_counts_v1'
        counts = cache.get(key)
        if counts is None:
            counts = Counter()
            for number, n in _count_rows(language):
                number = _number(number)
                if number and has_page(number, language):
                    counts[number] += n
            counts = dict(counts)
            safe_cache_set(key, counts, CACHE_SECONDS)
        _counts[language] = counts
    return _counts[language]


def occurrence_bar(strongs, language='greek'):
    """(count, bar width in %) for a Strong's number, or None. The bar is on a log scale, so a word
    found twice still shows and the most frequent words do not flatten the rest."""
    counts = strongs_counts(language)
    count = counts.get(_number(strongs))
    if not count:
        return None
    most = max(counts.values())
    return count, max(6, round(100 * math.log(count + 1) / math.log(most + 1)))


def occurrence_link(strongs, language='greek', href=None):
    """The count and bar as a link to the word's occurrences page ('' when there is none)."""
    if not has_page(strongs, language):
        return ''
    bar = occurrence_bar(strongs, language)
    if not bar:
        return ''
    count, width = bar
    number = _number(strongs)
    href = href or f'/word/{language}/{number}/'
    testament = 'New Testament' if language == 'greek' else 'Hebrew Scriptures'
    title = f'{count:,} {"occurrence" if count == 1 else "occurrences"} in the {testament}'
    return (f'<a class="nt-occ" href="{href}" title="{title}" aria-label="{title}">'
            f'<span class="nt-occ-bar"><span style="width: {width}%"></span></span>'
            f'<span class="nt-occ-n">{count:,}</span></a>')


def _plain(word):
    return _MARKS.sub('', word or '').strip(' ,.;·:׃־')


def _rows(number, language):
    """(token ref 'Mat.1.1-03', form, gloss, times) for every word with the number, in order."""
    with connection.cursor() as cursor:
        if language == 'greek':
            cursor.execute('SELECT verse, lemma, english FROM rbt_greek.strongs_greek '
                           'WHERE strongs = %s ORDER BY id', [number])
            return [(ref, lemma, english, 1) for ref, lemma, english in cursor.fetchall()]
        pattern = rf'H0*{number}[a-z]?='
        cursor.execute('SELECT ref, combined_heb_niqqud, eng, strongs FROM old_testament.hebrewdata '
                       'WHERE strongs ~ %s ORDER BY id', [pattern])
        return [(ref, form, eng, len(re.findall(rf'(?:^|/)H0*{number}[a-z]?=', strongs or '')) or 1)
                for ref, form, eng, strongs in cursor.fetchall()]


def strongs_verses(strongs, language='greek'):
    """
    The verses a Strong's number occurs in, in canon order: [{'ref': 'Mat.1.1', 'book': 'Mat',
    'chapter': 1, 'verse': 1, 'forms': ['Ἰησοῦ'], 'glosses': ['of Jesus'], 'count': 1}], or [].
    Cached as tuples, which keeps the cache row for the most frequent words small.
    """
    if not has_page(strongs, language):
        return []
    number = _number(strongs)
    key = f'{language}_strongs_verses_v1_{number}'
    packed = cache.get(key)
    if packed is None:
        order, by_ref = [], {}
        for token, form, gloss, times in _rows(number, language):
            ref = (token or '').rsplit('-', 1)[0]
            try:
                book, chapter, verse = ref.split('.')
                chapter, verse = int(chapter), int(verse)
            except ValueError:
                continue
            entry = by_ref.get(ref)
            if entry is None:
                entry = by_ref[ref] = [book, chapter, verse, [], [], 0]
                order.append(ref)
            entry[5] += times
            form, gloss = _plain(form), (gloss or '').replace('\xa0', ' ').strip()
            if form and form not in entry[3]:
                entry[3].append(form)
            if gloss and gloss not in entry[4]:
                entry[4].append(gloss)
        packed = [tuple(by_ref[ref][:3]) + (tuple(by_ref[ref][3]), tuple(by_ref[ref][4]), by_ref[ref][5])
                  for ref in order]
        safe_cache_set(key, packed, CACHE_SECONDS)
    return [{'ref': f'{b}.{c}.{v}', 'book': b, 'chapter': c, 'verse': v, 'forms': list(forms),
             'glosses': list(glosses), 'count': n} for b, c, v, forms, glosses, n in packed]


def forget_glosses(strongs, language='greek'):
    """Call after saving a word's gloss: clears what is kept from its glosses, so the count of each
    rendering (word panel, study card, occurrences and lexicon pages) is made anew. strongs: a list."""
    from search.db_utils import safe_cache_delete
    numbers = {n for n in map(_number, strongs) if n}
    keys = [f'{language}_{kind}_v1_{n}' for n in numbers for kind in ('strongs_verses', 'renderings')]
    if language == 'greek':
        from lexicon import greek
        from search.greek_lexicon import CACHE_PREFIX
        keys += [CACHE_PREFIX + n for n in numbers] + [greek.RENDERINGS_KEY, greek.CACHE_KEY]
        greek._said['until'] = 0
    else:
        keys += [f'lexicon_word_v1_h{n}' for n in numbers]
    for key in keys if numbers else ():
        safe_cache_delete(key)


def forget_hebrew_glosses(column, value):
    """forget_glosses() for every Strong's number of the OT words just saved, found as they were saved:
    by 'id', 'combined_heb' or 'combined_heb_niqqud'."""
    if column not in ('id', 'combined_heb', 'combined_heb_niqqud'):
        raise ValueError(column)
    with connection.cursor() as cursor:
        cursor.execute(f'SELECT DISTINCT strongs FROM old_testament.hebrewdata WHERE {column} = %s', [value])
        rows = cursor.fetchall()
    numbers = {n for (strongs,) in rows for n in re.findall(r'H0*(\d+)[a-z]?=', strongs or '') if has_page(n, 'hebrew')}
    forget_glosses(numbers, 'hebrew')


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
