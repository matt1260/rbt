"""Julius Fürst's Hebrew & Chaldee Lexicon (English by Samuel Davidson, 1867) in the etymology library
(plan: reports/library-plan-2026-12-15/PLAN.md).

Transcribed for the RBT from the project's own scans of the book; kit in reports/fuerst-2026-12-22 (build_entries.py
joins the pages into entries, link_strongs.py ties them to Strong's numbers, export.py writes the import file).
Loaded with `manage.py import_library_fuerst <json>`.

Tables (search/library.py SCHEMA_SQL): library.entry, one row per article (page = the printed page it starts on);
library.entry_strongs, method 'pointed' | 'close' | 'inside' | 'manual'; library.page, every printed page with its
pieces as HTML. The "Grammatical and analytical appendix" (printed pages 1497-1511, hard verb forms explained) is
kept apart: its rows have section 'appendix', its pages too.

The page text is lightly marked: _italics_, {editor's description of a sign}; references as Fürst prints them
("Gen. 17, 2 6 20; 19, 3"), a bare "19, 3" belonging to the book named last.

Pages: /library/fuerst/ (letters, every page, search) and /library/fuerst/<page>/ (one printed page).
"""
import re
from html import escape

from search.db_utils import execute_query

WORK = 'fuerst'
TITLE = 'A Hebrew & Chaldee Lexicon to the Old Testament'
CREDIT_HTML = ('Julius Fürst, <i>A Hebrew &amp; Chaldee Lexicon to the Old Testament</i>, translated by Samuel Davidson '
               '(1867), public domain. Transcribed from the printed pages for the RBT with AI (Claude, December 2026); '
               'the printed page stands beside the text and decides.')
CACHE_PREFIX = 'library_fuerst_v3_'
APPENDIX = 'Grammatical and analytical appendix'
DAY = 60 * 60 * 24
SCAN = 'https://www.realbible.tech/fuerst_lexicon/fuerst_lex_%04d.jpg'
FIRST_SCAN = 41                       # printed page 1
LAST_ARTICLE_PAGE = 1496              # the appendix follows

# ---- books as Fürst's English names them -> the reader's ------------------------------------------------------------
BOOKS = {
    'Gen': 'Genesis', 'Ex': 'Exodus', 'Exod': 'Exodus', 'Lev': 'Leviticus', 'Num': 'Numbers', 'Numb': 'Numbers', 'Nu': 'Numbers',
    'Deut': 'Deuteronomy', 'Dt': 'Deuteronomy', 'Josh': 'Joshua', 'Jos': 'Joshua', 'Judges': 'Judges', 'Judg': 'Judges',
    'Jud': 'Judges', 'Ruth': 'Ruth', '1 Sam': '1 Samuel', '2 Sam': '2 Samuel', '1 Kings': '1 Kings', '2 Kings': '2 Kings',
    '1 Chr': '1 Chronicles', '2 Chr': '2 Chronicles', '1 Chron': '1 Chronicles', '2 Chron': '2 Chronicles', 'Ezr': 'Ezra',
    'Ezra': 'Ezra', 'Neh': 'Nehemiah', 'Esth': 'Esther', 'Est': 'Esther', 'Job': 'Job', 'Ps': 'Psalms', 'Psalm': 'Psalms',
    'Prov': 'Proverbs', 'Eccles': 'Ecclesiastes', 'Eccl': 'Ecclesiastes', 'Song of Sol': 'Song of Solomon',
    'Song': 'Song of Solomon', 'Is': 'Isaiah', 'Jer': 'Jeremiah', 'Lament': 'Lamentations', 'Lam': 'Lamentations',
    'Ez': 'Ezekiel', 'Ezek': 'Ezekiel', 'Dan': 'Daniel', 'Hos': 'Hosea', 'Joel': 'Joel', 'Jo': 'Joel', 'Amos': 'Amos',
    'Am': 'Amos', 'Obad': 'Obadiah', 'Ob': 'Obadiah', 'Jon': 'Jonah', 'Jonah': 'Jonah', 'Micah': 'Micah', 'Mic': 'Micah',
    'Nah': 'Nahum', 'Hab': 'Habakkuk', 'Zeph': 'Zephaniah', 'Hag': 'Haggai', 'Hagg': 'Haggai', 'Zech': 'Zechariah',
    'Mal': 'Malachi',
    'Matth': 'Matthew', 'Matt': 'Matthew', 'Mark': 'Mark', 'Luke': 'Luke', 'John': 'John', 'Acts': 'Acts', 'Rom': 'Romans',
    'Romans': 'Romans', '1 Cor': '1 Corinthians', '2 Cor': '2 Corinthians', 'Gal': 'Galatians', 'Hebr': 'Hebrews',
    'James': 'James', '1 Pet': '1 Peter', '2 Pet': '2 Peter', '1 Tim': '1 Timothy', '2 Tim': '2 Timothy',
    'Revel': 'Revelation', 'Apoc': 'Revelation',
}
BOOKS.update({b: b for b in list(BOOKS.values())})     # "Ezekiel 16, 29"
BOOKS['Song of Solom'] = 'Song of Solomon'
_BOOK = '|'.join(sorted((re.escape(b) for b in BOOKS), key=len, reverse=True))
# one book and its first verse, or a bare "19, 3" that goes on from it
_REF = re.compile(r'(?<![\w.])(?:(?P<book>' + _BOOK + r')\.? (?P<c>\d{1,3}), ?(?P<v>\d{1,3})|(?P<c2>\d{1,3}), ?(?P<v2>\d{1,3}))'
                  r'(?P<more>(?: \d{1,3}(?![\d,]| ?[A-Za-z(]))*)(?!\d)')
