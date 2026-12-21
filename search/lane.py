"""Lane's Arabic-English Lexicon (1863-93) in the etymology library (plan: reports/library-plan-2026-12-15/
PLAN.md, kind A-lookup, and section 4.5: every Arabic cognate a Hebrew lexicon cites is looked up here).

Text: the Perseus Digital Library's TEI edition with the later fixes of the laneslexicon project
(github.com/laneslexicon/lexicon_xml), loaded by `manage.py import_library_lane <dir>`. The Arabic in it is
written in Perseus's Buckwalter-style transliteration; to_arabic() turns it into Arabic script.

Tables (search/library.py SCHEMA_SQL, plus LANE_SCHEMA_SQL here):
  library.entry       one row per Lane entry: headword (Arabic), base = the root's key, section = the root
                      as printed, page = Lane's page, gloss = his first English rendering, body_html
  library.form_index  every Arabic word Lane gives as a form in an entry (headwords, derived forms,
                      cross-references) -> entry, so a cited cognate can be found from any of its forms

Pages: /library/lane/ (the roots, letter by letter) and /library/lane/<root>/ (one root, all its entries).
"""
import re
import unicodedata

from search.db_utils import execute_query

WORK = 'lane'
TITLE = 'Lane’s Arabic-English Lexicon'
CREDIT_HTML = ('Edward William Lane, <i>An Arabic-English Lexicon</i> (London: Williams and Norgate, 1863–93). '
               'Text provided by Perseus Digital Library, with funding from The U.S. Department of Education and '
               'The Max Planck Society; corrections by the Alpheios Project and the '
               '<a href="https://github.com/laneslexicon/lexicon_xml">laneslexicon project</a>. '
               'Licensed <a href="https://creativecommons.org/licenses/by-sa/3.0/us/">CC BY-SA 3.0 US</a>.')
CACHE_PREFIX = 'library_lane_v1_'

LANE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS library.form_index (
    work      text NOT NULL REFERENCES library.work(key) ON DELETE CASCADE,
    form_key  text NOT NULL,
    form      text NOT NULL,
    entry_id  bigint NOT NULL REFERENCES library.entry(id) ON DELETE CASCADE,
    rank      smallint NOT NULL
);
CREATE INDEX IF NOT EXISTS library_form_index_key_idx ON library.form_index (work, form_key);
CREATE INDEX IF NOT EXISTS library_form_index_entry_idx ON library.form_index (entry_id);
"""


def ensure_schema(cursor):
    from search import library as lib
    lib.ensure_schema(cursor)
    cursor.execute(LANE_SCHEMA_SQL)


# ---- Perseus transliteration -> Arabic script ---------------------------------------------------------
# Letters and vowel signs (Buckwalter), plus Perseus's marks written after the letter they sit on:
# ^ hamza above (A^ = أ, w^ = ؤ, y^ = ئ), _ hamza below (A_ = إ), = madda (A= = آ), @ wasla (A@ = ٱ).
_LETTERS = {
    "'": 'ء', '|': 'آ', '>': 'أ', 'O': 'أ', '&': 'ؤ', 'W': 'ؤ', '<': 'إ', 'I': 'إ', '}': 'ئ', 'A': 'ا', 'b': 'ب',
    'p': 'ة', 't': 'ت', 'v': 'ث', 'j': 'ج', 'H': 'ح', 'x': 'خ', 'd': 'د', '*': 'ذ', 'r': 'ر', 'z': 'ز', 's': 'س',
    '$': 'ش', 'S': 'ص', 'D': 'ض', 'T': 'ط', 'Z': 'ظ', 'E': 'ع', 'g': 'غ', 'f': 'ف', 'q': 'ق', 'k': 'ك', 'l': 'ل',
    'm': 'م', 'n': 'ن', 'h': 'ه', 'w': 'و', 'Y': 'ى', 'y': 'ي', '{': 'ٱ', '`': '\u0670',
    'F': '\u064B', 'N': '\u064C', 'K': '\u064D', 'a': '\u064E', 'u': '\u064F', 'i': '\u0650', '~': '\u0651',
    'o': '\u0652', '^': '\u0654', '_': '\u0655', '=': '\u0653',
    'P': 'پ', 'J': 'چ', 'C': 'چ', 'V': 'ڤ', 'G': 'گ', 'L': 'ل', '?': '؟', ',': '،', ';': '؛', '-': 'ـ',
}


def to_arabic(text):
    """Perseus's transliteration in Arabic script (NFC, so ا + hamza above becomes أ)."""
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == 'A' and text[i + 1:i + 2] == '@':
            out.append('ٱ')
            i += 2
            continue
        if ch == '@':
            i += 1
            continue
        out.append(_LETTERS.get(ch, ch))
        i += 1
    return unicodedata.normalize('NFC', ''.join(out))


