"""The Dead Sea Scrolls beside the Masoretic text, verse by verse.

The text is Martin G. Abegg Jr.'s transcription of the biblical scrolls (mostly as published in Discoveries in
the Judaean Desert), as converted by the CACCHT project (github.com/ETCBC/dss), CC BY-NC 4.0. It is exported
by scripts/dss_export.py and loaded by `manage.py import_library_dss` into library.dss_word: one row per
written word, with a mask saying which of its letters are preserved (p), preserved but uncertain (u), unreadable
(x, written ? in the letters) or reconstructed by the editor (r). Editors fill gaps with the Masoretic text, so reconstructed letters are never
counted as the scroll's evidence.

verse_witnesses() lines each scroll's words up against the verse's words in old_testament.hebrewdata and
labels each one: same, spelling (only the vowel letters ו and י, or a final א/ה, differ), different, plus (not in
the Masoretic text), minus (a Masoretic word the scroll leaves out where it is extant) or lost (reconstructed).
"""
import difflib
import re

from search.db_utils import execute_query

WORK = 'dss'
TITLE = 'The Dead Sea Scrolls: biblical manuscripts'
CREDIT_HTML = ('Transcriptions by Martin G. Abegg Jr., mostly as published in <i>Discoveries in the Judaean '
               'Desert</i>; converted by the CACCHT project (<a href="https://github.com/ETCBC/dss">ETCBC/dss</a>), '
               'licensed <a href="https://creativecommons.org/licenses/by-nc/4.0/">CC BY-NC</a>. '
               'Images: <a href="https://www.deadseascrolls.org.il/">Leon Levy Dead Sea Scrolls Digital Library</a>, '
               'Israel Antiquities Authority.')