# "Ant. 1, 4", "Herod. 1, 107", "1 Macc. 5, 2": some other book, whose bare numbers are not the Bible's
_OTHER = re.compile(r'(?:[1-4] )?[A-Z][\w’]*\.(?: [a-z]+\.)?_? ?(?:[IVXL]+\. ?)?$')
_NOT_A_BOOK = re.compile(r'\b(?:Targ|LXX|Vulg|Syr|Sam|Symm|Aq|Theod|Aram|Ar|Arab|Hebr|Comp|Deriv|Derivat|Hif|Nif|Pih|Puh|Hof|Hithp|Ib|Kal)\._? ?$')


def scan_url(printed):
    return SCAN % (int(printed) + FIRST_SCAN - 1)


def page_href(label, anchor=''):
    return f'/library/fuerst/{label}/' + (f'#{anchor}' if anchor else '')


class Renderer:
    """Turns the marked text into HTML. `heads` = {(pointed headword, homonym or None): href} for links between articles
    (a spelling with several articles is linked only where Fürst gives the number); `exists(book, chapter, verse)` says
    whether the reader has a verse, so a misprinted reference stays plain text."""

    def __init__(self, heads=None, exists=None):
        self.heads, self.exists = heads or {}, exists or (lambda b, c, v: True)

    def _verse(self, book, c, v, label):
        from search.library import reader_verse
        from search.seo_utils import book_to_slug
        name = BOOKS[book]
        c, v = reader_verse(name, c, v)
        slug = book_to_slug(name)
        if not slug or not self.exists(name, c, v):
            return escape(label, quote=False)
        return f'<a class="lib-ref" href="/{slug}/{c}/{v}/">{escape(label, quote=False)}</a>'

    def refs(self, text, state):
        """Plain text (no italics marks) with its verses linked; state['book'] carries over from piece to piece."""
        out, pos = [], 0
        for m in _REF.finditer(text):
            before = state.get('tail', '') + text[:m.start()]
            book = m.group('book')
            if not book:
                other = _OTHER.search(before[-40:])
                if other and not _NOT_A_BOOK.search(before[-40:]):
                    state['book'] = None
                    continue
                book = state.get('book')
                if not book:
                    continue
            elif re.search(r'(?:4|_Ben|Pseudo-) $', before[-9:]):
                state['book'] = None
                continue
            state['book'] = book
            c, v = m.group('c') or m.group('c2'), m.group('v') or m.group('v2')
            more = m.group('more') or ''
            label = text[m.start():m.end() - len(more)]
            link = self._verse(book, c, v, label)
            if not m.group('book') and '<a' not in link:      # no such verse: the numbers are some other book's
                state['book'] = None
                continue
            out.append(self.words(text[pos:m.start()], state))
            out.append(link)
            for x in re.findall(r'\d+', more):
                out.append(' ' + self._verse(book, c, x, x))
            pos = m.end()
        out.append(self.words(text[pos:], state))
        state['tail'] = (state.get('tail', '') + text)[-60:]
        return ''.join(out)

    _HEB = re.compile(r'([\u05d0-\u05ea][\u0591-\u05c7\u05d0-\u05ea]*(?:[\u05be ][\u05d0-\u05ea][\u0591-\u05c7\u05d0-\u05ea]*)*)( [IVX]+\.)?')
    _POINTS_TO = re.compile(r'(?:\bsee|\bfrom|same as|\bstem|\bcomp\.|\bDeriv\w*\.?(?: the (?:proper )?nam?e?s?)?|, the proper names?|\bwith)[ (]*$')

    def words(self, text, state):
        """Escaped text with Fürst's cross references ("see עָמַר", "from עָמַר II.", "Deriv. ...") linked to their articles."""
        out, pos = [], 0
        for m in self._HEB.finditer(text):
            num = m.group(2).strip(' .') if m.group(2) else None
            key = head_key(m.group(1))
            href = self.heads.get((key, num)) if num else None
            if not num:
                before = (state.get('tail', '') + text[:m.start()])[-60:]
                if (self._POINTS_TO.search(before) or re.search(r'Deriv[^.]*\.?[^.;]*$', before)
                        or state.get('appendix') and re.search(r'\bof (?:the \w+ )?$', before)):
                    href = self.heads.get((key, None))
            if href and href != state.get('self'):
                out.append(escape(text[pos:m.start()], quote=False))
                out.append(f'<a class="fu-x" href="{href}">{escape(m.group(0), quote=False)}</a>')
                pos = m.end()
        out.append(escape(text[pos:], quote=False))
        return ''.join(out)

    # a root taken apart (אָ־בַר), or a short name with maqaf, must not break over two lines at the hyphen
    _SPLIT = re.compile(r'<span lang="he" dir="rtl">([^<\s]{1,30}\u05be[^<\s]{1,30})</span>')

    _PAGE = re.compile(r'(\b(?:Lexicon|Lexic\.|Lex\.),? (?:pages?|p\.) )(\d+)([ᵃᵇ]?)(?:(\. )(\d{2,4})(?=\.))?')

    def appendix_html(self, text, self_href=None, state=None):
        """A piece of the appendix: "of אָבַד" and "Lexicon p. 5" are linked as well."""
        state = {} if state is None else state
        state['appendix'] = True

        def link(m):
            def a(n):
                return f'<a class="fu-x" href="{page_href(n)}">{n}</a>' if 0 < int(n) <= LAST_ARTICLE_PAGE else n
            return m[1] + a(m[2]) + m[3] + ((m[4] + a(m[5])) if m[5] else '')
        return self._PAGE.sub(link, self.html(text, self_href, state))

    def html(self, text, self_href=None, state=None):
        """One article or a piece of it: paragraphs split at the line breaks (a stem, "The organic root ...")."""
        from search.library import _mark_scripts
        state = {} if state is None else state
        state['self'] = self_href
        paras = []
        for line in (text or '').split('\n'):
            if not line.strip():
                continue
            out = []
            for i, seg in enumerate(line.split('_')):
                for j, part in enumerate(re.split(r'(\{[^}]*\})', seg)):
                    if not part:
                        continue
                    h = f'<span class="fu-sign">[{escape(part[1:-1], quote=False)}]</span>' if j % 2 else self.refs(part, state)
                    out.append(f'<i>{h}</i>' if i % 2 else h)
            paras.append(self._SPLIT.sub(r'<span lang="he" dir="rtl" style="white-space:nowrap">\1</span>', _mark_scripts(''.join(out))))
        return '<br>'.join(paras)


