"""Gesenius' Hebrew Grammar (Kautzsch-Cowley, 2nd English edition, 1910) in the etymology library
(plan: reports/library-plan-2026-12-15/PLAN.md, kind G).

Text: English Wikisource's transcription (public domain), section by section. The rendered Wikisource
pages drop the verse numbers of GKC's Bible references, so the sections are rendered from the page
transcriptions with every reference swapped for a marker first (reports/gkc-2026-12-21/: the page
wikitext, and one rendered file per section). clean_section() turns that into the site's HTML: Hebrew
marked, GKC's marginal letters as anchors (#58g), § references linked, Bible references linked to the
reader, and every cited verse recorded.

Tables: library.page (work 'gkc': one row per section, label '58', running_head = its title, chunks =
[{'html'}]) and library.verse_cite (work, verse, section and marginal letter, a short snippet).
Pages: /library/gkc/ (contents) and /library/gkc/<section>/. Verse pages ask /word/hebrew/grammar/.
"""
import re
from html import escape, unescape

from search.db_utils import execute_query

WORK = 'gkc'
TITLE = 'Gesenius’ Hebrew Grammar'
CREDIT_HTML = ('Wilhelm Gesenius, <i>Hebrew Grammar</i>, as edited and enlarged by E. Kautzsch, translated by '
               'A. E. Cowley, 2nd English edition (Oxford: Clarendon Press, 1910), public domain. Text transcribed by '
               '<a href="https://en.wikisource.org/wiki/Gesenius%27_Hebrew_Grammar">English Wikisource</a> '
               '(CC BY-SA); Bible references linked to the RBT reader.')