CACHE_PREFIX = 'library_dss_verse_v1_'

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS library.dss_scroll (
    scroll   text PRIMARY KEY,
    name     text,
    iaa_url  text,
    words    integer NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS library.dss_word (
    seq          integer PRIMARY KEY,
    scroll       text NOT NULL,
    fragment     text,
    line         text,
    book         text NOT NULL,
    chapter      smallint NOT NULL,
    verse        smallint NOT NULL,
    src_chapter  smallint NOT NULL,
    src_verse    smallint NOT NULL,
    letters      text NOT NULL,
    mask         text NOT NULL,
    paleo        boolean NOT NULL DEFAULT false,
    lang         text
);
CREATE INDEX IF NOT EXISTS library_dss_word_verse_idx ON library.dss_word (book, chapter, verse, scroll, seq);
"""

# Abegg's book codes -> (the reader's book name, old_testament.hebrewdata code)
BOOKS = {
    'Gen': ('Genesis', 'Gen'), 'Ex': ('Exodus', 'Exo'), 'Lev': ('Leviticus', 'Lev'), 'Num': ('Numbers', 'Num'),
    'Deut': ('Deuteronomy', 'Deu'), 'Josh': ('Joshua', 'Jos'), 'Judg': ('Judges', 'Jdg'), 'Ruth': ('Ruth', 'Rut'),
    '1Sam': ('1 Samuel', '1Sa'), '2Sam': ('2 Samuel', '2Sa'), '1Kgs': ('1 Kings', '1Ki'), '2Kgs': ('2 Kings', '2Ki'),
    '1Chr': ('1 Chronicles', '1Ch'), '2Chr': ('2 Chronicles', '2Ch'), 'Ezra': ('Ezra', 'Ezr'),
    'Neh': ('Nehemiah', 'Neh'), 'Esth': ('Esther', 'Est'), 'Job': ('Job', 'Job'), 'Ps': ('Psalms', 'Psa'),
    'Prov': ('Proverbs', 'Pro'), 'Eccl': ('Ecclesiastes', 'Ecc'), 'Song': ('Song of Solomon', 'Sng'),
    'Is': ('Isaiah', 'Isa'), 'Jer': ('Jeremiah', 'Jer'), 'Lam': ('Lamentations', 'Lam'), 'Ezek': ('Ezekiel', 'Eze'),
    'Dan': ('Daniel', 'Dan'), 'Hos': ('Hosea', 'Hos'), 'Joel': ('Joel', 'Joe'), 'Amos': ('Amos', 'Amo'),
    'Obad': ('Obadiah', 'Oba'), 'Jonah': ('Jonah', 'Jon'), 'Mic': ('Micah', 'Mic'), 'Nah': ('Nahum', 'Nah'),
    'Hab': ('Habakkuk', 'Hab'), 'Zeph': ('Zephaniah', 'Zep'), 'Hag': ('Haggai', 'Hag'), 'Zech': ('Zechariah', 'Zec'),
    'Mal': ('Malachi', 'Mal'),
}
HEBREWDATA_CODE = {name: code for name, code in BOOKS.values()}
# names some pages use for the same book
BOOK_ALIASES = {'Song of Songs': 'Song of Solomon', 'Psalm': 'Psalms', 'Canticles': 'Song of Solomon'}


FAMOUS = {'1Qisaa': 'the Great Isaiah Scroll', '11Q5': 'the Great Psalms Scroll',
          'Mur88': 'the Minor Prophets Scroll (Wadi Murabbaʿat)'}
# how scholars write the sigla Abegg spells in plain letters
SIGLA = {'1Qisaa': '1QIsaᵃ'}
# scrolls photographed outside the IAA library (the Israel Museum's site answers over plain http only)
OTHER_IMAGES = {'1Qisaa': 'http://dss.collections.imj.org.il/isaiah'}
_ORDER = [name for name, _code in BOOKS.values()]


def scroll_label(scroll, book_counts, iaa_name=''):
    """What a scroll holds, for its heading: 'Deuteronomy', 'Exodus, Leviticus', 'Deuteronomy · phylactery'.
    Built from the words themselves (the IAA's own titles are generic and sometimes misleading: its title for
    4Q51, the great Samuel scroll, is "4Q Multiple Compositions"); the IAA's word for a phylactery or a
    mezuzah is kept."""
    if scroll in FAMOUS:
        return FAMOUS[scroll]
    total = sum(book_counts.values()) or 1
    main = [b for b, n in book_counts.items() if n / total >= 0.1] or list(book_counts)[:1]
    main.sort(key=lambda b: _ORDER.index(b) if b in _ORDER else 99)
    if len(main) == 2 and main[0].startswith('1 ') and main[1] == '2' + main[0][1:]:
        main = ['1–2' + main[0][1:]]
    label = ', '.join(main[:3]) + (' …' if len(main) > 3 else '')
    m = re.fullmatch(r'4Q(\d+)', scroll)
    number = int(m.group(1)) if m else 0
    kind = re.search(r'phylacter|mezuz', iaa_name or '', re.I)
    if (kind and kind.group(0).lower().startswith('phyl')) or 128 <= number <= 148 or scroll.startswith('Xq'):
        label += ' · phylactery'
    elif kind or 149 <= number <= 155:
        label += ' · mezuzah'
    return label


def ensure_schema(cursor):
    from search import library as lib
    lib.ensure_schema(cursor)
    cursor.execute(SCHEMA_SQL)


# ---- comparing spellings ------------------------------------------------------------------------
_FINALS = str.maketrans('ךםןףץ', 'כמנפצ')
_NOT_LETTER = re.compile(r'[^\u05D0-\u05EA]')


def letters_of(text):
    """Only the consonants of a Hebrew word, final forms kept as written."""
    return _NOT_LETTER.sub('', text or '')


def exact_key(letters):
    return letters.translate(_FINALS)


# whole words Qumran scribes spell their own way (Qimron, The Hebrew of the Dead Sea Scrolls, §100)
_QUMRAN_FORMS = {'לוא': 'לא', 'כיא': 'כי', 'מיא': 'מי', 'הואה': 'הוא', 'היאה': 'היא', 'כוה': 'כה',
                 'מואדה': 'מאד', 'מאודה': 'מאד', 'מואד': 'מאד', 'זואת': 'זאת', 'פוא': 'פה', 'רוש': 'ראש'}


def _qumran_normal(s):
    s = _QUMRAN_FORMS.get(s, s)
    if len(s) > 3 and s.endswith('מה'):      # להמה, תעובדמה = להם, תעבדם
        s = s[:-2] + 'מ'
    elif len(s) > 3 and s.endswith('כה'):    # אלוהיכה = אלהיך
        s = s[:-2] + 'כ'
    elif len(s) > 4 and s.endswith('יהו'):   # ישעיהו / ישעיה, עזיהו / עוזיה
        s = s[:-1]
    elif len(s) > 3 and s.endswith('וה'):    # נפשוה = נפשו
        s = s[:-1]
    return s


def skeleton_key(letters):
    """The word with only the letters that make it this word. Inside a word ו, י and a quiescent א come and go
    with the scribe's spelling (אנוכי, ביומי, ברשית, עוון); the usual Qumran forms are brought back to the
    common ones (לוא, להמה, אלוהיכה). The first and last letters always stay, so "and" (a leading ו) and a
    suffix (מצותו "his" / מצותי "my") make a different reading, not a spelling."""
    s = _qumran_normal(exact_key(letters))
    if len(s) <= 2:
        return s
    return s[0] + re.sub('[ויא]', '', s[1:-1]) + s[-1]


def _bare_key(letters):
    """skeleton_key without a leading conjunction ו, to pair "and X" with "X" when lining words up."""
    s = exact_key(letters)
    return skeleton_key(s[1:]) if len(s) > 2 and s[0] == 'ו' else skeleton_key(s)


def _pair(mt, sc):
    """Best monotonic pairing of two short runs of words that do not match outright: [(i or None, j or None)].
    Pairing two words scores 0.2 plus how alike their letters are, leaving one out scores 0, so with equal
    counts words pair in order and an extra word is left out where it fits worst."""
    a = [_bare_key(w) for w in mt]
    b = [_bare_key(w) for w in sc]
    n, m = len(a), len(b)
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    move = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(n, -1, -1):
        for j in range(m, -1, -1):
            options = []
            if i < n and j < m:
                sim = difflib.SequenceMatcher(None, a[i], b[j]).ratio()
                options.append((0.2 + sim + best[i + 1][j + 1], 'pair'))
            if i < n:
                options.append((best[i + 1][j], 'mt'))
            if j < m:
                options.append((best[i][j + 1], 'sc'))
            if options:
                best[i][j], move[i][j] = max(options)
    out, i, j = [], 0, 0
    while i < n or j < m:
        step = move[i][j]
        if step == 'pair':
            out.append((i, j)); i += 1; j += 1
        elif step == 'mt':
            out.append((i, None)); i += 1
        else:
            out.append((None, j)); j += 1
    return out


def _wild(scroll_key, mt_key):
    """Does a scroll word with unreadable letters (?) fit the Masoretic word? Each ? stands for one letter."""
    pattern = ''.join('.' if ch == '?' else re.escape(ch) for ch in scroll_key)
    return re.fullmatch(pattern, mt_key) is not None


def kind_of(scroll_letters, mt_letters):
    if '?' in scroll_letters:
        if _wild(exact_key(scroll_letters), exact_key(mt_letters)):
            return 'same'
        if _wild(skeleton_key(scroll_letters), skeleton_key(mt_letters)):
            return 'spelling'
        return 'different'
    if exact_key(scroll_letters) == exact_key(mt_letters):
        return 'same'
    if skeleton_key(scroll_letters) == skeleton_key(mt_letters):
        return 'spelling'
    return 'different'


# ---- the verse ----------------------------------------------------------------------------------
def mt_words(book, chapter, verse):
    """The verse's words as the reader shows them (one per old_testament.hebrewdata row), consonants only."""
    code = HEBREWDATA_CODE.get(BOOK_ALIASES.get(book, book))
    if not code:
        return []
    rows = execute_query(
        "SELECT combined_heb_niqqud, combined_heb FROM old_testament.hebrewdata WHERE ref LIKE %s ORDER BY id",
        (f'{code}.{int(chapter)}.{int(verse)}-%',), fetch='all') or []
    # the verse's last word carries the sof pasuq and any paragraph mark after it (מִצְוֹתוֹ׃ס): cut there
    return [letters_of((pointed or plain or '').split('\u05C3')[0]) for pointed, plain in rows]


def align(mt, tokens):
    """Line a scroll's words up with the Masoretic words of the verse.

    mt: [letters]; tokens: [{'t': letters, 'm': mask, ...}] in the scroll's order. Returns the tokens in order,
    each with k (kind) and i (index of its Masoretic word or None), with {'k': 'minus', 'i': n} entries where
    the scroll leaves a Masoretic word out, and per_mt: {index: kind} for the words the scroll has."""
    a = [skeleton_key(w) for w in mt]
    b = [skeleton_key(t['t']) for t in tokens]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out, per_mt = [], {}

    def lost(t):          # nothing of it can be read: filled in by the editor, or only unreadable traces
        return set(t['m']) <= {'r', 'x'}

    def put(j, i, kind):
        t = dict(tokens[j], i=i)
        t['k'] = 'lost' if lost(tokens[j]) else kind
        if t['k'] != 'lost' and 'r' in tokens[j]['m']:
            t['partial'] = True
        if i is not None:
            t['mt'] = mt[i]
            if t['k'] != 'lost':
                per_mt[i] = t['k']
        out.append(t)

    def minus(i, j_before):
        # only where the scroll's own letters survive on both sides: outside that the fragment does not
        # reach, and inside an editor's reconstruction a missing word is the editor's estimate of the space
        if 0 < j_before < len(tokens) and not lost(tokens[j_before - 1]) and not lost(tokens[j_before]):
            out.append({'k': 'minus', 'i': i, 'mt': mt[i]})
            per_mt[i] = 'minus'

    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal':
            for d in range(i2 - i1):
                put(j1 + d, i1 + d, kind_of(tokens[j1 + d]['t'], mt[i1 + d]))
        elif op == 'insert':
            for j in range(j1, j2):
                put(j, None, 'plus')
        elif op == 'delete':
            for i in range(i1, i2):
                minus(i, j1)
        else:  # replace
            joined_mt = skeleton_key(''.join(mt[i1:i2]))
            joined_sc = skeleton_key(''.join(t['t'] for t in tokens[j1:j2]))
            if joined_mt == joined_sc:          # the same letters, divided into words differently
                for j in range(j1, j2):
                    put(j, i1 + min(j - j1, i2 - i1 - 1), 'division')
                continue
            # pair the stretch by likeness, ignoring a leading "and", so an added word does not push the rest
            # out of step (Isa 53:11 1QIsa-a: יראה אור וישבע ובדעתו against יראה ישבע בדעתו)
            for x, y in _pair(mt[i1:i2], [t['t'] for t in tokens[j1:j2]]):
                if x is not None and y is not None:
                    put(j1 + y, i1 + x, kind_of(tokens[j1 + y]['t'], mt[i1 + x]))
                elif y is not None:
                    put(j1 + y, None, 'plus')
                else:
                    later = [yy for xx, yy in _pair(mt[i1:i2], [t['t'] for t in tokens[j1:j2]]) if yy is not None and xx is not None and xx > x]
                    minus(i1 + x, j1 + (later[0] if later else j2 - j1))
    return out, per_mt


def _place(frag):
    """Abegg labels columns with numbers (1QIsa-a 1-54) and fragments with f: f2ii = fragment 2, column ii."""
    frag = (frag or '').replace('_', '–')
    return f'frag. {frag[1:]}' if frag.startswith('f') else f'col. {frag}' if frag else ''


def _lines(rows):
    """'col. 3, lines 5–7' for the rows of one scroll in one verse."""
    by_frag = {}
    for r in rows:
        by_frag.setdefault(r['fragment'] or '', []).append(r['line'] or '')
    parts = []
    for frag, lines in by_frag.items():
        nums = sorted({int(x) for x in lines if x.isdigit()})
        where = (f'line {nums[0]}' if len(nums) == 1 else f'lines {nums[0]}–{nums[-1]}') if nums else ''
        parts.append(', '.join(x for x in (_place(frag), where) if x))
    return '; '.join(parts)


def verse_witnesses(book, chapter, verse):
    """Every scroll that has this verse, lined up with the Masoretic text, for the verse page.

    {'mt': [letters], 'witnesses': [{scroll, name, url, where, tokens, per_mt, counts}], 'credit': html}.
    Cached a day; an empty answer (no scroll has the verse, or the tables are not there) is cached too."""
    from search.db_utils import safe_cache_get, safe_cache_set
    book = BOOK_ALIASES.get(book, book)
    key = f'{CACHE_PREFIX}{book}_{int(chapter)}_{int(verse)}'.replace(' ', '_')
    cached = safe_cache_get(key)
    if cached is not None:
        return cached
    try:
        rows = execute_query(
            """SELECT w.scroll, w.fragment, w.line, w.letters, w.mask, w.paleo, s.name, s.iaa_url
                 FROM library.dss_word w LEFT JOIN library.dss_scroll s ON s.scroll = w.scroll
                WHERE w.book = %s AND w.chapter = %s AND w.verse = %s ORDER BY w.scroll, w.seq""",
            (book, int(chapter), int(verse)), fetch='all') or []
    except Exception:
        return {'mt': [], 'witnesses': [], 'credit': ''}     # tables not there yet
    result = {'mt': [], 'witnesses': [], 'credit': CREDIT_HTML}
    if rows:
        mt = mt_words(book, chapter, verse)
        result['mt'] = mt
        by_scroll = {}
        for scroll, frag, line, letters, mask, paleo, name, url in rows:
            by_scroll.setdefault(scroll, {'name': name, 'url': url, 'rows': []})['rows'].append(
                {'fragment': frag, 'line': line, 't': letters, 'm': mask, 'paleo': bool(paleo)})
        for scroll, d in by_scroll.items():
            tokens = [{'t': r['t'], 'm': r['m'], **({'paleo': True} if r['paleo'] else {})} for r in d['rows']]
            aligned, per_mt = align(mt, tokens) if mt else ([dict(t, k='plus', i=None) for t in tokens], {})
            counts = {}
            for t in aligned:
                counts[t['k']] = counts.get(t['k'], 0) + 1
            extant = sum(1 for t in aligned if t['k'] not in ('lost', 'minus'))
            if not extant:
                continue                         # only the editor's reconstruction: nothing of this verse survives
            result['witnesses'].append({
                'scroll': SIGLA.get(scroll, scroll), 'name': d['name'] or '', 'url': d['url'] or '', 'where': _lines(d['rows']),
                'tokens': aligned, 'per_mt': per_mt, 'counts': counts, 'extant': extant,
            })
        result['witnesses'].sort(key=lambda w: (-w['extant'], w['scroll']))
    safe_cache_set(key, result, 60 * 60 * 24)
    return result


def reader_ref(abegg_book, chapter, verse):
    """(book, chapter, verse) in the reader for one of Abegg's references (Hebrew numbering), or None."""
    from search.library import reader_verse
    entry = BOOKS.get(abegg_book)
    if not entry:
        return None
    book = entry[0]
    c, v = reader_verse(book, int(chapter), int(verse))
    return book, c, v