def head_key(word):
    """A pointed headword for comparing: accents and meteg dropped, marks in one order."""
    import unicodedata
    s = unicodedata.normalize('NFD', word or '')
    return re.sub(r'[\u0591-\u05af\u05bd\u05bf]', '', s)


def gloss(text):
    """The first meaning Fürst gives (his italics), for lists: grammar labels and cited forms are skipped."""
    t = re.sub(r'^\((?:[^()]|\([^()]*\))*\)', '', (text or '').split('\n')[0])
    name = re.search(r'_[^_]*n\. ?p\.', t[:80])
    if name:
        m = re.match(r'^(?:[^(]{0,60})?\(_([^_]+)_', text or '')
        return ('proper name' + (f': “{m.group(1).strip(" ,;:.")}”' if m and re.search('[a-z]{3}', m.group(1)) else ''))[:80]
    for run in re.findall(r'_([^_]+)_', t):
        run = re.sub(r'\b(?:adj|adv|subst|intr|intrans|tr|trans|pron|interj|prep|conj|fem|masc|plur|pl|constr|part|perf|fut|inf|imp|'
                     r'suff|collect|demonstr|denom|pass|act|absol|def|dual|patr|patron|gent|Aram|Gentile|comm|numer|card|apoc|Hebr|'
                     r'm|f|n|c|a)\.(?=[ ,;]|$)[ ,;]*', '', run).strip(' ,;:.')
        run = re.sub(r'[\u0590-\u05ff]+', '', run)
        if re.search(r'[a-z]{3}', run) and not re.fullmatch(r'(?:see|same as|with|and|or|only|comp|ident|Kal|Gentile|as)', run):
            return run[:80]
    m = re.match(r'^\(?(?:not used\) )?(?:same as|see) \S+', t.strip())
    return re.sub(r'\s+', ' ', m.group(0).strip('( '))[:80] if m else ''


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
    """Every printed page in order: [{seq, label, first, last, appendix}]; [] before the import. A page on which no
    article begins is named by the one that runs on through it."""
    def make():
        out, running = [], ''
        for seq, label, first, last, section in execute_query('SELECT seq, label, first_head, last_head, section FROM library.page '
                                                     'WHERE work = %s ORDER BY seq', (WORK,), fetch='all') or []:
            out.append({'seq': seq, 'label': label, 'first': first or running, 'last': last or first or running,
                        'appendix': section == 'appendix'})
            running = out[-1]['last']
        return out
    return _cached('pages', make) or []


