"""The etymology library: public-domain and openly licensed scholarship on each word
(plan: reports/library-plan-2026-12-15/PLAN.md, sections 5 and 7).

The tables live in their own Postgres schema, `library`, created by ensure_schema(). They are new
tables only, so the same SQL can run on production through `northflank exec` without a Django
migration. The first work is Klein's etymological dictionary
(`manage.py import_library_klein`); the verse page's word inspector asks for it after the page
loads, one request per page (word_etymology in search/views/word_views.py), the same way it asks for
the RBT renderings. Nothing from the library is put in the verse HTML.
"""
import re
from urllib.parse import quote

from search.db_utils import execute_query

KLEIN = 'klein'
BUHL = 'gesenius-buhl'
JASTROW = 'jastrow'
MAX_NUMBERS = 60

SCHEMA_SQL = """
CREATE SCHEMA IF NOT EXISTS library;
CREATE TABLE IF NOT EXISTS library.work (
    key          text PRIMARY KEY,
    title        text NOT NULL,
    author       text,
    year         text,
    licence      text,
    credit_html  text,
    source_url   text,
    imported_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS library.entry (
    id                bigserial PRIMARY KEY,
    work              text NOT NULL REFERENCES library.work(key) ON DELETE CASCADE,
    source_id         text NOT NULL,
    headword          text NOT NULL,
    base              text NOT NULL,
    cons_key          text NOT NULL,
    homonym           smallint,
    lang_code         text,
    morph             text,
    gloss             text,
    senses_html       text,
    etymology_html    text,
    derivatives_html  text,
    source_link       text,
    raw               jsonb,
    status            text NOT NULL DEFAULT 'imported',
    UNIQUE (work, source_id)
);
CREATE INDEX IF NOT EXISTS library_entry_base_idx ON library.entry (work, base);
CREATE INDEX IF NOT EXISTS library_entry_cons_idx ON library.entry (work, cons_key);
CREATE TABLE IF NOT EXISTS library.entry_strongs (
    strongs   text NOT NULL,
    entry_id  bigint NOT NULL REFERENCES library.entry(id) ON DELETE CASCADE,
    method    text,
    PRIMARY KEY (strongs, entry_id)
);
-- deleting a work's entries checks this table by entry_id
CREATE INDEX IF NOT EXISTS library_entry_strongs_entry_idx ON library.entry_strongs (entry_id);
-- added for Gesenius-Buhl (a scanned book: section, printed page, English and original text)
ALTER TABLE library.entry ADD COLUMN IF NOT EXISTS section text;
ALTER TABLE library.entry ADD COLUMN IF NOT EXISTS page text;
ALTER TABLE library.entry ADD COLUMN IF NOT EXISTS body_html text;
ALTER TABLE library.entry ADD COLUMN IF NOT EXISTS original_html text;
CREATE INDEX IF NOT EXISTS library_entry_page_idx ON library.entry (work, page);
-- a scanned book page by page, as printed: the reading edition at /library/<work>/<label>/
CREATE TABLE IF NOT EXISTS library.page (
    work          text NOT NULL REFERENCES library.work(key) ON DELETE CASCADE,
    seq           integer NOT NULL,
    label         text NOT NULL,
    image         integer,
    section       text,
    running_head  text,
    first_head    text,
    last_head     text,
    scan_url      text,
    chunks        jsonb NOT NULL,
    uncertain     jsonb,
    PRIMARY KEY (work, seq),
    UNIQUE (work, label)
);
"""


def ensure_schema(cursor):
    cursor.execute(SCHEMA_SQL)


# ---- Hebrew keys ---------------------------------------------------------------------------
# Klein marks homonyms with superscript Roman numerals after the headword: אֵל ᴵ, נקב ᴵᴵᴵ.
NUMERAL = re.compile(r'\s*([ᴵⱽ]+)$')
ROMAN = {'ᴵ': 1, 'ᴵᴵ': 2, 'ᴵᴵᴵ': 3, 'ᴵⱽ': 4, 'ⱽ': 5, 'ⱽᴵ': 6, 'ⱽᴵᴵ': 7, 'ⱽᴵᴵᴵ': 8, 'ᴵX': 9}
ROMAN_TEXT = {1: 'I', 2: 'II', 3: 'III', 4: 'IV', 5: 'V', 6: 'VI', 7: 'VII', 8: 'VIII', 9: 'IX'}


def split_homonym(headword):
    """('נקב', 3) for 'נקב ᴵᴵᴵ'; (headword, None) when there is no numeral."""
    m = NUMERAL.search(headword or '')
    if not m:
        return (headword or '').strip(), None
    return headword[:m.start()].strip(), ROMAN.get(m.group(1))


def base_key(headword):
    """The headword as one homonym set shares it: pointing kept, accents, meteg and numeral removed."""
    import unicodedata
    word, _ = split_homonym(headword)
    s = unicodedata.normalize('NFC', word).replace('\u05C7', '\u05B8')
    s = re.sub(r'[\u0591-\u05AF\u05BD\u05C0\u05C3-\u05C6]', '', s)
    return re.sub(r'[^\u05B0-\u05BC\u05BF\u05C1\u05C2\u05D0-\u05EA]', '', s)


def consonants(text):
    import unicodedata
    return re.sub(r'[^\u05D0-\u05EA]', '', unicodedata.normalize('NFD', text or ''))


# ---- Klein's HTML --------------------------------------------------------------------------
# Klein's codes for when a word or sense entered Hebrew (no code = Biblical Hebrew).
LANG_CODES = {
    'PBH': 'Post-Biblical Hebrew (Mishnah, Talmud, Midrash)',
    'MH': 'Medieval Hebrew',
    'NH': 'Modern Hebrew',
    'FW': 'Foreign word',
}
# Sefaria's book names in Klein's verse links -> the names book_to_slug knows.
SEFARIA_BOOK = {'Song of Songs': 'Song of Solomon'}
ALLOWED_TAGS = {'a', 'i', 'em', 'b', 'strong', 'span', 'sup', 'sub', 'br'}
ALLOWED_ATTRS = {'a': {'href', 'title', 'class', 'dir'}, 'span': {'lang', 'dir', 'class', 'title'}}


def sefaria_book(name):
    name = name.replace('_', ' ').strip()
    name = re.sub(r'^II ', '2 ', re.sub(r'^I ', '1 ', name))
    return SEFARIA_BOOK.get(name, name)