_MARKS = re.compile('[\u0610-\u061A\u064B-\u065F\u0670\u0640\u06D6-\u06ED]')
_FOLD = str.maketrans({'ٱ': 'ا', 'ى': 'ي', 'ة': 'ه', 'ک': 'ك', 'ی': 'ي'})


def ar_key(text):
    """A matching key for an Arabic word: no vowel signs, hamza seats and alef forms folded
    (أ إ آ ٱ -> ا, ؤ -> و, ئ ى -> ي, ة -> ه); a standalone ء is kept."""
    s = unicodedata.normalize('NFD', text or '')
    s = _MARKS.sub('', s)
    s = unicodedata.normalize('NFC', s).translate(_FOLD)
    return re.sub(r'[^\u0621-\u064A]', '', s)


# ---- parsing the TEI ----------------------------------------------------------------------------------
def _attr(el, name):
    return el.get(name) or ''


def _span(lang, text, rtl=True, cls=None):
    from html import escape
    c = f' class="{cls}"' if cls else ''
    return f'<span lang="{lang}"{" dir=\"rtl\"" if rtl else ""}{c}>{escape(text)}</span>'


_SENSE = re.compile(r'\s*-([A-Za-z])(\d+)-\s*')


def _text(s):
    """Running English text: Lane's sense marks become separators (― stays; -A2- starts a new meaning)."""
    from html import escape
    s = re.sub(r'\s+', ' ', s)
    s = _SENSE.sub(lambda m: ' <span class="lane-sep">‖</span> ' if m.group(1).isupper() else ' ', escape(s))
    return s


def _html(el, forms, pages, gloss):
    """HTML for an element's content; collects Arabic forms (orth), page breaks and italic renderings."""
    out = [_text(el.text or '')]
    for ch in el:
        tag = ch.tag
        lang = _attr(ch, 'lang')
        if tag == 'hi':
            out.append(f'<i>{_html(ch, forms, pages, None)}</i>')
        elif tag in ('foreign', 'orth') and lang == 'ar':
            raw = ''.join(ch.itertext()).strip()
            if raw and raw != '*':
                ar = to_arabic(raw)
                kind = 'orth' if tag == 'orth' else 'foreign'
                forms.append((ar, 0 if kind == 'orth' and _attr(ch, 'extent') == 'full' else (1 if kind == 'orth' else 2)))
                out.append(_span('ar', ar, cls='lane-ar' + (' lane-xref' if _attr(ch, 'type') == 'arrow' else '')))
        elif tag in ('foreign', 'orth') and lang == 'he':
            out.append(_span('he', ''.join(ch.itertext()).strip()))
        elif tag == 'G' or (tag == 'orth' and lang in ('gr', 'greek')):
            out.append(_span('grc', ''.join(ch.itertext()).strip(), rtl=False))
        elif tag == 'pb':
            n = _attr(ch, 'n')
            pages.append(n)
            out.append(f'<span class="lane-pb" data-page="{n}">[p. {n}]</span>')
        elif tag == 'form':
            out.append(_html(ch, forms, pages, gloss))
        elif tag == 'itype':
            out.append(f'<span class="lane-itype">{_text("".join(ch.itertext()).strip())}</span> ')
        else:
            out.append(_html(ch, forms, pages, gloss))
        out.append(_text(ch.tail or ''))
    return ''.join(out)