def page(label):
    """One printed page with its neighbours, or None."""
    every = pages()
    pos = next((i for i, p in enumerate(every) if p['label'] == str(label)), None)
    if pos is None:
        return None

    def make():
        import json
        row = execute_query('SELECT chunks FROM library.page WHERE work = %s AND label = %s', (WORK, str(label)), fetch='one')
        chunks = json.loads(row[0]) if isinstance(row[0], str) else row[0]
        _link_lane(chunks)
        return chunks
    chunks = _cached(f'page_{label}', make)
    if chunks is None:
        return None
    return {**every[pos], 'chunks': chunks, 'scan': scan_url(label), 'number': pos + 1, 'total': len(every),
            'prev': every[pos - 1] if pos else None, 'next': every[pos + 1] if pos + 1 < len(every) else None}


def _link_lane(items):
    """The Arabic words Fürst compares open Lane's entry (search/lane.py)."""
    from search import lane
    htmls = [i.get('html') or '' for i in items]
    if any('lang="ar"' in h for h in htmls):
        for item, h in zip(items, lane.link_arabic(htmls)):
            item['html'] = h


def letters():
    """Where each letter begins: [(letter, page label, entry id)]."""
    def make():
        from search.library import _FINAL, _alphabetical_run
        rows = execute_query("SELECT source_id, page, cons_key FROM library.entry WHERE work = %s AND cons_key <> '' AND section <> 'appendix' "
                             "ORDER BY source_id", (WORK,), fetch='all') or []
        rows = [(r[0], r[1], _FINAL.get(r[2][0], r[2][0])) for r in rows]
        out, seen = [], set()
        for i in _alphabetical_run([r[2] for r in rows]):
            sid, label, c = rows[i]
            if c not in seen:
                seen.add(c)
                out.append((c, label, sid))
        return out
    return _cached('letters', make) or []


