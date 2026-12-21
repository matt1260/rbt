"""The non-biblical Dead Sea Scrolls: the Community Rule, the Damascus Document, the Hodayot, the Temple
Scroll and some 700 more, word by word, each word tied to the lexicon.

The text is Martin G. Abegg Jr.'s transcription (as converted by the CACCHT project, github.com/ETCBC/dss,
CC BY-NC 4.0), exported by reports/dss-2026-12-21/nonbiblical/dss_export_nonbib.py and loaded by
`manage.py import_library_dss_texts` into library.dss_text: one row per written word (prefixes joined, as
written), with its letters, a mask (p preserved, u uncertain, x unreadable, r restored by the editor, g a gap)
and the Strong's numbers of its parts. Abegg's lexemes were tied to Strong's numbers by match_lex.py: mostly
by lining the biblical scrolls up with the Masoretic text, where each lexeme meets the word it stands for.

Scroll pages /library/scrolls/<scroll>/ give the text column by column (fragment by fragment); the lexicon
and the verse inspector show where a word is used (word_uses).
"""
import html
import re

from search.db_utils import execute_query

WORK = 'dss_texts'
TITLE = 'The Dead Sea Scrolls'
CREDIT_HTML = ('Transcriptions by Martin G. Abegg Jr., converted by the CACCHT project '
               '(<a href="https://github.com/ETCBC/dss">ETCBC/dss</a>), licensed '
               '<a href="https://creativecommons.org/licenses/by-nc/4.0/">CC BY-NC</a>; words tied to Strong’s '
               'numbers by RBT. Names and images: <a href="https://www.deadseascrolls.org.il/">Leon Levy Dead Sea '
               'Scrolls Digital Library</a>, Israel Antiquities Authority.')
CACHE_PREFIX = 'library_qumran_v2_'

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS library.dss_text_scroll (
    scroll   text PRIMARY KEY,
    name     text,
    iaa_url  text,
    words    integer NOT NULL DEFAULT 0,
    aramaic  integer NOT NULL DEFAULT 0,
    sort     integer NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS library.dss_text (
    seq       integer PRIMARY KEY,
    scroll    text NOT NULL,
    fragment  text,
    line      text,
    letters   text NOT NULL,
    mask      text NOT NULL,
    aramaic   boolean NOT NULL DEFAULT false,
    lexes     text,
    morphs    text,
    strongs   text[]
);
CREATE INDEX IF NOT EXISTS library_dss_text_scroll_idx ON library.dss_text (scroll, seq);
CREATE INDEX IF NOT EXISTS library_dss_text_strongs_idx ON library.dss_text USING gin (strongs);
"""

# Abegg's scroll sigla that are not "<cave>Q<number>"
SITES = [
    (re.compile(r'^(\d+)Q'), lambda m: (int(m.group(1)), f'Qumran Cave {m.group(1)}')),
    (re.compile(r'^CD'), lambda m: (20, 'Cairo Genizah')),
    (re.compile(r'^Mas'), lambda m: (21, 'Masada')),
    (re.compile(r'^Mur'), lambda m: (22, 'Wadi Murabbaʿat')),
    (re.compile(r'^(\d+/\d+|X)?Hev', re.I), lambda m: (23, 'Naḥal Ḥever')),
    (re.compile(r'.'), lambda m: (24, 'Other sites')),
]


_READY = False


def ready():
    """Whether library.dss_text exists (it does once import_library_dss_texts has run). Asked with to_regclass,
    which never raises: a failed query would abort the caller's transaction (the lexicon page's)."""
    global _READY
    if not _READY:
        try:
            row = execute_query("SELECT to_regclass('library.dss_text') IS NOT NULL", fetch='one')
            _READY = bool(row and row[0])
        except Exception:
            return False
    return _READY


def ensure_schema(cursor):
    cursor.execute('CREATE SCHEMA IF NOT EXISTS library')
    cursor.execute(SCHEMA_SQL)


def site_of(scroll):
    """(order, name) of the cave or site a scroll comes from: 1QS -> (1, 'Qumran Cave 1')."""
    for rx, fn in SITES:
        m = rx.match(scroll)
        if m:
            return fn(m)
    return 24, 'Other sites'


def sort_key(scroll):
    """1QHa < 1QS < 1Q20 < 4Q7 < 4Q171 < 11Q19 < CD: by site, then number, then the rest."""
    order, _ = site_of(scroll)
    tail = scroll.split('Q', 1)[1] if re.match(r'^\d+Q', scroll) else scroll
    m = re.match(r'^([A-Za-z/]*?)(\d*)(.*)$', tail)
    letters, num, rest = m.group(1), m.group(2), m.group(3)
    return order, int(num) if num else 0, letters + rest, scroll


def scroll_slug(scroll):
    return scroll.replace('/', '-')


PAGE_WORDS = 2500     # a long scroll (the Temple Scroll, the Hodayot) is split into pages of whole columns


def scroll_href(scroll, fragment=None, line=None, page=1):
    url = f'/library/scrolls/{scroll_slug(scroll)}/' + (f'{page}/' if page and page > 1 else '')
    return url + f'#{anchor(fragment, line)}' if fragment is not None else url


def line_href(scroll, fragment, line):
    """The page and anchor of one line, for links from elsewhere (word_uses)."""
    pages = layout(scroll_slug(scroll))
    return scroll_href(scroll, fragment, line, page=(pages or {}).get('page_of', {}).get(fragment or '', 1))


# a fragment's own letter (7a, 9a_c) is never i, v or x: those start the column number (2 i, 3 iv)
_ROMAN = re.compile(r'^(.*?\d(?:[a-hj-uwyz](?:_[a-z])?)?)(i{1,3}|iv|vi{0,3}|ix|x{1,2}i{0,3})$')


def frag_label(fragment):
    """Abegg's fragment field as cited: '3' (a column) -> '3'; 'f2i' -> '2 i'; 'f2+2a_c' -> '2+2a–c'."""
    f = fragment or ''
    if not f.startswith('f'):
        return f
    pieces = []
    for piece in f[1:].split('+'):
        m = _ROMAN.match(piece)
        pieces.append(f'{m.group(1)} {m.group(2)}' if m else piece)
    return '+'.join(pieces).replace('_', '–')