_ITALIC = re.compile(r'<i>(.*?)</i>', re.S)


def _gloss(html):
    """Lane's first English rendering: the first run of italics, with the short asides between its pieces
    ("He (a man) was ..."), up to about 90 characters. An entry that only refers on: "see ...". """
    from html import unescape
    plain = lambda t: re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', '', t)))
    runs = [m for m in _ITALIC.finditer(html) if re.search('[A-Za-z]', plain(m.group(1)))]
    if not runs:
        m = re.match(r'\s*(?:<[^>]+>[^<]*</span>\s*)?:?\s*(see\s+(?:<span[^>]*>[^<]*</span>))', html)
        return plain(m.group(1)).strip() if m else ''
    text = plain(runs[0].group(1))
    end = runs[0].end()
    if re.fullmatch(r'\s*i\.\s*q\.?\s*', text):          # "i. q." (idem quod): the same as the next word
        m = re.match(r'[^<]{0,12}<span lang="ar"[^>]*>([^<]+)</span>', html[end:])
        return f'same as {plain(m.group(1)).strip()}' if m else 'same as'
    for m in runs[1:]:
        gap = plain(html[end:m.start()])
        short = len(text.strip(' ,')) < 12          # "He," or "It (a day)": keep going
        if len(gap) > (40 if short else 24) or re.search(r'[;:.‖]', gap) or re.search(r'[;:.]\s*$', text) or \
                len(text) > 60 or \
                (re.search(r'\bor\b', gap) and not short):
            break
        text += gap + plain(m.group(1))
        end = m.end()
    g = re.sub(r'[\[\]]', '', text)
    g = re.split(r';\s*or\b', g)[0]
    g = re.sub(r'(?:\s+(?:and|or|,))+\s*$', '', g.strip(' ,;:.')).strip(' ,;:.')
    return (g[:87].rstrip() + '…') if len(g) > 90 else g


ALPHABET = 'ابتثجحخدذرزسشصضطظعغفقكلمنهوي'


def letter_of(raw):
    """The letter a Perseus file is filed under, as Lane orders them (ى is filed as ي)."""
    a = ar_key(to_arabic(raw))[:1] or ''
    return {'ء': 'ا'}.get(a, a)


def file_order(path):
    """Sort key for the Perseus files: the alphabet, then the part number (k0, k1)."""
    import os
    with open(path, encoding='utf-8') as fh:
        head = fh.read(4000)
    m = re.search(r'<title>\s*<foreign lang="ar">([^<]+)</foreign>', head)
    letter = letter_of(m.group(1)) if m else ''
    part = re.search(r'(\d+)\.xml$', os.path.basename(path))
    return (ALPHABET.index(letter) if letter in ALPHABET else 99, int(part.group(1)) if part else 0)


def parse_file(path):
    """Yield the roots of one Perseus file: {'root': Arabic, 'root_bw', 'letter', 'entries': [{source_id,
    key_bw, headword, itype, gloss, html, forms: [(arabic, rank)], page, pages}]}. `page` is the Lane page
    the entry starts on (the last page break before it)."""
    import xml.etree.ElementTree as ET
    tree = ET.parse(path)
    root_el = tree.getroot()
    current_page = [None]
    for div1 in root_el.iter('div1'):
        letter_raw = div1.get('n') or ''
        for div2 in div1.iter('div2'):
            if div2.get('type') != 'root':
                continue
            root_bw = div2.get('n') or ''
            out = {'root': to_arabic(root_bw), 'root_bw': root_bw, 'letter': letter_of(letter_raw), 'entries': []}
            for el in div2:
                if el.tag == 'pb':
                    current_page[0] = el.get('n')
                    continue
                if el.tag != 'entryFree':
                    for pb in el.iter('pb'):
                        current_page[0] = pb.get('n')
                    continue
                forms, pages, runs = [], [], None
                start_page = current_page[0]
                body = _html(el, forms, pages, runs).strip()
                if pages:
                    current_page[0] = pages[-1]
                itype = ''
                form_el = el.find('form')
                head = ''
                if form_el is not None:
                    it = form_el.find('itype')
                    itype = (''.join(it.itertext()).strip() if it is not None else '')
                    for o in form_el.findall('orth'):
                        t = ''.join(o.itertext()).strip()
                        if t and t != '*':
                            head = to_arabic(t)
                            break
                if not head:
                    head = to_arabic(el.get('key') or '') or out['root']
                out['entries'].append({
                    'source_id': el.get('id') or '', 'key_bw': el.get('key') or '', 'headword': head,
                    'itype': itype, 'gloss': _gloss(body), 'html': body, 'forms': forms,
                    'page': start_page or (pages[0] if pages else None), 'pages': pages,
                })
            if out['entries']:
                yield out