CACHE_PREFIX = 'library_gkc_v1_'
PAGE_OFFSET = 24          # printed page = scan (djvu) page - 24

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS library.verse_cite (
    work      text NOT NULL REFERENCES library.work(key) ON DELETE CASCADE,
    book      text NOT NULL,
    chapter   integer NOT NULL,
    verse     integer NOT NULL,
    label     text NOT NULL,
    anchor    text NOT NULL,
    snippet   text,
    printed   text
);
CREATE INDEX IF NOT EXISTS library_verse_cite_ref_idx ON library.verse_cite (book, chapter, verse);
CREATE INDEX IF NOT EXISTS library_verse_cite_work_idx ON library.verse_cite (work, label);
"""

# GKC's book abbreviations (and the Wikisource transcribers' variants) -> the reader's book names
BOOKS = {
    'Gn': 'Genesis', 'Gen': 'Genesis', 'Ex': 'Exodus', 'Lv': 'Leviticus', 'Lev': 'Leviticus', 'Nu': 'Numbers',
    'Dt': 'Deuteronomy', 'Jos': 'Joshua', 'Ju': 'Judges', 'Jud': 'Judges', 'Ru': 'Ruth', '1 S': '1 Samuel',
    '2 S': '2 Samuel', '1 K': '1 Kings', '2 K': '2 Kings', '1 Ch': '1 Chronicles', '1 Chr': '1 Chronicles',
    '2 Ch': '2 Chronicles', 'Ezr': 'Ezra', 'Neh': 'Nehemiah', 'Est': 'Esther', 'Jb': 'Job', 'Job': 'Job',
    'Ps': 'Psalms', 'PsPs': 'Psalms', 'ψ': 'Psalms', 'Pr': 'Proverbs', 'Ec': 'Ecclesiastes', 'Ct': 'Song of Solomon',
    'Cant': 'Song of Solomon', 'Is': 'Isaiah', 'Jer': 'Jeremiah', 'Je': 'Jeremiah', 'La': 'Lamentations',
    'Lam': 'Lamentations', 'Ez': 'Ezekiel', 'Eze': 'Ezekiel', 'Dn': 'Daniel', 'Ho': 'Hosea', 'Hos': 'Hosea',
    'Jo': 'Joel', 'Joel': 'Joel', 'Am': 'Amos', 'Amos': 'Amos', 'Ob': 'Obadiah', 'Jon': 'Jonah', 'Mi': 'Micah',
    'Mic': 'Micah', 'Na': 'Nahum', 'Nah': 'Nahum', 'Hb': 'Habakkuk', 'Hab': 'Habakkuk', 'Zp': 'Zephaniah',
    'Hag': 'Haggai', 'Zc': 'Zechariah', 'Mal': 'Malachi',
    'John': 'John', 'Jn': 'John', 'Acts': 'Acts', 'Rv': 'Revelation', 'St. Mark': 'Mark',
}
NT_BOOKS = {'John', 'Acts', 'Revelation', 'Mark'}

PARTS = [   # (first section, key, name)
    (1, 'introduction', 'Introduction'),
    (5, 'first', 'First Part: Elementary Principles, or the Sounds and Characters'),
    (30, 'second', 'Second Part: Etymology, or the Parts of Speech'),
    (98, 'third', 'Third Part: Syntax'),
]
FRONT = {
    'translators_preface': 'Translator’s Preface', 'from_the_german_preface': 'From the German Preface',
    'list_of_abbreviations': 'List of Abbreviations', 'additions_and_corrections': 'Additions and Corrections',
    'siloam_inscription': 'The Siloam Inscription',
}


def part_of(number):
    """(key, name) of the part a numbered section belongs to."""
    key, name = 'front', ''
    for first, k, n in PARTS:
        if number >= first:
            key, name = k, n
    return key, name


def section_href(label, letter=''):
    label = {'84': '84a'}.get(str(label), str(label))       # § 84 is printed as two sections, 84a and 84b
    return f'/library/gkc/{label}/' + (f'#{label}{letter}' if letter else '')


def book_of(abbr):
    return BOOKS.get((abbr or '').strip().rstrip('.'))


def ref_href(book, chapter, verse):
    """The reader page for a GKC reference (GKC numbers verses as the Hebrew text does)."""
    from search.seo_utils import book_to_slug
    from search import library as lib
    slug = book_to_slug(book)
    if not slug:
        return None
    try:
        c, v = int(chapter), int(verse)
    except (TypeError, ValueError):
        return f'/{slug}/{int(chapter)}/' if str(chapter).isdigit() else None
    if book not in NT_BOOKS:
        c, v = lib.reader_verse(book, c, v)
    return f'/{slug}/{c}/{v}/'


# ---- cleaning one rendered section ------------------------------------------------------------------
_KEEP = {'p', 'i', 'b', 'em', 'strong', 'sup', 'sub', 'br', 'table', 'tbody', 'thead', 'tr', 'td', 'th', 'span',
         'a', 'ol', 'ul', 'li', 'div', 'abbr', 'small', 'blockquote', 'hr', 'h3', 'h4'}
_DROP = {'style', 'link', 'script', 'meta'}


def _clean_tree(html, label):
    """The rendered Wikisource HTML reduced to the tags and attributes the site keeps, with Hebrew, terms,
    titles, marginal letters and footnotes in the site's own markup."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    for t in soup.find_all(list(_DROP)):
        t.decompose()
    for t in soup.select('.ws-noexport, .mw-editsection'):
        t.decompose()
    # the heading Wikisource builds from {{GHGpar-heading}}: the page shows its own
    for t in soup.find_all(id=re.compile(r'^GHGpar.*-heading$')):
        t.decompose()
    # marginal letters: <a href="#GHGpar-58-a">…<span id="GHGpar-58-a">a</span>…</a>
    for t in soup.find_all(id=re.compile(r'^GHGpar-\d+[ab]?-[a-z]+$')):
        letter = t['id'].rsplit('-', 1)[1]
        anchor = soup.new_tag('a', attrs={'class': 'gkc-m', 'id': f'{label}{letter}', 'href': f'#{label}{letter}'})
        anchor.string = letter
        outer = t
        while outer.parent is not None and outer.parent.name in ('span', 'a') and outer.parent.parent is not None:
            outer = outer.parent
        outer.replace_with(anchor)
    for t in soup.find_all(True):
        if t.parent is None or getattr(t, 'decomposed', False):     # inside something already replaced
            continue
        cls = ' '.join(t.get('class') or [])
        if t.name == 'span' and ('he_GHG' in cls or t.get('lang') in ('hbo', 'he')):
            t.attrs = {'lang': 'he', 'dir': 'rtl'}
        elif t.name == 'span' and 'wst-ghgterm' in cls:
            t.name, t.attrs = 'i', {}
        elif t.name == 'span' and t.get('lang') in ('grc', 'el', 'ar', 'syc', 'arc', 'de', 'la'):
            lang = t['lang']
            t.attrs = {'lang': lang, **({'dir': 'rtl'} if lang in ('ar', 'syc', 'arc') else {})}
        elif t.name == 'cite':
            t.name, t.attrs = 'i', {}
        elif t.name == 'sup' and 'reference' in cls:
            a = t.find('a')
            target = (a.get('href') or '').lstrip('#') if a else ''
            t.attrs = {'class': 'gkc-fn', 'id': t.get('id') or ''}
            if a:
                a.attrs = {'href': '#' + target}
                a.string = re.sub(r'[\[\]]', '', a.get_text())
        elif t.name == 'li' and (t.get('id') or '').startswith('cite_note'):
            t.attrs = {'id': t['id']}
        elif t.name == 'span' and 'mw-cite-backlink' in cls:
            back = t.find('a')
            if back:
                b = soup.new_tag('a', attrs={'href': back.get('href') or '', 'class': 'gkc-back', 'aria-label': 'Back'})
                b.string = '↑'
                t.replace_with(b)
            else:
                t.decompose()
        elif t.name == 'ol' and 'references' in cls:
            t.attrs = {'class': 'gkc-notes'}
        elif t.name == 'a':
            href = t.get('href') or ''
            if t.get('class') == ['gkc-m'] or href.startswith('#'):
                t.attrs = {k: v for k, v in t.attrs.items() if k in ('href', 'id', 'class')}
            else:
                t.unwrap()
        elif t.name == 'abbr':
            t.attrs = {'title': t.get('title', '')}
        elif t.name in ('td', 'th'):
            keep = {k: t[k] for k in ('colspan', 'rowspan') if t.get(k)}
            style = t.get('style') or ''
            if 'center' in style or t.parent and 'center' in (t.parent.get('style') or ''):
                keep['class'] = 'c'
            t.attrs = keep
        elif t.name == 'div':
            style = t.get('style') or ''
            if 'reflist' in cls:
                t.attrs = {'class': 'gkc-reflist'}
            elif 'center' in style or t.get('align') == 'center':
                t.attrs = {'class': 'c'}
            else:
                t.attrs = {}
        elif t.name in _KEEP:
            t.attrs = {k: v for k, v in t.attrs.items() if k in ('id',) and v}
            if t.name == 'span' and not t.attrs:
                t.unwrap()
        else:
            t.unwrap()
    return str(soup)


