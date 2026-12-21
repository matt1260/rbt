"""David Kimhi's (Radak's) Sefer HaShorashim, the Book of Roots (Provence, about 1210), in the etymology library
(plan: reports/library-plan-2026-12-15/PLAN.md, tier 2).

Hebrew text digitized by Sefaria, public domain. The English was made for the RBT; the quotations stay in Hebrew,
link to the verse, and carry the RBT's rendering of the word he quotes them for. Loaded letter by letter as the
translation goes on: `manage.py import_library_radak <json>`, from reports/tier2-2026-12-21/radak/export.py.

Tables (search/library.py SCHEMA_SQL): library.entry, one row per root (section = the letter's name, raw =
{n, slug, en, he, p, notes, levita?}), and library.entry_strongs, the Strong's numbers of the words he quotes verses for
(method = 'root:5' when the word is of this root, 'other:1' when he only brings it in; the number counts quotations).
In `en` and `he` a piece stands as <k>; p[k] = {q: Hebrew with <b>, r: [book, chapter, verse] in the reader's
numbering, t: a Talmud or Midrash reference, w: [hebrewdata refs], s: [Strong's], x: 1 when the words were not found
in the verse}. `notes` are Elijah Levita's (1469-1549), {en, he, p}; an entry that is only his has levita = 1.

Pages: /library/radak/ (the letters and every root) and /library/radak/<root>/ (one root).
"""
import re
from html import escape
from urllib.parse import quote

from search.db_utils import execute_query
from search.menahem import HEBREW, LETTERS, _HEB, _lemmas, _raw, _verse, renderings

WORK = 'radak'
TITLE = 'Sefer HaShorashim, the Book of Roots, by David Kimhi (Radak)'
CREDIT_HTML = ('David Kimhi (Radak), <i>Sefer HaShorashim</i> (Provence, c. 1210), public domain; Hebrew text digitized by '
               '<a href="https://www.sefaria.org/Sefer_HaShorashim">Sefaria</a>. The English is a first translation made for '
               'the RBT with AI (Claude, December 2026); it has not been checked by a specialist, so the Hebrew stands '
               'beside it.')
CACHE_PREFIX = 'library_radak_v1_'
DAY = 60 * 60 * 24
_FINAL = str.maketrans('ךםןףץ', 'כמנפצ')


def href(slug):
    return f'/library/radak/{quote(slug)}/'


# ---- an entry as HTML --------------------------------------------------------------------------------------------
def _heb(text):
    """Pointed Hebrew with its <b> marks kept and everything else escaped."""
    html = escape(text, quote=False).replace('&lt;b&gt;', '<b>').replace('&lt;/b&gt;', '</b>')
    return f'<span lang="he" dir="rtl">{html}</span>'


def _source(ref):
    m = re.match(r"(.+?) (\d+[ab]?(?::\d+)?)", ref)
    return f'https://www.sefaria.org/{quote(m.group(1).replace(" ", "_"))}.{m.group(2).replace(":", ".")}' if m else None


def piece_html(piece, eng, num=None):
    """One quotation inside the running text: the Hebrew, the verse, the RBT's rendering of his word."""
    if not piece:
        return ''
    after = []
    if piece.get('t'):
        link = _source(piece['t'])
        label = escape(piece['t'])
        after.append(f'<a href="{link}" rel="noopener" target="_blank">{label}</a>' if link else label)
    elif piece.get('r'):
        link, label = _verse(piece['r'])
        label = escape(label.replace('Song of Solomon', 'Song'))
        after.append((f'<a href="{link}">{label}</a>' if link else label) +
                     ('<span class="rk-x" title="The quoted words were not found in this verse">?</span>' if piece.get('x') else ''))
    rbt = ' … '.join(eng[w] for w in piece.get('w') or [] if eng.get(w))
    if rbt:
        after.append(f'<i title="The RBT’s rendering of the word in bold">{escape(rbt)}</i>')
    q = _heb(piece['q']) if piece.get('q') else ''
    ref = f'<span class="rk-r">({" ".join(after)})</span>' if after else ''
    mine = ' is-mine' if num and num in (piece.get('s') or []) else ''
    return f'<span class="rk-q{mine}">{q}{" " if q and ref else ""}{ref}</span>'