def root_slug(root):
    """The root as it appears in a URL: its letters without signs (كتب)."""
    return ar_key(root) or root


def root_href(root, anchor=''):
    from urllib.parse import quote
    return f'/library/lane/{quote(root_slug(root))}/' + (f'#{anchor}' if anchor else '')


# ---- finding a cited Arabic word ----------------------------------------------------------------------
_LOOKUP_SQL = """SELECT f.form_key, f.form, f.rank, e.id, e.source_id, e.headword, e.section, e.gloss, e.page, e.base
                   FROM library.form_index f JOIN library.entry e ON e.id = f.entry_id
                  WHERE f.work = %s AND f.form_key = ANY(%s)"""
_ROOT_SQL = """SELECT DISTINCT ON (e.base) e.base, e.headword, 5, e.id, e.source_id, e.headword, e.section, e.gloss,
                      e.page, e.base
                 FROM library.entry e WHERE e.work = %s AND e.base = ANY(%s) ORDER BY e.base, e.id"""
_WEAK = re.compile('[اويء]')


def _fits(root_key, form_key):
    """Whether a root's strong letters occur, in order, in a word (its weak letters ا و ي ء may come and go)."""
    if root_key == form_key:
        return True
    strong = _WEAK.sub('', root_key)
    if len(strong) < 2:           # أى, وأى: would fit almost any word
        return False
    it = iter(_WEAK.sub('', form_key))
    return all(ch in it for ch in strong)


def lookup(forms):
    """{form (as given): {'headword', 'root', 'gloss', 'page', 'href'}} for the Arabic words Lane has, in two
    queries for all of them. Candidates: every entry where Lane gives the word as a form, and the root
    itself when the word is a bare root. The best: a root whose letters fit the word, the root that is the
    word, the same vowels, Lane's headword over a form inside an entry, then the earlier entry."""
    wanted = {}
    for f in forms:
        k = ar_key(f)
        if len(k) >= 2:
            wanted.setdefault(k, []).append(f)
    if not wanted:
        return {}
    try:
        rows = execute_query(_LOOKUP_SQL, (WORK, list(wanted)), fetch='all') or []
        rows += execute_query(_ROOT_SQL, (WORK, list(wanted)), fetch='all') or []
    except Exception:
        return {}
    by_key = {}
    for row in rows:
        by_key.setdefault(row[0], []).append(row)
    out = {}
    for k, given in wanted.items():
        cands = by_key.get(k)
        if not cands:
            continue
        for g in given:
            gn = unicodedata.normalize('NFC', g)
            best = min(cands, key=lambda r: (0 if _fits(r[9], k) else 1, 0 if r[9] == k else 1,
                                             0 if r[1] == gn else 1, r[2], r[3]))
            if not _fits(best[9], k):
                continue      # only under a root the word cannot come from: Lane quotes it, he does not define it
            out[g] = {'headword': best[5], 'root': best[6], 'gloss': best[7] or '', 'page': best[8],
                      'href': root_href(best[6], best[4])}
    return out


_AR_SPAN = re.compile(r'<span lang="ar" dir="rtl">([^<]+)</span>')


