"""Rashi, Ibn Ezra and Radak on the words of the Hebrew Bible, in the etymology library
(plan: reports/library-plan-2026-12-15/PLAN.md, tier 2). Only their notes on words are here: meaning, root, form,
the ancient versions, Rashi's French glosses. Their exposition and homilies are left out, as the plan asks.

Hebrew texts digitized by Sefaria (public-domain and CC0 versions only); the English was made for the RBT. Loaded by
`manage.py import_library_commentary <json>`, from reports/tier2-2026-12-21/commentaries/build.py, book by book.

Tables (search/library.py SCHEMA_SQL): library.entry, one row per note: work = one of WORKS, headword = the word as it
stands in the verse, section = the book, page = the verse in the reader's numbering ('Gen.1.2', indexed), gloss = the
kinds of note, body_html = the English, original_html = the Hebrew it translates, raw = {n, i: [indexes of the words
in the verse], part: only a part of his comment}. library.entry_strongs holds the Strong's numbers of the words.

Pages: /library/commentators/ and /library/commentators/<book>/<chapter>/. On the verse page the notes come through
/word/hebrew/notes/ and stand on the card of their word; on the lexicon word page in _lexicon_commentators.html.
"""
import json
import re
from html import escape
from urllib.parse import quote

from search.db_utils import execute_query

WORKS = {
    'rashi': {'name': 'Rashi', 'full': 'Solomon ben Isaac', 'year': 'c. 1100', 'title': 'Rashi on the Hebrew Bible',
              'sefaria': 'Rashi_on_'},
    'ibn-ezra': {'name': 'Ibn Ezra', 'full': 'Abraham Ibn Ezra', 'year': 'c. 1150', 'title': 'Ibn Ezra on the Hebrew Bible',
                 'sefaria': 'Ibn_Ezra_on_'},
    'radak-bible': {'name': 'Radak', 'full': 'David Kimhi', 'year': 'c. 1210', 'title': 'Radak on the Hebrew Bible',
                    'sefaria': 'Radak_on_'},
}
ORDER = list(WORKS)
ATTRIBUTED = 'Rashi (attributed)'
ATTRIBUTION = {
    '1 Chronicles': 'The commentary on Chronicles is printed under Rashi’s name, but it is not by him: its author cites “our Rabbi '
                    'Solomon”, that is Rashi, as someone else.',
    'Job': 'Rashi’s own commentary on Job stops at 40:20. A note in the printed text says that the rest is not his.',
}
ATTRIBUTION['2 Chronicles'] = ATTRIBUTION['1 Chronicles']
KINDS = {'meaning': 'meaning', 'grammar': 'form', 'etymology': 'derivation', 'versions': 'ancient versions',
         'laaz': 'French gloss', 'idiom': 'idiom', 'name': 'name', 'text': 'text'}
CREDIT_HTML = ('Rashi (c. 1100), Abraham Ibn Ezra (c. 1150) and David Kimhi, Radak (c. 1210): public-domain Hebrew texts '
               'digitized by <a href="https://www.sefaria.org/texts/Tanakh">Sefaria</a>. Only their notes on words are given. '
               'The English is a first translation made for the RBT with AI (Claude, December 2026); it has not been checked '
               'by a specialist, so the Hebrew stands beside it.')
CACHE_PREFIX = 'library_commentators_v2_'
DAY = 60 * 60 * 24

BOOKS = dict(zip(
    'Gen|Exod|Lev|Num|Deut|Josh|Judg|1 Sam|2 Sam|1 Kgs|2 Kgs|Isa|Jer|Ezek|Hos|Joel|Amos|Obad|Jonah|Mic|Nah|Hab|Zeph|Hag|'
    'Zech|Mal|Ps|Prov|Job|Song|Ruth|Lam|Eccl|Esth|Dan|Ezra|Neh|1 Chr|2 Chr'.split('|'),
    'Genesis|Exodus|Leviticus|Numbers|Deuteronomy|Joshua|Judges|1 Samuel|2 Samuel|1 Kings|2 Kings|Isaiah|Jeremiah|Ezekiel|'
    'Hosea|Joel|Amos|Obadiah|Jonah|Micah|Nahum|Habakkuk|Zephaniah|Haggai|Zechariah|Malachi|Psalms|Proverbs|Job|'
    'Song of Solomon|Ruth|Lamentations|Ecclesiastes|Esther|Daniel|Ezra|Nehemiah|1 Chronicles|2 Chronicles'.split('|')))
_REF = re.compile(r'\b(' + '|'.join(sorted(BOOKS, key=len, reverse=True)) + r') (\d+):(\d+)')
_TALMUD = re.compile(r'\b(Berakhot|Shabbat|Eruvin|Pesachim|Yoma|Sukkah|Beitzah|Rosh Hashanah|Taanit|Megillah|Moed Katan|'
                     r'Hagigah|Chagigah|Yevamot|Ketubot|Nedarim|Nazir|Sotah|Gittin|Kiddushin|Bava Kamma|Bava Metzia|Bava Batra|'
                     r'Sanhedrin|Makkot|Shevuot|Avodah Zarah|Menachot|Chullin|Bekhorot|Arakhin|Niddah) (\d+[ab])')