def text_html(text, pieces, eng, num=None):
    """Kimhi's text with its quotations set in: adjoining quotations are parted by a semicolon."""
    out, last = [], False
    for part in re.split(r'(\{[^}]*\}|<\d+>)', text):
        if re.fullmatch(r'<\d+>', part):
            out.append(('; ' if last else '') + piece_html(pieces.get(part[1:-1]), eng, num)); last = True
            continue
        if not part.strip():
            if not last:
                out.append(part)
            continue
        note = part.startswith('{')
        html = _HEB.sub(lambda m: _heb(m.group()), escape(part[1:-1] if note else part, quote=False))
        out.append((' ' if last and part[0].isspace() is False and note else '') +
                   (f'<span class="mn-note" title="Translator’s note">({html})</span>' if note else html)); last = False
    return ''.join(out)


_SENSE = re.compile(r'(?<=[.”>)}]) (?=(?:Another|A second|A third|A fourth|A fifth|A sixth|A seventh|The second|The third) sense\b)')


def paragraphs(text):
    """A new paragraph where he turns to another sense."""
    return [p for p in _SENSE.split(text) if p.strip()]


def hebrew_html(text, pieces):
    def one(m):
        p = pieces.get(m.group(1)) or {}
        label = _verse(p['r'])[1] if p.get('r') else p.get('t', '')
        q = escape(p.get('q', ''), quote=False).replace('&lt;b&gt;', '<b>').replace('&lt;/b&gt;', '</b>')
        return q + (f' <small dir="ltr">({escape(label)})</small>' if label and not p.get('q') else '')
    return re.sub(r'<(\d+)>', one, text)


def _refs(pieces):
    return {w for p in pieces.values() for w in p.get('w') or []}


# ---- pages -------------------------------------------------------------------------------------------------------
def letters():
    """[{name, letter, entries: [{headword, gloss, href, levita}]}] for the letters translated so far, or []."""
    from search.db_utils import safe_cache_get, safe_cache_set
    hit = safe_cache_get(CACHE_PREFIX + 'letters')
    if hit is not None:
        return hit
    try:
        rows = execute_query("SELECT section, headword, gloss, raw->>'slug', raw->>'levita' FROM library.entry "
                             "WHERE work = %s ORDER BY (raw->>'n')::int", (WORK,), fetch='all')
    except Exception:
        return []
    by = {}
    for section, headword, gloss, slug, levita in rows or []:
        by.setdefault(section, []).append({'headword': headword, 'gloss': gloss or '', 'href': href(slug), 'slug': slug,
                                           'levita': bool(levita)})
    out = [{'name': name, 'letter': heb, 'entries': by[name]} for name, heb in LETTERS if name in by]
    safe_cache_set(CACHE_PREFIX + 'letters', out, DAY if out else 60)
    return out


def stats():
    from search.db_utils import safe_cache_get, safe_cache_set
    hit = safe_cache_get(CACHE_PREFIX + 'stats')
    if hit is not None:
        return hit
    row = execute_query("SELECT count(*), coalesce(sum((raw->>'quotes')::int), 0) FROM library.entry WHERE work = %s",
                        (WORK,), fetch='one') or (0, 0)
    out = {'entries': int(row[0]), 'quotes': int(row[1])}
    safe_cache_set(CACHE_PREFIX + 'stats', out, DAY if out['entries'] else 60)
    return out


def _row(slug):
    return execute_query("SELECT section, headword, gloss, raw, id FROM library.entry WHERE work = %s AND raw->>'slug' = %s",
                         (WORK, slug), fetch='one')


def entry_page(slug):
    """One root: {headword, gloss, letter, name, paras, hebrew, notes, words, prev, next}, or None."""
    from search.db_utils import safe_cache_get, safe_cache_set
    key = f'{CACHE_PREFIX}entry_{quote(slug)}'
    hit = safe_cache_get(key)
    if hit is not None:
        return hit
    try:
        row = _row(slug)
    except Exception:
        return None
    if not row:
        return None
    section, headword, gloss, raw, entry_id = row
    raw = _raw(raw)
    notes = raw.get('notes') or []
    eng = renderings(set().union(_refs(raw['p']), *(_refs(n['p']) for n in notes)))
    links = execute_query("SELECT strongs, method FROM library.entry_strongs WHERE entry_id = %s", (entry_id,), fetch='all') or []
    own = sorted(((int(m.split(':')[1]), int(s[1:])) for s, m in links if m.startswith('root')), reverse=True)[:14]
    lemma = _lemmas({n for _, n in own})
    every = [e for l in letters() for e in l['entries']]
    pos = next((i for i, e in enumerate(every) if e['slug'] == slug), None)
    out = {
        'headword': headword, 'gloss': gloss or '', 'name': section, 'letter': HEBREW[section], 'href': href(slug),
        'levita': bool(raw.get('levita')), 'plain': plain(raw['en'], raw['p']),
        'paras': [text_html(p, raw['p'], eng) for p in paragraphs(raw['en'])],
        'hebrew': hebrew_html(raw['he'], raw['p']),
        'notes': [{'html': text_html(n['en'], n['p'], eng), 'hebrew': hebrew_html(n['he'], n['p'])} for n in notes],
        'words': [{'n': n, 'href': f'/lexicon/hebrew/h{n}/', 'lemma': lemma[n]} for _, n in own if lemma.get(n)],
        'quotes': raw.get('quotes', 0),
        'prev': every[pos - 1] if pos else None, 'next': every[pos + 1] if pos is not None and pos + 1 < len(every) else None,
    }
    safe_cache_set(key, out, DAY)
    return out