def link_arabic(htmls):
    """The same HTML strings with every Arabic span Lane has turned into a link to his entry, its title
    giving Lane's gloss. One lookup for all the strings."""
    from html import escape, unescape
    words = set()
    for h in htmls:
        for m in _AR_SPAN.finditer(h or ''):
            for w in unescape(m.group(1)).split():
                words.add(w)
    found = lookup(words) if words else {}
    if not found:
        return list(htmls)

    def one(m):
        parts = []
        for w in re.split(r'(\s+)', unescape(m.group(1))):
            hit = found.get(w)
            if hit:
                title = f"Lane: {hit['gloss'] or hit['headword']} (root {hit['root']}, p. {hit['page']})"
                parts.append(f'<a class="lib-lane" href="{hit["href"]}" title="{escape(title)}">{escape(w)}</a>')
            else:
                parts.append(escape(w))
        return '<span lang="ar" dir="rtl">' + ''.join(parts) + '</span>'

    return [_AR_SPAN.sub(one, h) if h else h for h in htmls]


# ---- the reading pages -------------------------------------------------------------------------------
INDEX_CACHE_KEY = CACHE_PREFIX + 'index'


def letters():
    """[{'letter', 'roots': [{'root', 'href', 'gloss', 'entries'}]}] in Lane's order, cached a day. A root Lane
    treats in two places (كتب) is listed once."""
    from search.db_utils import safe_cache_get, safe_cache_set
    cached = safe_cache_get(INDEX_CACHE_KEY)
    if cached is not None:
        return cached
    try:
        rows = execute_query("""SELECT raw->>'letter', base, min(section), min(id), count(*),
                                       (array_agg(gloss ORDER BY id) FILTER (WHERE gloss <> ''))[1]
                                  FROM library.entry WHERE work = %s GROUP BY 1, 2 ORDER BY min(id)""",
                             (WORK,), fetch='all') or []
    except Exception:
        return []
    out = []
    for letter, _base, root, _first, n, gloss in rows:
        if not out or out[-1]['letter'] != letter:
            out.append({'letter': letter, 'href': letter_href(letter), 'roots': []})
        out[-1]['roots'].append({'root': root, 'href': root_href(root), 'gloss': gloss or '', 'entries': n})
    safe_cache_set(INDEX_CACHE_KEY, out, 60 * 60 * 24)
    return out


def letter_href(letter):
    from urllib.parse import quote
    return f'/library/lane/letter/{quote(letter)}/'


def stats():
    idx = letters()
    return {'roots': sum(len(l['roots']) for l in idx), 'entries': sum(r['entries'] for l in idx for r in l['roots'])}


def root_page(slug):
    """One root: {'root', 'letter', 'entries': [{id, headword, itype, gloss, html, page}], 'pages': [first,
    last], 'prev', 'next', 'hebrew': [Gesenius-Buhl entries that cite a word of this root]} or None."""
    from search.db_utils import safe_cache_get, safe_cache_set
    key = ar_key(slug)
    if not key:
        return None
    cache_key = CACHE_PREFIX + 'root_' + key
    cached = safe_cache_get(cache_key)
    if cached is not None:
        return cached or None
    try:
        rows = execute_query("""SELECT id, source_id, headword, morph, gloss, body_html, page, section, raw->>'letter'
                                  FROM library.entry WHERE work = %s AND base = %s ORDER BY id""",
                             (WORK, key), fetch='all') or []
    except Exception:
        return None
    if not rows:
        safe_cache_set(cache_key, {}, 60 * 60)
        return None
    entries = [{'id': r[1], 'headword': r[2], 'itype': r[3] or '', 'gloss': r[4] or '', 'html': r[5] or '',
                'page': r[6]} for r in rows]
    pages = sorted({int(e['page']) for e in entries if (e['page'] or '').isdigit()})
    flat = [r for l in letters() for r in l['roots']]
    pos = next((i for i, r in enumerate(flat) if ar_key(r['root']) == key), None)
    result = {
        'root': rows[0][7], 'key': key, 'letter': rows[0][8], 'letter_href': letter_href(rows[0][8]),
        'entries': entries, 'pages': [pages[0], pages[-1]] if pages else [],
        'prev': flat[pos - 1] if pos else None,
        'next': flat[pos + 1] if pos is not None and pos + 1 < len(flat) else None,
        'hebrew': buhl_citations().get(key, []),
    }
    safe_cache_set(cache_key, result, 60 * 60 * 24)
    return result