def is_column(fragment):
    return bool(fragment) and fragment.isdigit()


def cite(scroll, fragment, line):
    """'1QS 3:13' for a column, '4Q266 2 i 13' for a fragment."""
    if is_column(fragment):
        return f'{scroll} {fragment}:{line}'
    return f'{scroll} {frag_label(fragment)} {line}'.strip()


def anchor(fragment, line):
    return re.sub(r'[^A-Za-z0-9]+', '-', f'l-{fragment or ""}-{line or ""}').strip('-')


def display_name(name):
    """'Instruction d' -> 'Instruction<sup>d</sup>' (the manuscript's copy letter), as HTML."""
    name = html.escape(name or '')
    return re.sub(r' ([a-z]{1,2})$', r'<sup>\1</sup>', name)


def word_html(letters, mask, title=None, href=None, hit=False, compact=False):
    """One written word as HTML: restored letters inside [ ] and faint, uncertain ones dotted, unreadable as ◦.
    compact (the scroll pages, thousands of words): <i> restored, <u> uncertain, a bare <a href> or plain text;
    the page's script adds the glosses."""
    if mask == 'g':
        return '…' if compact else '<span class="q-gap" title="a gap in the text">…</span>'
    tags = ({'r': ('<i>[', ']</i>'), 'u': ('<u>', '</u>'), 'x': ('', '')} if compact else
            {'r': ('<span class="q-r">[', ']</span>'), 'u': ('<span class="q-u">', '</span>'),
             'x': ('<span class="q-x">', '</span>')})
    out, run = [], None
    for ch, m in zip(letters, mask):
        kind = m if m in ('r', 'u', 'x') else 'p'
        if kind != run:
            if run in tags:
                out.append(tags[run][1])
            if kind in tags:
                out.append(tags[kind][0])
            run = kind
        out.append('◦' if ch == '?' else html.escape(ch))
    if run in tags:
        out.append(tags[run][1])
    inner = ''.join(out)
    if compact:
        return f'<a href="{href}">{inner}</a>' if href else inner
    cls = 'q-w q-hit' if hit else 'q-w'
    if href:
        t = f' title="{html.escape(title)}"' if title else ''
        return f'<a class="{cls}" href="{href}"{t}>{inner}</a>'
    return f'<span class="{cls}">{inner}</span>'


def survives(mask):
    """Whether any letter of the word can be read on the scroll (p preserved, u uncertain)."""
    return 'p' in mask or 'u' in mask


def _main_strongs(strongs):
    """The number a written word links to: its last part with a number (ל + חיו -> חי)."""
    return strongs[-1] if strongs else None


def lexicon_href(number):
    return f'/lexicon/hebrew/h{number}/'


def scrolls():
    """Every scroll, grouped by site: [{'site': 'Qumran Cave 1', 'scrolls': [{scroll, name, words, ...}]}]."""
    from search.db_utils import safe_cache_get, safe_cache_set
    key = CACHE_PREFIX + 'scrolls'
    hit = safe_cache_get(key)
    if hit is not None:
        return hit
    if not ready():
        return []
    rows = execute_query('SELECT scroll, name, words, aramaic, iaa_url FROM library.dss_text_scroll ORDER BY sort',
                         fetch='all') or []
    groups = []
    for scroll, name, words, aramaic, iaa in rows:
        _, site = site_of(scroll)
        if not groups or groups[-1]['site'] != site:
            groups.append({'site': site, 'scrolls': []})
        groups[-1]['scrolls'].append({
            'scroll': scroll, 'name': name or '', 'name_html': display_name(name), 'words': words,
            'words_shown': f'{words:,}',
            'aramaic': aramaic * 2 > words, 'href': scroll_href(scroll), 'iaa': iaa,
        })
    safe_cache_set(key, groups, 60 * 60 * 24)
    return groups


