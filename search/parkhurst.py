"""John Parkhurst's Hebrew and English Lexicon, without Points (8th edition, 1823) in the etymology library
(plan: reports/library-plan-2026-12-15/PLAN.md).

Transcribed for the RBT from the scans at archive.org; kit in reports/parkhurst-2026-12-29 (FORMAT.md, build_entries.py,
resolve.py ties his references to the reader's verses, strongs.py to Strong's numbers, export.py writes the import file).
Loaded with `manage.py import_library_parkhurst <json>`.

He is not a modern authority: every entry carries LABEL, stands beside the same root in Gesenius-Buhl, Klein and Fürst, and
leaves out his passages of doctrine, with a note that opens the printed page (/library/parkhurst/introduction/ says why).

Tables (search/library.py SCHEMA_SQL): library.entry, one row per root (page = the printed page it starts on; raw = {pages, see,
others, senses: {H1612: 'IX'}, the sense in which he names the word}); library.entry_strongs, method 'verses' | 'form' | 'root' | 'manual'; library.page, every printed page with its pieces.

The marked text: *italics*; {printed>set right}; {?uncertain}; [*] [†] ... footnote calls; […] a clause left out;
\\ue010 target \\ue011 label \\ue012 a link ("/genesis/1/1/" or "@K012-03", another entry); \\ue000 a page turn between two words,
\\ue001 inside one; " / " between the lines of a verse quotation.

Pages: /library/parkhurst/ (letters, every page, search), /library/parkhurst/<page>/, /library/parkhurst/introduction/.
"""
import re
from html import escape

from search.db_utils import execute_query

WORK = 'parkhurst'
TITLE = 'An Hebrew and English Lexicon, without Points'
LABEL = 'Parkhurst, 1823 edition: root meanings from the consonants alone; not a modern authority'
CREDIT_HTML = ('John Parkhurst, <i>An Hebrew and English Lexicon, without Points</i>, 8th edition (London, 1823), public domain. '
               'Transcribed from the printed pages for the RBT with AI (Claude, December 2026); the printed page stands beside '
               'the text and decides.')
CACHE_PREFIX = 'library_parkhurst_v1_'
DAY = 60 * 60 * 24
SCAN = 'https://www.realbible.tech/parkhurst_lexicon/parkhurst_%03d.jpg'
LAST_PAGE = 759
TURN, SPLIT = '\ue000', '\ue001'
_MARK = r'\*{1,3}|†{1,3}|‡{1,3}|§{1,2}|‖{1,2}|¶{1,2}'
_TOKEN = re.compile(r'\ue010(?P<to>[^\ue011]*)\ue011|(?P<end>\ue012)|\[(?P<note>' + _MARK + r')\]|(?P<gap>\[…\])'
                    r'|\{\?(?P<doubt>[^{}]*)\}|\{(?P<printed>[^{}>]*)>(?P<right>[^{}]*)\}|(?P<it>\*)|(?P<turn>[\ue000\ue001])')


def scan_url(printed):
    from django.conf import settings
    return getattr(settings, 'PARKHURST_SCAN_URL', SCAN) % int(printed)


def page_href(label, anchor=''):
    return f'/library/parkhurst/{label}/' + (f'#{anchor}' if anchor else '')


def _plain(text):
    return escape(re.sub(r'\*', '', text), quote=True)