def verse_href(data_ref):
    """'/jeremiah/52/15/' for Sefaria's 'Jeremiah 52:15' (ranges: the first verse); None for
    anything that is not a Bible verse (Talmud, Mishnah, other dictionaries)."""
    from search.seo_utils import book_to_slug
    m = re.match(r'^(.+?) (\d+):(\d+)', data_ref or '')
    if not m:
        return None
    slug = book_to_slug(sefaria_book(m.group(1)))
    return f'/{slug}/{m.group(2)}/{m.group(3)}/' if slug else None


def clean_html(html, word_href=None, xref='Klein Dictionary, ', sefaria_others=False):
    """Klein's (or Jastrow's) HTML made safe for the reader.

    Sefaria's verse links point at the RBT reader's verse pages; links to other entries of the same
    dictionary (data-ref starting with `xref`) become Hebrew spans, or links to that word's page when
    word_href(headword) knows its Strong's number; with sefaria_others, citations of the Talmud and
    Midrash stay links to Sefaria; every other link is dropped but its text kept. Then only a few inline
    tags survive.
    """
    if not html:
        return ''
    from bs4 import BeautifulSoup
    import nh3
    soup = BeautifulSoup(html, 'html.parser')
    for a in soup.find_all('a'):
        ref = a.get('data-ref') or ''
        href = None
        if ref.startswith(xref):
            target = re.sub(r' \d+$', '', ref[len(xref):])
            href = word_href(target) if word_href else None
            if not href:
                span = soup.new_tag('span', lang='he', dir='rtl')
                span.string = a.get_text()
                a.replace_with(span)
                continue
            a.attrs = {'href': href, 'class': 'lib-xref'}
            a['dir'] = 'rtl'
            continue
        href = verse_href(ref)
        if href:
            a.attrs = {'href': href, 'class': 'lib-verse'}
        elif sefaria_others and (a.get('href') or '').startswith('/') and ref:
            a.attrs = {'href': 'https://www.sefaria.org' + quote(a['href'], safe='/.,_:'), 'class': 'lib-cite',
                       'title': ref + ' on Sefaria'}
        else:
            a.replace_with(a.get_text())
    for span in soup.find_all('span'):
        if span.get('dir') == 'rtl' and not span.get('lang'):
            span['lang'] = 'he'
    out = nh3.clean(str(soup), tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS, link_rel=None, url_schemes={'https'})
    return out.strip()


def strip_brackets(html):
    """Klein's etymology notes are bracketed: '[From נפשׁ. cp. Aram. ...]'."""
    s = (html or '').strip()
    if s.startswith('[') and s.endswith(']'):
        s = s[1:-1].strip()
    return s


def _lang_tag(code):
    code = (code or '').strip(' ,.()')
    if code not in LANG_CODES:
        return ''
    return f'<span class="lib-lang" title="{LANG_CODES[code]}">{code}</span> '


def senses_html(senses, word_href=None, depth=0, **clean):
    """Klein's (or Jastrow's) nested senses as a list; a verb's stems as labelled groups (Qal, Niph., ...).
    `clean` goes to clean_html (xref, sefaria_others)."""
    items = []
    for s in senses or []:
        if not isinstance(s, dict) or not (s.get('definition') or s.get('senses')):
            continue
        g = s.get('grammar') or {}
        if g.get('verbal_stem') or g.get('binyan_form'):
            stem = (g.get('verbal_stem') or '').strip(' —-')
            forms = ', '.join(g.get('binyan_form') or [])
            head = (f'<span class="lib-stem">{stem}</span> ' if stem else '') + \
                   (f'<span lang="he" dir="rtl">{forms}</span> ' if forms else '') + _lang_tag(g.get('language_code'))
            inner = senses_html(s.get('senses'), word_href, depth + 1, **clean)
            items.append(f'<li class="lib-stemrow">{head}{inner}</li>')
            continue
        num = f'<b class="lib-n">{s["number"]}</b> ' if s.get('number') else ''
        plural = clean_html(s['plural_form'], word_href, **clean) + ' ' if s.get('plural_form') else ''
        text = clean_html(s.get('definition') or '', word_href, **clean)
        later = (s.get('language_code') or '').strip(' ,.()') in LANG_CODES
        inner = senses_html(s.get('senses'), word_href, depth + 1, **clean) if s.get('senses') else ''
        cls = ' class="is-later"' if later else ''
        items.append(f'<li{cls}>{num}{_lang_tag(s.get("language_code"))}{text}{" " + plural if plural else ""}{inner}</li>')
    return f'<ul class="lib-senses">{"".join(items)}</ul>' if items else ''


def first_gloss(senses):
    for s in senses or []:
        if isinstance(s, dict):
            if s.get('definition'):
                return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', s['definition'])).strip()[:120]
            inner = first_gloss(s.get('senses'))
            if inner:
                return inner
    return ''


def sefaria_link(headword):
    return 'https://www.sefaria.org/' + quote(f'Klein_Dictionary,_{headword}.1', safe=',_.')


# ---- lookup for the word inspector -------------------------------------------------------
METHOD_RANK = {'pointed': 0, 'pointed+gloss': 1, 'consonantal+gloss': 2, 'pointed-ambiguous': 3}