_HEB = re.compile('[\u0590-\u05FF][\u0590-\u05FF ־׳״…]*[\u0590-\u05FF׳]|[\u0590-\u05FF]')


# ---- a note as HTML (made once, at import) -----------------------------------------------------------------------
def english_html(text):
    """The English with Hebrew marked, *titles* in italics and every reference linked."""
    from search.library import reader_verse
    from search.seo_utils import book_to_slug

    def verse(m):
        c, v = reader_verse(BOOKS[m.group(1)], m.group(2), m.group(3))
        return f'<a href="/{book_to_slug(BOOKS[m.group(1)])}/{c}/{v}/">{m.group()}</a>'

    def talmud(m):
        name = {'Hagigah': 'Chagigah'}.get(m.group(1), m.group(1)).replace(' ', '_')
        return f'<a href="https://www.sefaria.org/{name}.{m.group(2)}" rel="noopener" target="_blank">{m.group()}</a>'

    html = escape(text, quote=False)
    html = re.sub(r'"(?=[^\s.,;:!?)\]])', '“', re.sub(r'(?<=[\w.,;:!?)\]…\u0590-\u05FF])"', '”', html)).replace('"', '”')
    html = html.replace("'", '’')
    html = _HEB.sub(lambda m: f'<span lang="he" dir="rtl">{m.group()}</span>', html)
    html = re.sub(r'\*([^*]+)\*', r'<i>\1</i>', html)
    return _TALMUD.sub(talmud, _REF.sub(verse, html))


def entry_row(note):
    """A row of commentary_export.json as the values of library.entry. note['ref'] is already in the reader's numbering
    (build.py converts it), so it is not converted again; the comment's own number, in the Hebrew numbering, is in the id."""
    from search import library as lib
    from search.scrolls import HEBREWDATA_CODE
    book, c, v = note['ref']
    source = re.match(r'[^:]+:[^:]+:(\d+:\d+):', note['id'])
    raw = {'n': note['n'], 'i': note['i'], 'at': [book, c, v], 'he_ref': source.group(1) if source else f'{c}:{v}'}
    if note.get('src'):                 # a remark filed under another verse still links to the comment it stands in
        raw['he_ref'] = note['src'][1:].split('.')[0]
    if note.get('part'):
        raw['part'] = 1
    return (note['who'], note['id'], note['hw'], lib.base_key(note['hw']), lib.consonants(note['hw']), book,
            f'{HEBREWDATA_CODE[book]}.{c}.{v}', ','.join(note['kinds']), english_html(note['en']),
            escape(note['he'], quote=False), json.dumps(raw, ensure_ascii=False))


def not_rashi(work, book, chapter, verse):
    """True for a comment that is printed under Rashi's name but is not by him."""
    return work == 'rashi' and (book in ('1 Chronicles', '2 Chronicles') or (book == 'Job' and (chapter, verse) > (40, 20)))


# ---- reading -----------------------------------------------------------------------------------------------------
_COLUMNS = 'e.work, e.headword, e.gloss, e.body_html, e.original_html, e.raw, e.id'


def _source(work, book, he_ref):
    name = re.sub(r'^([12]) ', lambda m: 'I' * int(m.group(1)) + ' ', book).replace('Song of Solomon', 'Song of Songs')
    return f"https://www.sefaria.org/{WORKS[work]['sefaria']}{quote(name.replace(' ', '_'))}.{he_ref.replace(':', '.')}"


def _note(row):
    from search.seo_utils import book_to_slug
    work, headword, kinds, html, hebrew, raw, _ = row
    raw = json.loads(raw) if isinstance(raw, str) else raw
    book, c, v = raw['at']
    who = ATTRIBUTED if not_rashi(work, book, c, v) else WORKS[work]['name']
    return {'who': who, 'work': work, 'year': WORKS[work]['year'], 'headword': headword,
            'kinds': [KINDS[k] for k in (kinds or '').split(',') if k in KINDS], 'html': html, 'hebrew': hebrew,
            'i': raw['i'], 'n': raw['n'], 'part': bool(raw.get('part')), 'chapter': c, 'verse': v,
            'label': f'{book} {c}:{v}', 'href': f'/{book_to_slug(book)}/{c}/{v}/', 'source': _source(work, book, raw['he_ref'])}


def _cache(key, build, ttl=DAY):
    """Cached; an empty result (before the import) is kept for a minute only."""
    from search.db_utils import safe_cache_get, safe_cache_set
    hit = safe_cache_get(CACHE_PREFIX + key)
    if hit is not None:
        return hit
    try:
        out = build()
    except Exception:
        return None
    safe_cache_set(CACHE_PREFIX + key, out, ttl if out else 60)
    return out