def stats():
    def make():
        row = execute_query("""SELECT (SELECT count(*) FROM library.entry WHERE work = %s AND section <> 'appendix'),
                                      (SELECT count(DISTINCT s.strongs) FROM library.entry_strongs s
                                         JOIN library.entry e ON e.id = s.entry_id WHERE e.work = %s)""",
                            (WORK, WORK), fetch='one')
        return {'entries': int(row[0]), 'linked_numbers': int(row[1])}
    return _cached('stats', make) or {}


def find(q, limit=60):
    """Entries for a Hebrew word (consonants), a Strong's number (H7965) or an English meaning:
    [{headword, homonym, gloss, label, href}]."""
    from search.library import ROMAN_TEXT, consonants
    q = (q or '').strip()[:60]
    heb = consonants(q)
    cols = 'e.headword, e.homonym, e.gloss, e.page, e.source_id'
    try:
        if heb:
            rows = execute_query(f"""SELECT {cols} FROM library.entry e WHERE e.work = %s AND
                                      (e.cons_key LIKE %s OR e.section = 'appendix' AND ' ' || e.cons_key LIKE %s)
                                      ORDER BY (' ' || e.cons_key || ' ' LIKE %s) DESC, (e.section = 'appendix'), length(e.cons_key), e.source_id LIMIT %s""",
                                 (WORK, heb + '%', f'% {heb}%', f'% {heb} %', limit), fetch='all')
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
    return [{'headword': r[0], 'homonym': ROMAN_TEXT.get(r[1]) if r[1] else None, 'gloss': r[2] or '', 'label': r[3],
             'href': page_href(r[3], r[4])} for r in rows or []]


# ---- a word's articles, for the lexicon word page and the verse inspector ----------------------------------------------
RANK = {'manual': 0, 'pointed': 0, 'close': 1, 'inside': 2}
NOTES = {'close': 'Linked by meaning; the spelling differs a little',
         'inside': 'Fürst treats this word inside the article on a related word'}


def for_words(numbers, limit=400):
    """{'H539': [{headword, homonym, gloss, body, pages: [{label, href, scan}], note}]} for Strong's numbers; {} before the import."""
    import json
    from search.library import ROMAN_TEXT
    found = (re.search(r'\d+', str(n)) for n in list(numbers)[:limit])
    keys = list(dict.fromkeys(f'H{int(m.group())}' for m in found if m))
    if not keys:
        return {}
    try:
        rows = execute_query("""SELECT es.strongs, e.headword, e.homonym, e.gloss, e.body_html, e.raw->'pages', es.method, e.source_id
                                  FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id
                                 WHERE es.strongs = ANY(%s) AND e.work = %s""", (keys, WORK), fetch='all') or []
    except Exception:
        return {}
    out = {}
    for sn, head, hom, gl, body, labels, method, sid in sorted(rows, key=lambda r: (RANK.get(r[6], 3), r[7])):
        labels = json.loads(labels) if isinstance(labels, str) else labels or []
        out.setdefault(sn, []).append({
            'headword': head, 'homonym': ROMAN_TEXT.get(hom) if hom else None, 'gloss': gl or '', 'html': body or '',
            'pages': [{'label': p, 'href': page_href(p, sid if k == 0 else sid + '-c'), 'scan': scan_url(p)}
                      for k, p in enumerate(labels)],
            'note': NOTES.get(method)})
    _link_lane([e for entries in out.values() for e in entries])
    return out


def lexicon_fuerst(strong_number):
    """Fürst's articles for the lexicon word page: {'entries': [...], 'credit': html}, or None."""
    m = re.search(r'\d+', str(strong_number or ''))
    if not m:
        return None
    n = int(m.group())
    found = _cached(f'word_{n}', lambda: for_words([n]).get(f'H{n}') or [])
    return {'entries': found, 'credit': CREDIT_HTML} if found else None