class Renderer:
    """The marked text -> HTML. `hrefs` = {entry id: address} for his "see under ..."."""

    def __init__(self, hrefs=None):
        self.hrefs = hrefs or {}

    def inline(self, text, page, notes=None):
        """`notes` = {mark: (anchor, shown)} for the footnotes that can be opened here; `page` is the printed page it stands on."""
        from search.library import _mark_scripts
        text = re.sub(r' (\[(?:' + _MARK + r')\]\*?)(?=[.,;:)”’]|$)', r'\1', text)       # "Maundrell [*]," stands close, as printed
        text = re.sub(r' (\[(?:' + _MARK + r')\]) ', '\u00a0\\1 ', text)
        out, pos, italic, link = [], 0, False, False
        for m in _TOKEN.finditer(text):
            out.append(escape(text[pos:m.start()], quote=False))
            pos = m.end()
            if m['to'] is not None:
                to = m['to']
                if to.startswith('@'):
                    href, cls = self.hrefs.get(to[1:]), 'pk-x'
                else:
                    href, cls = to, 'lib-ref'
                link = bool(href)
                if link:
                    out.append(f'<a class="{cls}" href="{escape(href)}">')
            elif m['end']:
                out.append('</a>' if link else '')
                link = False
            elif m['note']:
                to = (notes or {}).get(m['note'])
                out.append(f'<sup class="pk-fn"><a href="#{to[0]}">{to[1]}</a></sup>' if to else f'<sup class="pk-fn">{m["note"]}</sup>')
            elif m['gap']:
                out.append(f'<a class="pk-gap" href="{scan_url(page)}" target="_blank" rel="noopener" '
                           'title="A clause of doctrine is left out here: open the printed page">[…]</a>')
            elif m['doubt'] is not None:
                out.append(f'<span class="pk-doubt" title="Uncertain reading">{self._it(m["doubt"])}</span>')
            elif m['right'] is not None:
                out.append(f'<span class="pk-fix" title="Misprint set right; the page has “{_plain(m["printed"])}”">{self._it(m["right"])}</span>')
            elif m['it']:
                out.append('</i>' if italic else '<i>')
                italic = not italic
            else:
                if m['turn'] == SPLIT:
                    continue
                out.append(' ')
        out.append(escape(text[pos:], quote=False) + ('</a>' if link else '') + ('</i>' if italic else ''))
        return re.sub(r' ?\u2217(?: \u2217)*', lambda s: s[0].replace('\u2217', '*'), _mark_scripts(''.join(out)))

    @staticmethod
    def _it(text):
        return re.sub(r'\*([^*]+)\*', r'<i>\1</i>', escape(text, quote=False))

    def block(self, b, page, notes=None):
        """One block: a numbered sense, a paragraph, a verse quotation, his derivations, or the note where doctrine is left out."""
        if b['t'] == 'cut':
            subject = self.inline(b['text'], page, notes)
            return (f'<p class="pk-cut">Doctrine left out here: {subject}. '
                    f'<a href="{scan_url(page)}" target="_blank" rel="noopener">See the scan of page {page}</a></p>')
        html = self.inline(b['text'], page, notes)
        if b['t'] == 'verse':
            return '<blockquote class="pk-v">' + '<br>'.join(html.split(' / ')) + '</blockquote>'
        if b.get('cont'):
            return f'<p class="pk-p">{html}</p>'
        if b['t'] == 'sense':
            title = f' title="Printed {escape(b["printed"])}."' if b.get('printed') else ''
            return f'<p class="pk-s"><b class="pk-n"{title}>{b["n"]}.</b>{html}</p>'
        if b['t'] == 'der':
            return f'<p class="pk-d"><b class="pk-n" title="Words he derives from it">Der.</b>{html}</p>'
        return f'<p class="pk-p">{html}</p>'

    def note(self, shown, text, page, anchor=''):
        html = '<br>'.join(self.inline(text, page).split(' / '))
        return f'<p class="pk-note"{f" id={chr(34)}{anchor}{chr(34)}" if anchor else ""}><sup>{shown}</sup> {html}</p>'

    def entry(self, e):
        """A whole entry as one text, its footnotes numbered at the end (the lexicon word page)."""
        number = {(n['page'], n['mark']): k for k, n in enumerate(e['notes'], 1)}
        out = []
        for b in shown(e['blocks']):
            marks = {}
            for page in [at[0] for at in b['at']]:
                for (p, mark), k in number.items():
                    if p == page:
                        marks.setdefault(mark, (f'w{e["source_id"]}-n{k}', k))
            out.append(self.block(b, b['at'][0][0], marks))
        notes = ''.join(self.note(k, n['text'], n['page'], f'w{e["source_id"]}-n{k}') for k, n in enumerate(e['notes'], 1))
        return ''.join(out) + (f'<div class="pk-notes">{notes}</div>' if notes else '')


def pieces(text):
    """A text parted at its page turns; italics and links that ran on are closed and opened again."""
    parts, out, italic = re.split(f'([{TURN}{SPLIT}])', text), [], False
    for i in range(0, len(parts), 2):
        t = parts[i]
        bare = re.sub(r'\[(?:' + _MARK + r')\]|\{[^{}]*\}', '', t)
        t = ('*' if italic else '') + t
        if bare.count('*') % 2:
            italic = not italic
        if i + 1 < len(parts) and parts[i + 1] == SPLIT and not t.endswith('-'):
            t += '-'
        out.append(t + ('*' if italic else ''))
    return out


def shown(blocks):
    """The blocks without a bare […] beside the note that already says what is left out there."""
    return [b for i, b in enumerate(blocks) if b['text'].strip() != '[…]' or
            not any(0 <= j < len(blocks) and blocks[j]['t'] == 'cut' for j in (i - 1, i + 1))]