def stats():
    groups = scrolls()
    return {'scrolls': sum(len(g['scrolls']) for g in groups),
            'words': sum(s['words'] for g in groups for s in g['scrolls'])}


def _glosses():
    from search.library import strongs_glosses
    from search.db_utils import safe_cache_get, safe_cache_set
    key = CACHE_PREFIX + 'glosses'
    hit = safe_cache_get(key)
    if hit is None:
        hit = strongs_glosses()
        safe_cache_set(key, hit, 60 * 60 * 24)
    return hit


def _rows(scroll):
    return execute_query(
        'SELECT fragment, line, letters, mask, strongs FROM library.dss_text WHERE scroll = %s ORDER BY seq',
        (scroll,), fetch='all') or []


def _split(rows):
    """[(fragment, words)] in order, and the page of each fragment: whole columns, about PAGE_WORDS a page."""
    parts = []
    for fragment, _, _, mask, _ in rows:
        if not parts or parts[-1][0] != fragment:
            parts.append([fragment, 0])
        if mask != 'g':
            parts[-1][1] += 1
    page_of, page, count = {}, 1, 0
    for fragment, n in parts:
        if count and count + n > PAGE_WORDS:
            page, count = page + 1, 0
        page_of[fragment or ''] = page
        count += n
    return parts, page_of, page


def layout(slug):
    """{'scroll', 'pages': N, 'page_of': {fragment: page}, 'parts': [(label, fragment, page, first anchor)]}."""
    from search.db_utils import safe_cache_get, safe_cache_set
    key = CACHE_PREFIX + 'layout_' + re.sub(r'[^A-Za-z0-9_-]', '_', slug)
    hit = safe_cache_get(key)
    if hit is not None:
        return hit or None
    info = next((s for g in scrolls() for s in g['scrolls'] if scroll_slug(s['scroll']) == slug), None)
    if info is None:
        safe_cache_set(key, {}, 60 * 60)
        return None
    rows = _rows(info['scroll'])
    parts, page_of, pages = _split(rows)
    first_line = {}
    for fragment, line, *_ in rows:
        first_line.setdefault(fragment or '', line)
    out = {'scroll': info['scroll'], 'pages': pages, 'page_of': page_of,
           'parts': [(frag_label(f), f or '', page_of[f or ''], anchor(f, first_line.get(f or ''))) for f, _ in parts]}
    safe_cache_set(key, out, 60 * 60 * 24)
    return out


def scroll_page(slug, page_no=1):
    """One page of a scroll's text: {'scroll', 'name', ..., 'parts': [{'label', 'column', 'lines': [{'n', 'id',
    'html'}]}], 'page', 'pages', 'jump', 'glosses', 'prev', 'next'} or None."""
    from search.db_utils import safe_cache_get, safe_cache_set
    key = f"{CACHE_PREFIX}scroll_{re.sub(r'[^A-Za-z0-9_-]', '_', slug)}_{int(page_no)}"
    hit = safe_cache_get(key)
    if hit is not None:
        return hit or None
    order = [s for g in scrolls() for s in g['scrolls']]
    index = next((i for i, s in enumerate(order) if scroll_slug(s['scroll']) == slug), None)
    plan = layout(slug) if index is not None else None
    if index is None or not plan or not 1 <= page_no <= plan['pages']:
        safe_cache_set(key, {}, 60 * 60)
        return None
    info = order[index]
    glosses, used = _glosses(), {}
    parts, linked = [], 0
    for fragment, line, letters, mask, strongs in _rows(info['scroll']):
        if plan['page_of'].get(fragment or '', 1) != page_no:
            continue
        if not parts or parts[-1]['fragment'] != fragment:
            parts.append({'fragment': fragment, 'label': frag_label(fragment), 'column': is_column(fragment),
                          'lines': []})
        lines = parts[-1]['lines']
        if not lines or lines[-1]['n'] != line:
            lines.append({'n': line, 'id': anchor(fragment, line), 'words': []})
        number = _main_strongs(strongs)
        if number:
            linked += 1
            used[number] = glosses.get(number, '')
        lines[-1]['words'].append(word_html(letters, mask, href=lexicon_href(number) if number else None,
                                            compact=True))
    for p in parts:
        for ln in p['lines']:
            ln['html'] = ' '.join(ln.pop('words'))
    _, site = site_of(info['scroll'])
    href = lambda n: scroll_href(info['scroll'], page=n)  # noqa: E731
    page = {
        **info, 'site': site, 'parts': parts, 'linked': linked, 'glosses': used,
        'page': page_no, 'pages': plan['pages'], 'page_hrefs': [href(n) for n in range(1, plan['pages'] + 1)],
        'page_href': href(page_no),
        'jump': [{'label': label, 'href': (href(pg) if pg != page_no else '') + '#' + a}
                 for label, _, pg, a in plan['parts']],
        'columns': sum(1 for x in plan['parts'] if is_column(x[1])),
        'fragments': sum(1 for x in plan['parts'] if not is_column(x[1])),
        'prev': order[index - 1] if index else None,
        'next': order[index + 1] if index + 1 < len(order) else None,
        'prev_page': href(page_no - 1) if page_no > 1 else None,
        'next_page': href(page_no + 1) if page_no < plan['pages'] else None,
    }
    safe_cache_set(key, page, 60 * 60 * 24)
    return page