def buhl_citations():
    """{Lane root key: [{headword, homonym, href, strongs, form}]}: the Gesenius-Buhl entries whose Arabic
    cognates Lane has, by the root they were found under. Cached a day."""
    from search.db_utils import safe_cache_get, safe_cache_set
    from search import library as lib
    cache_key = CACHE_PREFIX + 'buhl_citations'
    cached = safe_cache_get(cache_key)
    if cached is not None:
        return cached
    try:
        rows = execute_query("""SELECT e.headword, e.homonym, e.source_id, e.raw->'pages'->0,
                                       (SELECT min(es.strongs) FROM library.entry_strongs es WHERE es.entry_id = e.id),
                                       x->>'form'
                                  FROM library.entry e, jsonb_array_elements(e.raw->'cognates') x
                                 WHERE e.work = %s AND e.section IN ('hebrew', 'aramaic')
                                   AND x->>'lang' IN ('ar.', 'Arabic', 'arab.')""",
                             (lib.BUHL,), fetch='all') or []
    except Exception:
        return {}
    import json
    words = {w for r in rows if r[5] for w in r[5].split()}
    found = lookup(words)
    out = {}
    for headword, hom, sid, page, strongs, form in rows:
        hits = [found[w] for w in (form or '').split() if w in found]
        if not hits:
            continue
        if isinstance(page, str):
            page = json.loads(page)
        href = lib.buhl_page_href(lib.buhl_label(page), sid) if page else ''
        key = ar_key(hits[0]['root'])
        lst = out.setdefault(key, [])
        if not any(x['href'] == href for x in lst):
            lst.append({'headword': headword, 'homonym': lib.ROMAN_TEXT.get(hom) if hom else None, 'href': href,
                        'strongs': strongs, 'form': form})
    safe_cache_set(cache_key, out, 60 * 60 * 24)
    return out


def search(q, limit=60):
    """Entries for an Arabic word (by its letters) or an English meaning (in Lane's gloss)."""
    q = (q or '').strip()[:60]
    if not q:
        return []
    try:
        if re.search('[\u0600-\u06FF]', q):
            k = ar_key(q)
            rows = execute_query("""SELECT DISTINCT ON (e.id) e.source_id, e.headword, e.section, e.gloss, e.page, f.rank
                                      FROM library.form_index f JOIN library.entry e ON e.id = f.entry_id
                                     WHERE f.work = %s AND f.form_key = %s ORDER BY e.id, f.rank""",
                                 (WORK, k), fetch='all') or []
            rows = sorted(rows, key=lambda r: (r[5], ar_key(r[2]) != k))[:limit]
            if not rows:
                rows = execute_query("""SELECT source_id, headword, section, gloss, page, 0 FROM library.entry
                                         WHERE work = %s AND base = %s ORDER BY id LIMIT %s""",
                                     (WORK, k, limit), fetch='all') or []
        else:
            like = '%' + re.sub(r'[%_\\]', '', q) + '%'
            rows = execute_query("""SELECT source_id, headword, section, gloss, page, 0 FROM library.entry
                                     WHERE work = %s AND gloss ILIKE %s
                                     ORDER BY (gloss ILIKE %s) DESC, length(gloss), id LIMIT %s""",
                                 (WORK, like, q + '%', limit), fetch='all') or []
    except Exception:
        return []
    return [{'href': root_href(r[2], r[0]), 'headword': r[1], 'root': r[2], 'gloss': r[3] or '', 'page': r[4]}
            for r in rows]