def plain(text, pieces, size=220):
    """The opening of an entry without the quotations' Hebrew, for a page description."""
    text = re.sub(r'<(\d+)>', lambda m: (_verse(pieces.get(m.group(1), {}).get('r'))[1] or '…'), text)
    text = re.sub(r'\s+', ' ', re.sub(r'[{}]', '', text))
    return text if len(text) <= size else text[:size].rsplit(' ', 1)[0] + ' …'


def find(query):
    """Roots for a typed Hebrew word (with or without points) or an English meaning."""
    from search.library import consonants
    q = (query or '').strip()
    heb = consonants(q).translate(_FINAL)
    every = [dict(e, letter=l['letter']) for l in letters() for e in l['entries']]
    if heb:
        k = lambda e: consonants(e['headword']).translate(_FINAL)
        return [e for e in every if k(e) == heb] or [e for e in every if len(k(e)) > 1 and (k(e) in heb or heb in k(e))][:40]
    q = q.lower()
    return [e for e in every if len(q) > 1 and q in e['gloss'].lower()][:60]


# ---- the lexicon word page ---------------------------------------------------------------------------------------
_STOP = re.compile(r'(?<=[.”)}]) (?=[A-Z<“{])')


def excerpt(en, pieces, num, most=7, whole=1100):
    """The sentences of an entry that quote the word; a short entry whole."""
    if len(re.sub(r'<\d+>', '', en)) <= whole:
        return en, False
    parts = _STOP.split(en)
    mine = [i for i, p in enumerate(parts) if any(num in (pieces.get(k, {}).get('s') or []) for k in re.findall(r'<(\d+)>', p))]
    # the sentence after a quotation is where he says what it means
    keep = sorted({j for i in mine for j in (i, i + 1) if j < len(parts)})[:most]
    out, last = [], -1
    for i in keep:
        out.append(('… ' if i > last + 1 else '') + parts[i]); last = i
    return ' '.join(out) + (' …' if last + 1 < len(parts) else ''), True


def lexicon_radak(strong_number):
    """Kimhi on a word, for the lexicon word page, or None:
    {'entries': [{headword, href, html: [...], cut}], 'also': [{headword, href}], 'credit'}."""
    from search.db_utils import safe_cache_get, safe_cache_set
    m = re.search(r'\d+', str(strong_number or ''))
    if not m:
        return None
    num = int(m.group())
    key = f'{CACHE_PREFIX}word_{num}'
    hit = safe_cache_get(key)
    if hit is not None:
        return hit or None
    try:
        rows = execute_query("""SELECT e.headword, e.raw, es.method FROM library.entry_strongs es
                                  JOIN library.entry e ON e.id = es.entry_id
                                 WHERE es.strongs = %s AND e.work = %s""", (f'H{num}', WORK), fetch='all') or []
    except Exception:
        return None
    ranked = sorted(((method.startswith('root'), int(method.split(':')[1]), headword, _raw(raw)) for headword, raw, method in rows),
                    key=lambda r: (-r[0], -r[1], r[2]))
    main = [r for r in ranked if r[0] and r[1] * 4 >= ranked[0][1]][:2]
    entries = []
    for _, _, headword, raw in main:
        text, cut = excerpt(raw['en'], raw['p'], num)
        used = {k: raw['p'][k] for k in re.findall(r'<(\d+)>', text) if k in raw['p']}
        eng = renderings(_refs(used))
        entries.append({'headword': headword, 'href': href(raw['slug']), 'cut': cut,
                        'html': [text_html(p, used, eng, num) for p in paragraphs(text)]})
    also = [{'headword': r[2], 'href': href(r[3]['slug'])} for r in ranked if r not in main][:6]
    out = {'entries': entries, 'also': also, 'credit': CREDIT_HTML} if entries or also else {}
    safe_cache_set(key, out, DAY if out else 60 * 60)
    return out or None