def page_chunks(items, entries, page, render):
    """What stands on one printed page: [{letter} | {title} | {id, headword, ..., html}] (import_library_parkhurst)."""
    out = []
    for it in items:
        if 'title' in it:
            letter = re.fullmatch('[א-ת]', it['title'].strip())
            out.append({'letter': letter[0]} if letter else {'title': render.inline(it['title'], page)})
            continue
        e = entries[it['entry']]
        notes = [(n, k) for k, n in enumerate(e['notes'], 1)]
        marks = {n['mark']: (f'{e["source_id"]}-n{k}', n['mark']) for n, k in notes if n['page'] == page}
        parts = []
        for b in shown(e['blocks']):
            for (p, order), text in zip(b['at'], pieces(b['text'])):
                if p == page:
                    parts.append((order, render.block({**b, 'text': text, 'cont': (p, order) != tuple(b['at'][0])}, page, marks)))
        html = ''.join(h for _, h in sorted(parts, key=lambda x: x[0]))
        foot = ''
        for n, k in notes:
            for p, text in zip(n['pages'], pieces(n['text'])):
                if p == page:
                    first = p == n['page']
                    foot += render.note(n['mark'], text, page, f'{e["source_id"]}-n{k}' if first else '')
        out.append({'id': e['source_id'] + ('-c' if it['cont'] else ''), 'headword': e['headword'], 'printed': e.get('printed'),
                    'continued': it['cont'], 'from': page_href(e['pages'][0], e['source_id']) if it['cont'] else '',
                    'from_label': str(e['pages'][0]), 'html': html + (f'<div class="pk-notes">{foot}</div>' if foot else '')})
    return out


def link_others(rows):
    """The other lexicons' entries on the same root, for the line under a heading: [{name, items: [{word, hom, href}]}].
    `rows` = [(work, headword, homonym, page, source_id, strongs)]"""
    from search.library import BUHL, ROMAN_TEXT, buhl_page_href
    from search.fuerst import page_href as fuerst_href
    names = {BUHL: 'Gesenius–Buhl', 'klein': 'Klein', 'fuerst': 'Fürst'}
    out = []
    for work, name in names.items():
        items = []
        for w, head, hom, page, sid, n in rows:
            if w != work:
                continue
            if w == 'klein':
                href = f'/lexicon/hebrew/h{n}/#klein' if n else ''
            else:
                href = (buhl_page_href if w == BUHL else fuerst_href)(page, sid) if page else ''
            if href:
                items.append({'word': head.strip('*'), 'hom': ROMAN_TEXT.get(hom) if hom else '', 'href': href})
        if items:
            out.append({'name': name, 'items': items})
    return out


# ---- the pages -------------------------------------------------------------------------------------------------------
def _cached(key, make, seconds=DAY):
    from search.db_utils import safe_cache_get, safe_cache_set
    hit = safe_cache_get(CACHE_PREFIX + key)
    if hit is None:
        try:
            hit = make()
        except Exception:
            return None
        safe_cache_set(CACHE_PREFIX + key, hit, seconds if hit else 60)
    return hit


def pages():
    """Every printed page in order: [{label, first, last}]; [] before the import. A page on which no root begins is named
    by the one that runs on through it."""
    def make():
        out, running = [], ''
        for label, first, last in execute_query('SELECT label, first_head, last_head FROM library.page WHERE work = %s '
                                                'ORDER BY seq', (WORK,), fetch='all') or []:
            out.append({'label': label, 'first': first or running, 'last': last or first or running})
            running = out[-1]['last']
        return out
    return _cached('pages', make) or []


def page(label):
    """One printed page with its neighbours, or None."""
    import json
    every = pages()
    pos = next((i for i, p in enumerate(every) if p['label'] == str(label)), None)
    if pos is None:
        return None

    def make():
        row = execute_query('SELECT chunks FROM library.page WHERE work = %s AND label = %s', (WORK, str(label)), fetch='one')
        return json.loads(row[0]) if isinstance(row[0], str) else row[0]
    chunks = _cached(f'page_{label}', make)
    if chunks is None:
        return None
    return {**every[pos], 'chunks': chunks, 'scan': scan_url(label),
            'prev': every[pos - 1] if pos else None, 'next': every[pos + 1] if pos + 1 < len(every) else None}


def letters():
    """Where each letter begins: [(letter, page label, entry id)]."""
    def make():
        rows = execute_query("SELECT source_id, page, cons_key FROM library.entry WHERE work = %s AND section = 'roots' "
                             "ORDER BY source_id", (WORK,), fetch='all') or []
        out, at = [], 0
        for sid, label, key in rows:                       # a root out of its place does not open a letter
            i = _ALEFBET.find(key[:1])
            if i == at:
                out.append((key[:1], label, sid))
                at += 1
        return out
    return _cached('letters', make) or []


_ALEFBET = 'אבגדהוזחטיכלמנסעפצקרשת'


def stats():
    def make():
        row = execute_query("""SELECT (SELECT count(*) FROM library.entry WHERE work = %s),
                                      (SELECT count(DISTINCT s.strongs) FROM library.entry_strongs s
                                         JOIN library.entry e ON e.id = s.entry_id WHERE e.work = %s)""",
                            (WORK, WORK), fetch='one')
        return {'entries': int(row[0]), 'linked_numbers': int(row[1])}
    return _cached('stats', make) or {}