_USES_SQL = """
SELECT t.scroll, t.fragment, t.line, t.seq, t.mask, s.name, s.words
  FROM library.dss_text t JOIN library.dss_text_scroll s ON s.scroll = t.scroll
 WHERE t.strongs @> ARRAY[%s]::text[]
"""


def word_uses(number, samples=8):
    """Where a Strong's number is used in the non-biblical scrolls. A word the editors restored whole is not
    evidence of the scroll's text: it is left out of the counts and samples and only totalled in 'restored'.
    {'count', 'scrolls': [{scroll, name_html, count, href}], 'samples': [{cite, href, name_html, html}]}."""
    from search.db_utils import safe_cache_get, safe_cache_set
    m = re.search(r'\d+', str(number or ''))
    number = str(int(m.group())) if m else ''
    if not number or number == '0':
        return None
    key = f'{CACHE_PREFIX}uses_{number}_{samples}'
    hit = safe_cache_get(key)
    if hit is not None:
        return hit or None
    if not ready():
        return None
    found = execute_query(_USES_SQL, (number,), fetch='all') or []
    rows = [r for r in found if survives(r[4])]
    if not rows:
        safe_cache_set(key, {}, 60 * 60 * 24)
        return None
    per, names, sizes = {}, {}, {}
    for scroll, fragment, line, seq, mask, name, words in rows:
        per.setdefault(scroll, []).append((fragment, line, seq, mask))
        names[scroll], sizes[scroll] = name, words
    ranked = sorted(per, key=lambda s: (-len(per[s]), sort_key(s)))
    # samples: one line from each of the scrolls that use the word most, the best-preserved use in each
    picks = []
    for scroll in sorted(per, key=lambda s: (-len(per[s]), -sizes[s], sort_key(s))):
        best = max(per[scroll], key=lambda r: (r[3].count('p') / max(len(r[3]), 1), -r[2]))
        picks.append((scroll, best))
        if len(picks) >= samples:
            break
    out_samples = []
    glosses = _glosses()
    for scroll, (fragment, line, seq, _) in picks:
        words = execute_query(
            'SELECT seq, letters, mask, strongs FROM library.dss_text WHERE scroll = %s AND fragment IS NOT DISTINCT '
            'FROM %s AND line IS NOT DISTINCT FROM %s ORDER BY seq', (scroll, fragment, line), fetch='all') or []
        parts = []
        for s, letters, mask, strongs in words:
            n = _main_strongs(strongs)
            parts.append(word_html(letters, mask, hit=(s == seq),
                                   href=lexicon_href(n) if n and s != seq else None,
                                   title=f'H{n} {glosses.get(n, "")}'.strip() if n else None))
        out_samples.append({'cite': cite(scroll, fragment, line), 'href': line_href(scroll, fragment, line),
                            'name_html': display_name(names[scroll]), 'html': ' '.join(parts)})
    result = {
        'count': len(rows), 'restored': len(found) - len(rows), 'scroll_count': len(per),
        'scrolls': [{'scroll': s, 'name_html': display_name(names[s]), 'count': len(per[s]),
                     'href': scroll_href(s)} for s in ranked[:14]],
        'samples': out_samples, 'credit': CREDIT_HTML,
    }
    safe_cache_set(key, result, 60 * 60 * 24)
    return result


def uses_for_words(numbers, samples=3):
    """{'credit', 'words': {'1254': word_uses(...)}} for the verse inspector (at most 40 numbers)."""
    out = {}
    for n in numbers[:40]:
        m = re.search(r'\d+', str(n or ''))
        n = str(int(m.group())) if m else ''
        if n and n != '0' and n not in out:
            uses = word_uses(n, samples=samples)
            if uses:
                out[n] = uses
    return {'credit': CREDIT_HTML, 'words': out}