def etymology(numbers, language='hebrew'):
    """{'credit': {...}, 'words': {number: [entry, ...]}} for up to MAX_NUMBERS Strong's numbers.

    Each entry: headword, homonym (I, II ...), morph, senses, etymology and derivatives HTML,
    how it was linked, its Sefaria page, and its homonyms in Klein (the other words spelled the
    same way, each with its first gloss and the Strong's numbers it is linked to)."""
    if language != 'hebrew':
        return {'credit': None, 'words': {}}
    keys = []
    for raw in list(dict.fromkeys(numbers))[:MAX_NUMBERS]:
        m = re.search(r'\d+', str(raw))
        if m:
            keys.append('H' + str(int(m.group(0))))
    if not keys:
        return {'credit': None, 'words': {}}
    try:
        rows = execute_query(
            """SELECT es.strongs, e.id, e.headword, e.base, e.homonym, e.morph, e.lang_code, e.senses_html,
                      e.etymology_html, e.derivatives_html, e.source_link, es.method
                 FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id
                WHERE es.strongs = ANY(%s) AND e.work = %s""", (keys, KLEIN), fetch='all')
    except Exception:
        # the library schema is not there yet (e.g. production before the import)
        return {'credit': None, 'words': {}}
    if not rows:
        return {'credit': None, 'words': {}}
    bases = sorted({r[3] for r in rows if r[4]})
    siblings = {}
    if bases:
        for base, hom, headword, gloss, strongs in execute_query(
                """SELECT e.base, e.homonym, e.headword, e.gloss,
                          coalesce(array_agg(es.strongs ORDER BY es.strongs) FILTER (WHERE es.strongs IS NOT NULL), '{}')
                     FROM library.entry e LEFT JOIN library.entry_strongs es ON es.entry_id = e.id
                    WHERE e.work = %s AND e.base = ANY(%s) AND e.homonym IS NOT NULL
                    GROUP BY e.id ORDER BY e.base, e.homonym""", (KLEIN, bases), fetch='all'):
            siblings.setdefault(base, []).append({
                'n': ROMAN_TEXT.get(hom, str(hom)), 'headword': split_homonym(headword)[0], 'gloss': gloss,
                'strongs': [int(s[1:]) for s in strongs if s.startswith('H')]})
    words = {}
    for (sn, _id, headword, base, hom, morph, lang_code, s_html, e_html, d_html, link, method) in rows:
        words.setdefault(sn[1:], []).append({
            'headword': split_homonym(headword)[0],
            'homonym': ROMAN_TEXT.get(hom) if hom else None,
            'morph': morph or '',
            'later': (lang_code or '').strip(' ,.()') in LANG_CODES,
            'senses': s_html or '',
            'etymology': e_html or '',
            'derivatives': d_html or '',
            'link': link,
            'method': method,
            'homonyms': siblings.get(base, []) if hom else [],
            '_rank': (METHOD_RANK.get(method, 9), hom or 0),
        })
    for lst in words.values():
        lst.sort(key=lambda e: e.pop('_rank'))
    credit = execute_query("SELECT title, author, year, licence, credit_html, source_url FROM library.work WHERE key = %s",
                           (KLEIN,), fetch='all')
    c = credit[0] if credit else None
    return {
        'credit': {'title': c[0], 'author': c[1], 'year': c[2], 'licence': c[3], 'html': c[4], 'url': c[5]} if c else None,
        'words': words,
    }


# ---- the Homonyms page -------------------------------------------------------------------------
HOMONYMS_CACHE_KEY = 'library_homonyms_v1'


def strongs_glosses():
    """{'1254': 'to create', ...}: the gloss most often attached to each Hebrew Strong's number in
    old_testament.hebrewdata ('H1254=בָּרָא=to create_§...')."""
    rows = execute_query(
        r"""SELECT ltrim(m[1], '0'), m[2], count(*) FROM old_testament.hebrewdata,
                   regexp_matches(strongs, 'H(\d+)[a-z]?=[^=/]*=([^_/|]+)', 'g') AS m
             GROUP BY 1, 2""", fetch='all')
    best = {}
    for number, gloss, n in rows:
        if number and (number not in best or n > best[number][1]):
            best[number] = (gloss.strip(), n)
    return {k: v[0] for k, v in best.items()}


def homonym_sets():
    """Every set of Klein homonyms (one spelling, several words: בַּר I son, II grain ...) that has
    at least one word linked to a Strong's number, as the Homonyms page draws them:

        {'h': headword, 'k': consonants, 'f': occurrences of its Strong's numbers,
         'x': 1 when one Strong's number carries two or more of Klein's words,
         'm': [{'n': 'I', 'g': gloss, 'l': 'PBH'|'', 's': [1254], 'e': [the numbers with the same spelling]}],
         'S': [{'n': 1254, 'g': 'to create', 'c': 54}]}
    """
    from django.core.cache import cache
    from search.db_utils import safe_cache_set
    data = cache.get(HOMONYMS_CACHE_KEY)
    if data is not None:
        return data
    from search.word_occurrences import strongs_counts
    counts = {str(int(k)): v for k, v in strongs_counts('hebrew').items() if str(k).isdigit()}
    glosses = strongs_glosses()
    rows = execute_query(
        """SELECT e.base, e.homonym, e.headword, e.gloss, e.lang_code,
                  coalesce(array_agg(es.strongs || ' ' || coalesce(es.method, '') ORDER BY es.strongs)
                           FILTER (WHERE es.strongs IS NOT NULL), '{}')
             FROM library.entry e LEFT JOIN library.entry_strongs es ON es.entry_id = e.id
            WHERE e.work = %s AND e.homonym IS NOT NULL
            GROUP BY e.id ORDER BY e.base, e.homonym""", (KLEIN,), fetch='all')
    groups = {}
    for base, hom, headword, gloss, lang_code, links in rows:
        nums, exact = [], []
        for link in links:
            sn, _, method = link.partition(' ')
            if sn.startswith('H'):
                nums.append(int(sn[1:]))
                if method.startswith('pointed'):     # same spelling in both dictionaries
                    exact.append(int(sn[1:]))
        code = (lang_code or '').strip(' ,.()')
        groups.setdefault(base, []).append({
            'n': ROMAN_TEXT.get(hom, str(hom)), 'h': split_homonym(headword)[0], 'g': gloss or '',
            'l': code if code in LANG_CODES else '', 's': nums, 'e': exact})
    sets = []
    for base, members in groups.items():
        if len(members) < 2 or not any(m['s'] for m in members):
            continue
        order = list(dict.fromkeys(n for m in members for n in m['s']))
        uses = {n: sum(1 for m in members if n in m['s']) for n in order}
        sets.append({
            'h': members[0].pop('h'), 'k': consonants(base),
            'm': [{k: v for k, v in m.items() if k != 'h'} for m in members],
            'S': [{'n': n, 'g': glosses.get(str(n), ''), 'c': counts.get(str(n), 0)} for n in order],
            'x': 1 if any(v > 1 for v in uses.values()) else 0,
            'f': sum(counts.get(str(n), 0) for n in order),
        })
    sets.sort(key=lambda s: (-s['f'], s['k']))
    data = {
        'sets': sets,
        'stats': {
            'sets': len(sets),
            'merged': sum(s['x'] for s in sets),
            'merged_occurrences': sum(s['f'] for s in sets if s['x']),
            'words': sum(len(s['m']) for s in sets),
        },
    }
    safe_cache_set(HOMONYMS_CACHE_KEY, data, 60 * 60 * 24)
    return data