def verse_notes(book, chapter, verse):
    """{'credit', 'notes': [...]} for the verse page (the reader's numbering); {} without notes."""
    from search.scrolls import HEBREWDATA_CODE
    if book not in HEBREWDATA_CODE:
        return {}
    page = f'{HEBREWDATA_CODE[book]}.{int(chapter)}.{int(verse)}'

    def build():
        rows = execute_query(f'SELECT {_COLUMNS} FROM library.entry e WHERE e.work = ANY(%s) AND e.page = %s',
                             (ORDER, page), fetch='all') or []
        notes = sorted((_note(r) for r in rows), key=lambda n: (ORDER.index(n['work']), n['n']))
        return {'credit': CREDIT_HTML, 'notes': notes} if notes else {}
    return _cache(f'verse_{page}', build) or {}


def chapters():
    """{book: {chapter: notes}} in the order of the Hebrew Bible, or {}."""
    def build():
        rows = execute_query("SELECT section, split_part(page, '.', 2)::int, count(*) FROM library.entry "
                             'WHERE work = ANY(%s) GROUP BY 1, 2 ORDER BY 2', (ORDER,), fetch='all') or []
        out = {b: {} for b in BOOKS.values()}
        for book, chapter, count in rows:
            out[book][int(chapter)] = int(count)
        return {b: c for b, c in out.items() if c}
    # the cache may turn integer keys into strings (JSON)
    return {b: {int(k): n for k, n in c.items()} for b, c in (_cache('chapters', build) or {}).items()}


def stats():
    def build():
        rows = execute_query('SELECT work, count(*) FROM library.entry WHERE work = ANY(%s) GROUP BY 1', (ORDER,), fetch='all') or []
        by = {w: int(n) for w, n in rows}
        return {'notes': sum(by.values()), 'by': [{'name': WORKS[w]['name'], 'count': by.get(w, 0)} for w in ORDER]} if by else {}
    return _cache('stats', build) or {}


def chapter_href(book, chapter):
    from search.seo_utils import book_to_slug
    return f'/library/commentators/{book_to_slug(book)}/{chapter}/'


def chapter_page(book, chapter):
    """{book, chapter, verses: [{verse, href, notes}], count, prev, next}, or None."""
    every = [(b, c) for b, cs in chapters().items() for c in cs]
    if (book, chapter) not in every:
        return None

    def build():
        from search.scrolls import HEBREWDATA_CODE
        rows = execute_query(f"SELECT {_COLUMNS} FROM library.entry e WHERE e.work = ANY(%s) AND e.section = %s "
                             "AND split_part(e.page, '.', 2) = %s", (ORDER, book, str(chapter)), fetch='all') or []
        by = {}
        for n in sorted((_note(r) for r in rows), key=lambda n: (n['verse'], min(n['i'] or [99]), ORDER.index(n['work']), n['n'])):
            by.setdefault(n['verse'], []).append(n)
        code = HEBREWDATA_CODE[book]
        return [{'verse': v, 'href': ns[0]['href'], 'notes': ns, 'code': code} for v, ns in by.items()]
    verses = _cache(f'chapter_{quote(book)}_{chapter}', build)
    if not verses:
        return None
    k = every.index((book, chapter))
    link = lambda bc: {'label': f'{bc[0]} {bc[1]}', 'href': chapter_href(*bc)}
    here = {n['work'] for v in verses for n in v['notes']}
    works = [WORKS[w] for w in ORDER if w in here]   # Radak wrote on few books of the Torah and Writings: name only who is there
    names = [w['name'] for w in works]
    signed = {n['who'] for v in verses for n in v['notes']}
    if ATTRIBUTED in signed and 'Rashi' not in signed:
        names = [ATTRIBUTED if n == 'Rashi' else n for n in names]
    return {'book': book, 'chapter': chapter, 'href': chapter_href(book, chapter), 'verses': verses,
            'names': names, 'people': ['Rashi' if w['name'] == 'Rashi' else w['full'] for w in works if w['name'] != 'Rashi' or 'Rashi' in signed],
            'who': ' and '.join(filter(None, [', '.join(names[:-1]), names[-1]])),
            'count': sum(len(v['notes']) for v in verses),
            'attribution': ATTRIBUTION[book] if ATTRIBUTED in signed else '',
            'prev': link(every[k - 1]) if k else None, 'next': link(every[k + 1]) if k + 1 < len(every) else None}


def lexicon_commentators(strong_number, first=8):
    """Their notes on a word anywhere in the Bible, for the lexicon word page, or None: {notes, more, count, credit}."""
    m = re.search(r'\d+', str(strong_number or ''))
    if not m:
        return None
    num = f'H{int(m.group())}'

    def build():
        rows = execute_query(f'SELECT {_COLUMNS} FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id '
                             'WHERE es.strongs = %s AND e.work = ANY(%s) ORDER BY e.id LIMIT 200', (num, ORDER), fetch='all') or []
        order = {b: k for k, b in enumerate(BOOKS.values())}
        notes = sorted((_note(r) for r in rows), key=lambda n: (order.get(n['label'].rsplit(' ', 1)[0], 99), n['chapter'], n['verse'],
                                                               ORDER.index(n['work']), n['n']))
        return {'notes': notes[:first], 'more': notes[first:], 'count': len(notes), 'credit': CREDIT_HTML} if notes else {}
    return _cache(f'word_{num}', build) or None