_MARK = re.compile(r'<a class="gkc-m"[^>]*?\bid="([^"]+)"[^>]*>|⟦([^¦⟧]*)¦([^¦⟧]*)¦([^¦⟧]*)¦([01])⟧|⟪([^¦⟫]*)¦([^⟫]*)⟫|⟨page (\d+)⟩'
                   r'|<sup class="gkc-fn"[^>]*><a href="#(cite_note-[^"]+)"|<li id="(cite_note-[^"]+)"')


def _verses(verse):
    """The verse numbers a GKC verse field names: '7' -> [7], '12.14' -> [12, 14], '3–5' -> [3], '9 ff.' -> [9]."""
    first = re.match(r'\s*(\d+)', verse or '')
    nums = [int(first.group(1))] if first else []
    for extra in re.findall(r'\.\s*(\d+)', verse or ''):
        if int(extra) not in nums:
            nums.append(int(extra))
    return nums


def _show_verse(verse):
    v = (verse or '').strip()
    v = re.sub(r'\s*\.\s*(?=\d)', ', ', v)
    return v


def _plain(html):
    return re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', ' ', html))).strip()


def clean_section(raw_html, label):
    """(html, cites, pages): one section for the site. cites = [(book, chapter, verse, anchor letter,
    snippet, printed page)] for every verse it cites; pages = the printed pages it spans."""
    html = _clean_tree(raw_html, label)
    out, cites, pages = [], [], []
    letter, page, pos = '', None, 0
    notes = {}                                       # footnote -> (letter, page) where it is called
    para = 0                                         # where in `out` the current paragraph or note begins
    for m in _MARK.finditer(html):
        out.append(html[pos:m.start()])
        pos = m.end()
        if m.group(9):                               # a footnote call: the note belongs to this paragraph
            notes[m.group(9)] = (letter, page)
            out.append(m.group(0))
        elif m.group(10):                            # the footnote itself
            letter, page = notes.get(m.group(10), (letter, page))
            out.append(m.group(0))
            para = len(out)
        elif m.group(1):                             # a marginal letter
            letter = m.group(1)[len(label):]
            out.append(m.group(0))
            para = len(out)
        elif m.group(8):                             # a page break of the printed book
            page = int(m.group(8)) - PAGE_OFFSET
            if page > 0:
                pages.append(page)
                out.append(f'<span class="gkc-pg" id="p{page}" title="Page {page} of the 1910 printing">{page}</span>')
        elif m.group(6) is not None and m.group(2) is None:   # a § reference
            num, sub = m.group(6).strip(), m.group(7).strip()
            text = f'§&#8201;{escape(num)}' + (f'<i>{escape(sub)}</i>' if sub and not sub.isdigit() else (f' {escape(sub)}' if sub else ''))
            if re.fullmatch(r'\d+[ab]?', num):
                letter_part = sub if re.fullmatch(r'[a-z]+', sub or '') else ''
                out.append(f'<a class="gkc-sec" href="{section_href(num, letter_part)}">{text}</a>')
            else:
                out.append(text)
        else:                                        # a Bible reference
            abbr, chapter, verse, hide = m.group(2), m.group(3), m.group(4), m.group(5) == '1'
            book = book_of(abbr)
            shown = (f'{chapter}:{_show_verse(verse)}' if verse else chapter)
            label_text = shown if hide else f'{abbr.strip()} {shown}'
            nums = _verses(verse)
            href = ref_href(book, chapter, nums[0] if nums else None) if book else None
            if href:
                out.append(f'<a class="gkc-ref" href="{href}">{escape(label_text)}</a>')
            else:
                out.append(escape(label_text))
            if book and book not in NT_BOOKS and str(chapter).isdigit():
                text = _plain(''.join(out[para:]))
                snippet = text if len(text) <= 120 else re.sub(r'^\S*\s', '', text[-120:])
                for v in nums:
                    cites.append((book, int(chapter), v, letter, snippet, page))
    out.append(html[pos:])
    html = ''.join(out)
    html = re.sub(r'<p>\s*(<span class="gkc-pg"[^>]*>\d+</span>)\s*</p>', r'\1', html)
    html = re.sub(r'<p>\s*</p>', '', html)
    return html, cites, pages