# ---- the lexicon word pages (/lexicon/hebrew/h<N>/) ---------------------------------------------
LEXICON_CACHE_PREFIX = 'library_lexicon_klein_v1_'
MATCH_NOTES = {
    'pointed+gloss': ('matched by meaning', 'Linked by spelling, and by meaning where Klein has several words spelled the same way'),
    'consonantal+gloss': ('matched by meaning', 'Linked by consonants and meaning (the pointing differs)'),
    'skeleton+gloss': ('matched by meaning', 'Linked by meaning; Klein spells it with or without vowel letters'),
    'pointed-ambiguous': ('possible match', 'Same spelling, meanings not compared'),
}
_WORD_HREF = re.compile(r'href="/word/hebrew/(\d+)/"')


def _lexicon_hrefs(html):
    """Klein's cross-references point at the word-occurrence pages; on a lexicon page they go to
    the other lexicon pages instead."""
    return _WORD_HREF.sub(r'href="/lexicon/hebrew/h\1/"', html or '')


def lexicon_etymology(strong_number):
    """Klein's entries for one Strong's number, ready for the lexicon word page, or None.

    {'entries': [{headword, homonym, morph, later, etymology, senses, derivatives, link,
                  match: (label, note) | None, map: {headword, count, rows: [{n, gloss, strongs, cur}], q} | None}],
     'credit': {...}}. Each set of Klein homonyms gets one map, under the last of this word's
    entries from that set."""
    m = re.search(r'\d+', str(strong_number or ''))
    if not m:
        return None
    key = str(int(m.group(0)))
    from search.db_utils import safe_cache_get, safe_cache_set
    cache_key = LEXICON_CACHE_PREFIX + key
    cached = safe_cache_get(cache_key)
    if cached is not None:
        return cached or None
    data = etymology([key])
    found = data['words'].get(key) or []
    result = {}
    if found:
        def set_key(e):
            return f"{e['headword']}|{len(e['homonyms'])}" if len(e['homonyms']) > 1 else ''
        entries = []
        for i, e in enumerate(found):
            sk = set_key(e)
            here = [x['homonym'] for x in found if sk and set_key(x) == sk]
            last = sk and not any(set_key(x) == sk for x in found[i + 1:])
            entries.append({
                'headword': e['headword'], 'homonym': e['homonym'], 'morph': e['morph'], 'later': e['later'],
                'etymology': _lexicon_hrefs(e['etymology']), 'senses': _lexicon_hrefs(e['senses']),
                'derivatives': _lexicon_hrefs(e['derivatives']), 'link': e['link'],
                'match': MATCH_NOTES.get(e['method']),
                'map': {
                    'headword': e['headword'], 'count': len(e['homonyms']), 'q': consonants(e['headword']),
                    'rows': [{'n': h['n'], 'gloss': h['gloss'], 'strongs': h['strongs'], 'cur': h['n'] in here}
                             for h in e['homonyms']],
                } if last else None,
            })
        result = {'entries': entries, 'credit': data['credit']}
    # an empty answer is kept for an hour only, so a word picks up an import (or the first one
    # on a server where the tables are not there yet) soon after
    safe_cache_set(cache_key, result, 60 * 60 * 24 if result else 60 * 60)
    return result or None


# ---- Gesenius-Buhl text ----------------------------------------------------------------------------
# Bible books as the English translation abbreviates them -> the reader's book names
BUHL_BOOKS = {
    'Gen': 'Genesis', 'Gn': 'Genesis', 'Ex': 'Exodus', 'Exod': 'Exodus', 'Lev': 'Leviticus', 'Num': 'Numbers',
    'Deut': 'Deuteronomy', 'Dt': 'Deuteronomy', 'Josh': 'Joshua', 'Judg': 'Judges', 'Ruth': 'Ruth',
    '1 Sam': '1 Samuel', '2 Sam': '2 Samuel', '1 Kgs': '1 Kings', '2 Kgs': '2 Kings', '1 Kings': '1 Kings',
    '2 Kings': '2 Kings', '1 Chr': '1 Chronicles', '2 Chr': '2 Chronicles', 'Ezra': 'Ezra', 'Neh': 'Nehemiah',
    'Esth': 'Esther', 'Job': 'Job', 'Ps': 'Psalms', 'Prov': 'Proverbs', 'Pr': 'Proverbs', 'Eccl': 'Ecclesiastes',
    'Eccles': 'Ecclesiastes', 'Song': 'Song of Solomon', 'Isa': 'Isaiah', 'Jer': 'Jeremiah', 'Lam': 'Lamentations',
    'Ezek': 'Ezekiel', 'Ez': 'Ezekiel', 'Dan': 'Daniel', 'Dn': 'Daniel', 'Hos': 'Hosea', 'Joel': 'Joel',
    'Amos': 'Amos', 'Am': 'Amos', 'Obad': 'Obadiah', 'Jonah': 'Jonah', 'Jon': 'Jonah', 'Mic': 'Micah',
    'Nah': 'Nahum', 'Hab': 'Habakkuk', 'Zeph': 'Zephaniah', 'Hag': 'Haggai', 'Zech': 'Zechariah', 'Mal': 'Malachi',
}
_BOOK_ALT = '|'.join(sorted((re.escape(b) for b in BUHL_BOOKS), key=len, reverse=True))
_REF_START = re.compile(r'(?<![\w])(' + _BOOK_ALT + r')\.?\s+(\d{1,3}):(\d{1,3})')
_REF_MORE = re.compile(r'(\s*[,;]\s*)(?:(\d{1,3}):(\d{1,3})|(\d{1,3})(?![\d:])(?!\s+[A-Z]))((?:[–-]\d{1,3})?(?:\s?ff?\.)?)')
_SCRIPT_RUNS = [   # (pattern, lang, rtl)
    (re.compile(r'[\u0591-\u05F4\uFB1D-\uFB4F]+(?:[\s\u05BE]+[\u0591-\u05F4\uFB1D-\uFB4F]+)*'), 'he', True),
    (re.compile(r'[\u0600-\u06FF\u0750-\u077F]+(?:\s+[\u0600-\u06FF\u0750-\u077F]+)*'), 'ar', True),
    (re.compile(r'[\u0700-\u074F][\u0700-\u074F\u0300-\u036F]*(?:\s+[\u0700-\u074F][\u0700-\u074F\u0300-\u036F]*)*'), 'syc', True),
    (re.compile(r'[\u0370-\u03FF\u1F00-\u1FFF][\u0370-\u03FF\u1F00-\u1FFF\u0300-\u036F]*'
                r'(?:\s+[\u0370-\u03FF\u1F00-\u1FFF][\u0370-\u03FF\u1F00-\u1FFF\u0300-\u036F]*)*'), 'grc', False),
]