def find(q, limit=60):
    """Entries for a Hebrew word (consonants), a Strong's number (H7965) or an English meaning:
    [{headword, gloss, label, href}]."""
    from search.library import consonants
    q = (q or '').strip()[:60]
    heb = consonants(q)
    cols = 'e.headword, e.gloss, e.page, e.source_id'
    try:
        if heb:
            rows = execute_query(f"""SELECT {cols} FROM library.entry e WHERE e.work = %s AND ' ' || e.cons_key LIKE %s
                                      ORDER BY (' ' || e.cons_key || ' ' LIKE %s) DESC, e.gloss IS NULL, length(e.cons_key), e.source_id LIMIT %s""",
                                 (WORK, f'% {heb}%', f'% {heb} %', limit), fetch='all')
        elif re.fullmatch(r'[Hh]\d{1,4}', q):
            rows = execute_query(f"""SELECT {cols} FROM library.entry e JOIN library.entry_strongs s ON s.entry_id = e.id
                                      WHERE e.work = %s AND s.strongs = %s ORDER BY e.source_id LIMIT %s""",
                                 (WORK, 'H%d' % int(q[1:]), limit), fetch='all')
        else:
            word = re.sub(r'[%_\\]', '', q)
            if len(word) < 2:
                return []
            rows = execute_query(f"""SELECT {cols} FROM library.entry e WHERE e.work = %s AND e.gloss ILIKE %s
                                      ORDER BY strpos(lower(e.gloss), lower(%s)), length(e.gloss), e.source_id LIMIT %s""",
                                 (WORK, f'%{word}%', word, limit), fetch='all')
    except Exception:
        return []
    return [{'headword': r[0], 'gloss': r[1] or '', 'label': r[2], 'href': page_href(r[2], r[3])} for r in rows or []]


# ---- a word's root, for the lexicon word page ----------------------------------------------------------------------------
RANK = {'manual': 0, 'verses': 0, 'form': 1, 'root': 2}


def for_word(number):
    import json
    rows = execute_query("""SELECT e.headword, e.gloss, e.body_html, e.raw->'pages', es.method, e.source_id, e.raw->'senses'->>es.strongs
                              FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id
                             WHERE es.strongs = %s AND e.work = %s""", (f'H{number}', WORK), fetch='all') or []
    out = []
    for head, gloss, body, labels, method, sid, sense in sorted(rows, key=lambda r: (RANK.get(r[4], 3), r[5])):
        labels = json.loads(labels) if isinstance(labels, str) else labels or []
        out.append({'headword': head, 'gloss': gloss or '', 'html': body or '', 'note': method == 'root', 'sense': sense,
                    'pages': [{'label': str(p), 'href': page_href(p, sid if k == 0 else sid + '-c'), 'scan': scan_url(p)}
                              for k, p in enumerate(labels)]})
    return out


def for_words(numbers, limit=400):
    """The verse panel's tab: {'words': {'1612': [[entry id, sense, is only its root], ...]}, 'entries': {id: {headword, html,
    pages}}} for Strong's numbers. An entry stands once however many words of the verse it covers; {} before the import."""
    import json
    found = (re.search(r'\d+', str(n)) for n in list(numbers)[:limit])
    keys = list(dict.fromkeys(f'H{int(m.group())}' for m in found if m))
    if not keys:
        return {}
    try:
        rows = execute_query("""SELECT es.strongs, e.source_id, e.headword, e.body_html, e.raw->'pages', es.method, e.raw->'senses'->>es.strongs
                                  FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id
                                 WHERE es.strongs = ANY(%s) AND e.work = %s""", (keys, WORK), fetch='all') or []
    except Exception:
        return {}
    words, entries = {}, {}
    for sn, sid, head, body, labels, method, sense in sorted(rows, key=lambda r: (RANK.get(r[5], 3), r[1])):
        words.setdefault(sn[1:], []).append([sid, sense, method == 'root'])
        if sid not in entries:
            labels = json.loads(labels) if isinstance(labels, str) else labels or []
            entries[sid] = {'headword': head, 'html': body or '',
                            'pages': [{'label': str(p), 'href': page_href(p, sid if k == 0 else sid + '-c')} for k, p in enumerate(labels)]}
    return {'words': words, 'entries': entries} if words else {}


def lexicon_parkhurst(strong_number):
    """The roots under which he treats a word, for the lexicon word page: {'entries', 'label', 'credit'}, or None."""
    m = re.search(r'\d+', str(strong_number or ''))
    if not m:
        return None
    n = int(m.group())
    found = _cached(f'word_{n}', lambda: for_word(n))
    return {'entries': found, 'label': LABEL, 'credit': CREDIT_HTML} if found else None