# ---- links from other works ------------------------------------------------------------------------
_SUP = dict(zip('ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ', 'abcdefghijklmnoprstuvwxyz'))
_GES = re.compile(r'(Ges\.?\s*§\s*)(\d{1,3})(?:\s*([ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ]{1,2}))?')


def link_sections(html):
    """Gesenius-Buhl's "Ges. § 52ᵉ" (the grammar's 28th German edition, numbered as Cowley's English) linked
    to the section and paragraph here; text outside tags only."""
    if not html or 'Ges' not in html:
        return html
    parts = re.split(r'(<[^>]+>)', html)
    inside_a = False
    for i, part in enumerate(parts):
        if part.startswith('<'):
            if re.match(r'<a[\s>]', part):
                inside_a = True
            elif part.startswith('</a'):
                inside_a = False
            continue
        if inside_a or '§' not in part:
            continue
        parts[i] = _GES.sub(lambda m: f'<a class="lib-gkc" href="{section_href(m.group(2), "".join(_SUP[c] for c in (m.group(3) or "")))}" '
                                      f'title="Gesenius’ Hebrew Grammar § {m.group(2)}">{m.group(0)}</a>'
                            if 1 <= int(m.group(2)) <= 167 else m.group(0), part)
    return ''.join(parts)


# ---- reading -------------------------------------------------------------------------------------------
CONTENTS_CACHE_KEY = CACHE_PREFIX + 'contents'