def reader_verse(book, chapter, verse):
    """(chapter, verse) in the reader for a verse numbered as the Hebrew text (BHS) numbers it.

    The reader follows the Hebrew numbering except where its text was renumbered the English way:
    Exodus 21:37-22:30, Isaiah 8:23-9:20, Joel 3-4 and Malachi 3:19-24 (checked 2026-12-20 against
    old_testament.hebrewdata: Gesenius-Buhl's references land one verse or one chapter off there and
    nowhere else)."""
    c, v = int(chapter), int(verse)
    if book == 'Exodus' and (c, v) == (21, 37):
        return 22, 1
    if book == 'Exodus' and c == 22:
        return 22, v + 1
    if book == 'Isaiah' and (c, v) == (8, 23):
        return 9, 1
    if book == 'Isaiah' and c == 9:
        return 9, v + 1
    if book == 'Joel' and c == 3:
        return 2, v + 27
    if book == 'Joel' and c == 4:
        return 3, v
    if book == 'Malachi' and c == 3 and v >= 19:
        return 4, v - 18
    return c, v


def buhl_reader_verse(book, chapter, verse):
    """The reader verse for a Gesenius-Buhl reference. Buhl's Hebrew text (Baer, Kittel 1st ed.) still
    has 1 Chronicles 12:4-5 as one verse 4, so from 12:5 his numbers are one behind BHS."""
    c, v = int(chapter), int(verse)
    if book == '1 Chronicles' and c == 12 and v >= 5:
        v += 1
    return reader_verse(book, c, v)


def _bible_href(abbr, chapter, verse):
    from search.seo_utils import book_to_slug
    book = BUHL_BOOKS[abbr]
    slug = book_to_slug(book)
    if not slug:
        return None
    c, v = buhl_reader_verse(book, chapter, verse)
    return f'/{slug}/{c}/{v}/'


def _link_refs(text):
    """Escaped English text with each Bible reference linked to its verse page: 'Exod 28:4, 39; 29:9'
    gives three links. Returns HTML."""
    from html import escape
    out, pos = [], 0
    for m in _REF_START.finditer(text):
        if m.start() < pos:
            continue
        abbr, ch = m.group(1), m.group(2)
        out.append(escape(text[pos:m.start()]))
        href = _bible_href(abbr, ch, m.group(3))
        out.append(f'<a class="lib-ref" href="{href}">{escape(m.group(0))}</a>' if href else escape(m.group(0)))
        pos = m.end()
        while True:
            n = _REF_MORE.match(text, pos)
            if not n:
                break
            sep, c2, v2, v3, tail = n.groups()
            if c2:
                ch, verse, label = c2, v2, f'{c2}:{v2}'
            else:
                verse, label = v3, v3
            href = _bible_href(abbr, ch, verse)
            out.append(escape(sep) + (f'<a class="lib-ref" href="{href}">{escape(label)}</a>' if href else escape(label)) + escape(tail))
            pos = n.end()
    out.append(escape(text[pos:]))
    return ''.join(out)


def _mark_scripts(html):
    """Wrap Hebrew, Arabic, Syriac and Greek runs (outside tags) in spans with lang and dir."""
    parts = re.split(r'(<[^>]+>)', html)
    for i, part in enumerate(parts):
        if not part or part.startswith('<'):
            continue
        for rx, lang, rtl in _SCRIPT_RUNS:
            part = rx.sub(lambda m: f'<span lang="{lang}"{" dir=\"rtl\"" if rtl else ""}>{m.group(0)}</span>', part)
        parts[i] = part
    return ''.join(parts)


def buhl_label(page):
    """The edition's label for a page record from the export: printed page number, or a lower-case
    Roman numeral in the front matter."""
    m = re.search(r'\d+', str(page.get('image') or ''))
    n = int(m.group(0)) if m else 0
    if n >= 24:
        return str(n - 23)
    return (page.get('printed') or ('v' if n == 8 else f'n{n}')).strip().rstrip('.').lower()


def buhl_html(text, link_refs=True):
    """One Buhl entry (English or German) as safe HTML: scripts marked, line breaks kept, and, in the
    English, Bible references linked to the reader."""
    from html import escape
    if not text:
        return ''
    html = _link_refs(text) if link_refs else escape(text)
    html = _mark_scripts(html)
    return '<br>'.join(line.strip() for line in html.split('\n') if line.strip())


def buhl_gloss(en):
    """A short English gloss: the start of the meaning part (after the first dash)."""
    m = re.search(r'\s—\s*(?:\d+\.\s*)?(?:[a-z]\)\s*)?(.+)', en or '', re.S)
    if not m:
        return ''
    g = re.split(r'[;(\n]|\s(?:' + _BOOK_ALT + r')\.?\s+\d', m.group(1))[0]
    g = re.sub(r'[\u0590-\u05FF]+', '', g).strip(' ,.:—-')
    return g[:80]


# ---- Gesenius-Buhl on the lexicon word pages --------------------------------------------------------
BUHL_CACHE_PREFIX = 'library_lexicon_buhl_v3_'
BUHL_RANK = {'pointed': 0, 'root': 0, 'manual': 0, 'pointed+gloss': 1, 'root+gloss': 1, 'pointed-name': 2,
             'consonantal+gloss': 2, 'plene+gloss': 2, 'skeleton+gloss': 2, 'inside': 3, 'pointed-ambiguous': 4}
BUHL_NOTES = {
    'consonantal+gloss': 'Linked by consonants and meaning (the pointing differs)',
    'plene+gloss': 'Linked by meaning; spelled with or without vowel letters',
    'skeleton+gloss': 'Linked by meaning; spelled with or without vowel letters',
    'inside': 'Buhl treats this word inside the entry for a related word',
    'pointed-ambiguous': 'Same spelling, meanings not compared',
}


def _buhl_entries(rows):
    """Entry dicts from rows of (strongs, headword, homonym, body_html, original_html, pages, method, source_id),
    grouped by Strong's key ('H430') and ranked as BUHL_RANK says."""
    import json
    out = {}
    for strongs, headword, hom, body, original, pages, method, source_id in sorted(
            rows or [], key=lambda r: (BUHL_RANK.get(r[6], 5), r[7])):
        if isinstance(pages, str):
            pages = json.loads(pages)
        pages = pages if isinstance(pages, list) else []
        out.setdefault(strongs, []).append({
            'headword': headword, 'homonym': ROMAN_TEXT.get(hom) if hom else None,
            'body': body or '', 'original': original or '',
            'pages': [{'printed': p.get('printed'), 'scan': p.get('scan'),
                       'href': buhl_page_href(buhl_label(p), source_id if k == 0 else '')}
                      for k, p in enumerate(pages) if p.get('scan')],
            'note': BUHL_NOTES.get(method),
        })
    _link_lane([e for entries in out.values() for e in entries], ('body', 'original'))
    return out


def _link_lane(items, fields):
    """Link the Arabic words in these dicts' HTML fields to Lane's entries (search/lane.py) and "Ges. § 52ᵉ"
    to Gesenius' Hebrew Grammar (search/grammar.py), in place, with one Lane lookup for all of them."""
    from search import grammar, lane
    htmls = [grammar.link_sections(item.get(f) or '') for item in items for f in fields]
    linked = iter(lane.link_arabic(htmls) if any('lang="ar"' in h for h in htmls) else htmls)
    for item in items:
        for f in fields:
            item[f] = next(linked)


_BUHL_SQL = """SELECT es.strongs, e.headword, e.homonym, e.body_html, e.original_html, e.raw->'pages', es.method, e.source_id
                 FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id
                WHERE es.strongs = ANY(%s) AND e.work = %s"""


def _buhl_credit():
    rows = execute_query('SELECT credit_html FROM library.work WHERE key = %s', (BUHL,), fetch='all')
    return rows[0][0] if rows else ''


def lexicon_buhl(strong_number):
    """Gesenius-Buhl entries for one Strong's number, for the lexicon word page, or None.

    {'entries': [{headword, homonym, body (English HTML), original (German HTML), pages: [{printed,
    scan, href}], note}], 'credit': html}."""
    m = re.search(r'\d+', str(strong_number or ''))
    if not m:
        return None
    from search.db_utils import safe_cache_get, safe_cache_set
    key = 'H' + str(int(m.group(0)))
    cache_key = BUHL_CACHE_PREFIX + key
    cached = safe_cache_get(cache_key)
    if cached is not None:
        return cached or None
    try:
        entries = _buhl_entries(execute_query(_BUHL_SQL, ([key], BUHL), fetch='all')).get(key) or []
        credit = _buhl_credit() if entries else ''
    except Exception:
        return None      # tables not there yet
    result = {'entries': entries, 'credit': credit} if entries else {}
    safe_cache_set(cache_key, result, 60 * 60 * 24 if result else 60 * 60)
    return result or None


def buhl_for_words(numbers, limit=400):
    """Gesenius-Buhl for the words of a verse or chapter (the verse page's word inspector, the OT editor):
    {'credit': html, 'words': {'430': [{headword, homonym, body, pages, note}, ...]}}. English only (the
    German is on the edition page each entry links to); one query for all the numbers."""
    keys = []
    for raw in numbers:
        m = re.search(r'\d+', str(raw))
        if m and ('H' + str(int(m.group(0)))) not in keys:
            keys.append('H' + str(int(m.group(0))))
    keys = keys[:limit]
    if not keys:
        return {'credit': '', 'words': {}}
    try:
        found = _buhl_entries(execute_query(_BUHL_SQL, (keys, BUHL), fetch='all'))
        credit = _buhl_credit() if found else ''
    except Exception:
        return {'credit': '', 'words': {}}
    for entries in found.values():
        for e in entries:
            e.pop('original', None)
    return {'credit': credit, 'words': {k[1:]: v for k, v in found.items()}}


# ---- Jastrow (Talmud and Midrash) on the word pages and in the inspectors ------------------------------
JASTROW_CACHE_PREFIX = 'library_lexicon_jastrow_v1_'
JASTROW_NOTES = {
    'pointed+gloss': 'Linked by spelling and meaning',
    'consonantal+gloss': 'Linked by consonants and meaning (the pointing differs)',
}
_JASTROW_SQL = """SELECT es.strongs, e.headword, e.morph, e.senses_html, e.source_link, es.method, e.lang_code, e.source_id
                    FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id
                   WHERE es.strongs = ANY(%s) AND e.work = %s ORDER BY es.strongs, e.source_id"""


def _jastrow_entries(rows):
    out = {}
    for strongs, headword, morph, senses, link, method, code, _sid in rows or []:
        code = re.sub(r'<[^>]+>', '', code or '')
        out.setdefault(strongs, []).append({
            'headword': headword, 'morph': morph or '', 'body': senses or '', 'link': link or '',
            'aramaic': bool(re.search(r'\bch\.', code)), 'note': JASTROW_NOTES.get(method),
        })
    return out


def _work_credit(work):
    rows = execute_query('SELECT credit_html FROM library.work WHERE key = %s', (work,), fetch='all')
    return rows[0][0] if rows else ''


def lexicon_jastrow(strong_number):
    """Jastrow's entries for one Strong's number, for the lexicon word page, or None:
    {'entries': [{headword, morph, body, link, aramaic, note}], 'credit'}."""
    m = re.search(r'\d+', str(strong_number or ''))
    if not m:
        return None
    from search.db_utils import safe_cache_get, safe_cache_set
    key = 'H' + str(int(m.group(0)))
    cached = safe_cache_get(JASTROW_CACHE_PREFIX + key)
    if cached is not None:
        return cached or None
    try:
        entries = _jastrow_entries(execute_query(_JASTROW_SQL, ([key], JASTROW), fetch='all')).get(key) or []
        credit = _work_credit(JASTROW) if entries else ''
    except Exception:
        return None
    result = {'entries': entries, 'credit': credit} if entries else {}
    safe_cache_set(JASTROW_CACHE_PREFIX + key, result, 60 * 60 * 24 if result else 60 * 60)
    return result or None


def jastrow_for_words(numbers, limit=400):
    """Jastrow for the words of a verse or chapter: {'credit', 'words': {'430': [entry, ...]}}, one query."""
    keys = []
    for raw in numbers:
        m = re.search(r'\d+', str(raw))
        if m and ('H' + str(int(m.group(0)))) not in keys:
            keys.append('H' + str(int(m.group(0))))
    keys = keys[:limit]
    if not keys:
        return {'credit': '', 'words': {}}
    try:
        found = _jastrow_entries(execute_query(_JASTROW_SQL, (keys, JASTROW), fetch='all'))
        credit = _work_credit(JASTROW) if found else ''
    except Exception:
        return {'credit': '', 'words': {}}
    return {'credit': credit, 'words': {k[1:]: v for k, v in found.items()}}