def contents():
    """[{'key', 'name', 'sections': [{label, title, href, pages, cites}]}], front matter first. Cached a day."""
    from search.db_utils import safe_cache_get, safe_cache_set
    cached = safe_cache_get(CONTENTS_CACHE_KEY)
    if cached is not None:
        return cached
    try:
        rows = execute_query("""SELECT p.label, p.section, p.running_head, p.first_head,
                                       (SELECT count(*) FROM library.verse_cite c WHERE c.work = p.work AND c.label = p.label)
                                  FROM library.page p WHERE p.work = %s ORDER BY p.seq""", (WORK,), fetch='all') or []
    except Exception:
        return []
    names = {k: n for _f, k, n in PARTS}
    names['front'] = 'Front matter'
    out = []
    for label, part, title, pages, n in rows:
        if not out or out[-1]['key'] != part:
            out.append({'key': part, 'name': names.get(part, ''), 'sections': []})
        out[-1]['sections'].append({'label': label, 'title': title, 'href': section_href(label), 'pages': pages or '',
                                    'cites': n, 'numbered': bool(re.fullmatch(r'\d+[ab]?', label))})
    safe_cache_set(CONTENTS_CACHE_KEY, out, 60 * 60 * 24)
    return out


def section(label):
    """One section: {label, title, part, html, pages, prev, next} or None."""
    flat = [s for p in contents() for s in p['sections']]
    pos = next((i for i, s in enumerate(flat) if s['label'] == label), None)
    if pos is None:
        return None
    rows = execute_query('SELECT running_head, section, chunks, first_head, scan_url FROM library.page '
                         'WHERE work = %s AND label = %s', (WORK, label), fetch='all')
    if not rows:
        return None
    title, part, chunks, pages, url = rows[0]
    if isinstance(chunks, str):
        import json
        chunks = json.loads(chunks)
    names = {k: n for _f, k, n in PARTS}
    return {'label': label, 'title': title, 'part': part, 'part_name': names.get(part, 'Front matter'),
            'html': ''.join(c.get('html', '') for c in chunks or []), 'pages': pages or '', 'source': url,
            'numbered': flat[pos]['numbered'],
            'prev': flat[pos - 1] if pos else None, 'next': flat[pos + 1] if pos + 1 < len(flat) else None}


def verse_cites(book, chapter, verse):
    """GKC's discussions of one verse (the reader's numbering): {'cites': [{label, letter, href, title,
    snippet, page}], 'credit'}. Cached a day."""
    from search.db_utils import safe_cache_get, safe_cache_set
    from search import library as lib
    key = f'{CACHE_PREFIX}verse_{book}_{chapter}_{verse}'
    cached = safe_cache_get(key)
    if cached is not None:
        return cached
    # verse_cite keeps GKC's (Hebrew) numbering; find the Hebrew verse(s) that land on this reader verse
    candidates = {(int(chapter), int(verse))}
    for dc in (-1, 0, 1):
        for dv in range(-30, 31):
            c, v = int(chapter) + dc, int(verse) + dv
            if c > 0 and v > 0 and (c, v) != (int(chapter), int(verse)) and lib.reader_verse(book, c, v) == (int(chapter), int(verse)):
                candidates.add((c, v))
    candidates = {cv for cv in candidates if lib.reader_verse(book, *cv) == (int(chapter), int(verse))}
    try:
        rows = execute_query("""SELECT c.label, c.anchor, c.snippet, c.printed, p.running_head
                                  FROM library.verse_cite c JOIN library.page p ON p.work = c.work AND p.label = c.label
                                 WHERE c.work = %s AND c.book = %s AND (c.chapter, c.verse) IN %s
                                 ORDER BY p.seq, c.anchor""",
                             (WORK, book, tuple(candidates)), fetch='all') or []
    except Exception:
        return {'cites': [], 'credit': ''}
    seen, cites = set(), []
    for label, anchor, snippet, printed, title in rows:
        if (label, anchor) in seen:
            continue
        seen.add((label, anchor))
        cites.append({'label': label, 'letter': anchor, 'href': section_href(label, anchor), 'title': title,
                      'snippet': snippet or '', 'page': printed})
    result = {'cites': cites, 'credit': CREDIT_HTML if cites else ''}
    safe_cache_set(key, result, 60 * 60 * 24)
    return result