# ---- the Gesenius-Buhl reading edition (/library/gesenius-buhl/) -----------------------------------
BUHL_ITEM = 'hebrischesunda00geseuoft'
BUHL_SECTIONS = {
    'preface': 'Preface', 'abbreviations': 'Abbreviations', 'corrections': 'Corrections and additions',
    'hebrew': 'Hebrew dictionary', 'aramaic': 'Aramaic dictionary', 'index': 'German–Hebrew index',
}
BUHL_PAGES_CACHE_KEY = 'library_buhl_pages_v2'


def buhl_scan_image(image, width=600):
    return f'https://archive.org/download/{BUHL_ITEM}/page/n{int(image)}_w{width}.jpg'


def buhl_page_href(label, anchor=''):
    return f'/library/gesenius-buhl/{label}/' + (f'#{anchor}' if anchor else '')


_HEB_WORD = re.compile(r'[\u0591-\u05f4*]+(?:[\s\u05be][\u0591-\u05f4*]+)*')


def _page_head(text, section):
    """A page's first or last headword for lists and titles: in the dictionary parts only its Hebrew
    (\"מהה od. מהמה\" -> \"מהה\"), so Latin abbreviations don't tangle in right-to-left text."""
    text = (text or '').strip()
    if section in ('hebrew', 'aramaic'):
        m = _HEB_WORD.search(text)
        return m.group(0) if m else ''
    return text


def buhl_page_list():
    """Every page of the edition in order: [{seq, label, section, first, last}], cached a day; [] before import."""
    from search.db_utils import safe_cache_get, safe_cache_set
    data = safe_cache_get(BUHL_PAGES_CACHE_KEY)
    if data is None:
        try:
            rows = execute_query('SELECT seq, label, section, first_head, last_head, running_head FROM library.page '
                                 'WHERE work = %s ORDER BY seq', (BUHL,), fetch='all') or []
        except Exception:
            return []
        data = [{'seq': r[0], 'label': r[1], 'section': r[2], 'first': _page_head(r[3], r[2]),
                 'last': _page_head(r[4], r[2]), 'head': r[5] or ''} for r in rows]
        safe_cache_set(BUHL_PAGES_CACHE_KEY, data, 60 * 60 * 24)
    return data


def buhl_page(label):
    """One page of the edition with its neighbours, or None."""
    pages = buhl_page_list()
    pos = next((i for i, p in enumerate(pages) if p['label'] == label), None)
    if pos is None:
        return None
    row = execute_query('SELECT image, section, running_head, scan_url, chunks, uncertain FROM library.page '
                        'WHERE work = %s AND label = %s', (BUHL, label), fetch='all')
    if not row:
        return None
    image, section, head, scan, chunks, uncertain = row[0]
    if isinstance(chunks, str):
        import json
        chunks = json.loads(chunks)
    if isinstance(uncertain, str):
        import json
        uncertain = json.loads(uncertain)
    _link_lane(chunks or [], ('en', 'de'))
    return {
        **pages[pos], 'image': image, 'scan': scan, 'scan_image': buhl_scan_image(image) if image else '',
        'section_name': BUHL_SECTIONS.get(section, ''), 'chunks': chunks or [], 'uncertain': uncertain or [],
        'prev': pages[pos - 1] if pos else None, 'next': pages[pos + 1] if pos + 1 < len(pages) else None,
        'number': pos + 1, 'total': len(pages),
    }


_FINAL = {'ך': 'כ', 'ם': 'מ', 'ן': 'נ', 'ף': 'פ', 'ץ': 'צ'}
BUHL_LETTERS_CACHE_KEY = 'library_buhl_letters_v2'


def _alphabetical_run(seq):
    """Indexes of the longest non-decreasing run (not necessarily contiguous) of seq: the book's own
    alphabetical order, with the odd misplaced headword (a cross-reference, a misread letter) left out."""
    import bisect
    tails, tail_idx, prev = [], [], [None] * len(seq)
    for i, x in enumerate(seq):
        k = bisect.bisect_right(tails, x)
        if k == len(tails):
            tails.append(x)
            tail_idx.append(i)
        else:
            tails[k] = x
            tail_idx[k] = i
        prev[i] = tail_idx[k - 1] if k else None
    out, i = [], tail_idx[-1] if tail_idx else None
    while i is not None:
        out.append(i)
        i = prev[i]
    return out[::-1]


def buhl_letters(pages=None):
    """A–Z for the dictionary parts: [(section name, [(letter, page label, entry id)])]: where each letter's
    first entry stands, in book order. Cached a day."""
    from search.db_utils import safe_cache_get, safe_cache_set
    data = safe_cache_get(BUHL_LETTERS_CACHE_KEY)
    if data is not None:
        return data
    out = []
    for sec in ('hebrew', 'aramaic'):
        try:
            rows = execute_query("SELECT source_id, page, cons_key FROM library.entry WHERE work = %s AND section = %s "
                                 "AND page IS NOT NULL AND cons_key <> '' ORDER BY source_id", (BUHL, sec), fetch='all') or []
        except Exception:
            return []
        rows = [(r[0], r[1], _FINAL.get(r[2][0], r[2][0])) for r in rows if r[2] and '\u05d0' <= r[2][0] <= '\u05ea']
        letters, seen = [], set()
        for i in _alphabetical_run([r[2] for r in rows]):
            sid, label, c = rows[i]
            if c not in seen:
                seen.add(c)
                letters.append((c, label, sid))
        if letters:
            out.append((BUHL_SECTIONS[sec], letters))
    safe_cache_set(BUHL_LETTERS_CACHE_KEY, out, 60 * 60 * 24)
    return out


def buhl_stats():
    """{entries, linked_numbers} for the edition's front page, cached a day."""
    from search.db_utils import safe_cache_get, safe_cache_set
    key = 'library_buhl_stats_v1'
    data = safe_cache_get(key)
    if data is None:
        try:
            row = execute_query(
                """SELECT (SELECT count(*) FROM library.entry WHERE work = %s AND section IN ('hebrew', 'aramaic')),
                          (SELECT count(DISTINCT s.strongs) FROM library.entry_strongs s
                             JOIN library.entry e ON e.id = s.entry_id WHERE e.work = %s)""",
                (BUHL, BUHL), fetch='all')
        except Exception:
            return {}
        data = {'entries': row[0][0], 'linked_numbers': row[0][1]} if row else {}
        safe_cache_set(key, data, 60 * 60 * 24)
    return data


def buhl_blocks(chunks):
    """A page's chunks grouped into entries: consecutive chunks of one entry become one block
    {id, entry, headword, homonym, continued, from, section, strongs, paras: [{en, de}]}, each with an id
    unique on the page (the entry's id where it starts, entry-c where it carries over from an earlier page)."""
    blocks, used = [], set()
    for c in chunks:
        if blocks and blocks[-1]['entry'] == c['entry'] and c['entry']:
            blocks[-1]['paras'].append({'en': c['en'], 'de': c['de']})
            if not blocks[-1]['strongs'] and c.get('strongs'):
                blocks[-1]['strongs'] = c['strongs']
            continue
        anchor = c['entry'] if not c['continued'] else f"{c['entry']}-c"
        n = 2
        while anchor in used:
            anchor = f"{c['entry']}-{n}"
            n += 1
        used.add(anchor)
        blocks.append({'id': anchor, 'entry': c['entry'], 'headword': c['headword'], 'homonym': c.get('homonym'),
                       'continued': c['continued'], 'from': c.get('from') or '', 'section': c['section'],
                       'from_label': (re.search(r'/gesenius-buhl/([^/]+)/', c.get('from') or '') or [None, ''])[1],
                       'strongs': c.get('strongs') or [], 'paras': [{'en': c['en'], 'de': c['de']}]})
    return blocks


def buhl_search(q, limit=60):
    """Entries matching a Hebrew word (consonants), a Strong's number (H7965) or an English word (gloss, then
    text): [{headword, homonym, gloss, label, anchor, section}], cached an hour."""
    q = (q or '').strip()[:60]
    if not q:
        return []
    import hashlib
    from search.db_utils import safe_cache_get, safe_cache_set
    key = 'library_buhl_search_v1_' + hashlib.md5(f'{q.lower()}|{limit}'.encode()).hexdigest()
    found = safe_cache_get(key)
    if found is None:
        found = _buhl_search(q, limit)
        safe_cache_set(key, found, 60 * 60)
    return found


def _buhl_search(q, limit):
    cons_q = consonants(q)
    try:
        if cons_q:
            rows = execute_query(
                """SELECT headword, homonym, gloss, page, source_id, section FROM library.entry
                    WHERE work = %s AND section IN ('hebrew', 'aramaic') AND cons_key LIKE %s
                    ORDER BY (cons_key = %s) DESC, length(cons_key), source_id LIMIT %s""",
                (BUHL, cons_q + '%', cons_q, limit), fetch='all')
        elif re.fullmatch(r'[Hh]\d{1,4}', q):
            rows = execute_query(
                """SELECT e.headword, e.homonym, e.gloss, e.page, e.source_id, e.section FROM library.entry e
                    JOIN library.entry_strongs s ON s.entry_id = e.id
                    WHERE e.work = %s AND s.strongs = %s ORDER BY e.source_id LIMIT %s""",
                (BUHL, 'H' + str(int(q[1:])), limit), fetch='all')
        else:
            # the gloss first, then the entries whose English text uses the word most (and earliest)
            word = q.replace('%', '').replace('_', '')
            rows = execute_query(
                """SELECT headword, homonym, gloss, page, source_id, section FROM library.entry
                    WHERE work = %s AND section IN ('hebrew', 'aramaic') AND (gloss ILIKE %s OR body_html ILIKE %s)
                    ORDER BY (coalesce(gloss, '') ILIKE %s) DESC, (coalesce(gloss, '') ILIKE %s) DESC,
                             (length(body_html) - length(replace(lower(body_html), lower(%s), ''))) DESC,
                             strpos(lower(body_html), lower(%s)), length(gloss), source_id LIMIT %s""",
                (BUHL, '%' + word + '%', '%' + word + '%', word + '%', '%' + word + '%', word, word, limit), fetch='all')
    except Exception:
        return []
    return [{'headword': r[0], 'homonym': ROMAN_TEXT.get(r[1]) if r[1] else None, 'gloss': r[2] or '',
             'label': r[3], 'anchor': r[4], 'section': BUHL_SECTIONS.get(r[5], '')} for r in rows or [] if r[3]]


# ---- the lexicon index: what the library holds for each Strong's number ----------------------------
LEXICON_MAP_CACHE_KEY = 'library_lexicon_map_v1'


def lexicon_library_map():
    """{'H430': {'buhl': {'label', 'anchor', 'gloss'}, 'klein': True}} for every Strong's number the library
    links: the best-matched Gesenius-Buhl entry (as lexicon_buhl ranks them) and whether Klein has the word.
    Cached a day; {} before the import."""
    from search.db_utils import safe_cache_get, safe_cache_set
    data = safe_cache_get(LEXICON_MAP_CACHE_KEY)
    if data is not None:
        return data
    try:
        rows = execute_query(
            """SELECT s.strongs, e.work, s.method, e.page, e.source_id, e.gloss FROM library.entry_strongs s
                 JOIN library.entry e ON e.id = s.entry_id WHERE e.work IN (%s, %s)""",
            (BUHL, KLEIN), fetch='all') or []
    except Exception:
        return {}
    data, rank = {}, {}
    for strongs, work, method, page, source_id, gloss in rows:
        d = data.setdefault(strongs, {})
        if work == KLEIN:
            d['klein'] = True
            continue
        gloss = re.sub(r'\s+', ' ', gloss or '').strip(' ,;')
        if re.match(r'(hence|see|cf\.)\b', gloss, re.I) or not re.search(r'[a-z]{3}', gloss):
            gloss = ''                                     # "Hence: 2", "see אֱלוֹהַּ": not a meaning
        r = (BUHL_RANK.get(method, 9), not gloss, source_id)
        if page and (strongs not in rank or r < rank[strongs]):
            rank[strongs] = r
            d['buhl'] = {'label': page, 'anchor': source_id, 'gloss': gloss[:90]}
    safe_cache_set(LEXICON_MAP_CACHE_KEY, data, 60 * 60 * 24)
    return data
