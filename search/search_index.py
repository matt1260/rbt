"""
The reader's search index (/search/ and /api/find/).

The old search (search_views.search_api) ran about fifteen ILIKE scans over raw HTML per
keystroke: 2.5-4 s a query on prod, and it missed most of the Old Testament, whose reader text
is built from the per-word glosses in old_testament.hebrewdata rather than stored per verse.

This module reads every text a reader sees, once, as plain text:

- verses: Genesis literal + paraphrase (genesis table), the other OT books' literal (word
  glosses joined) + paraphrase (hebrewdata html on the -01 row), the Hebrew words, the NT RBT
  text + Greek (new_testament.nt), Joseph and Aseneth, the Gospel of Judas;
- footnotes: Genesis, OT word footnotes, NT footnote tables (placed by the verse anchors
  ``?footnote=C-V-N`` in the NT text);
- words: every Strong's number with its lemma, transliteration, gloss, RBT renderings and count.

Matching is accent-, vowel-point- and case-insensitive. English and Greek words match from the
start of a word ("light" finds "lights", not "delight"); Hebrew matches inside words, since
prefixes attach (אור finds והאור); "quoted words" match as an exact phrase.

Storage: the index is one binary file in the temp directory (about 45 MB: UTF-8 text blobs and
offset arrays). Every gunicorn worker memory-maps the same file, so the operating system holds
one copy for the container however many workers read it; no worker keeps the text on its heap.
The file is rebuilt in a background thread (one builder per container, under a file lock) when
a search finds it older than INDEX_TTL.
"""

from __future__ import annotations

import fcntl
import html as html_lib
import json
import logging
import mmap
import os
import re
import struct
import tempfile
import threading
import time
import unicodedata
from array import array
from bisect import bisect_right
from collections import Counter, OrderedDict, defaultdict
from html.parser import HTMLParser

from django.conf import settings

from search.rbt_titles import rbt_books

logger = logging.getLogger(__name__)

INDEX_VERSION = 2
INDEX_TTL = 30 * 60            # seconds; an older file is rebuilt when someone next searches
MAGIC = b'RBTSRCH%d' % INDEX_VERSION
INDEX_PATH = os.path.join(tempfile.gettempdir(), f'rbt-search-index-v{INDEX_VERSION}.bin')
LOCK_PATH = INDEX_PATH + '.lock'

NBSP = chr(0xA0)
MAQAF = chr(0x05BE)


def _ranges(*pairs):
    return ''.join(re.escape(chr(a)) + ('-' + re.escape(chr(b)) if b != a else '') for a, b in pairs)


# --------------------------------------------------------------------------------------------
# Books
# --------------------------------------------------------------------------------------------

# Database book codes in canonical order (hebrewdata uses Joe/Nah, not translator.py's Jol/Nam).
_OT_CODES = ['Gen', 'Exo', 'Lev', 'Num', 'Deu', 'Jos', 'Jdg', 'Rut', '1Sa', '2Sa', '1Ki', '2Ki',
             '1Ch', '2Ch', 'Ezr', 'Neh', 'Est', 'Job', 'Psa', 'Pro', 'Ecc', 'Sng', 'Isa', 'Jer',
             'Lam', 'Eze', 'Dan', 'Hos', 'Joe', 'Amo', 'Oba', 'Jon', 'Mic', 'Nah', 'Hab', 'Zep',
             'Hag', 'Zec', 'Mal']
_NT_CODES = ['Mat', 'Mar', 'Luk', 'Joh', 'Act', 'Rom', '1Co', '2Co', 'Gal', 'Eph', 'Php', 'Col',
             '1Th', '2Th', '1Ti', '2Ti', 'Tit', 'Phm', 'Heb', 'Jam', '1Pe', '2Pe', '1Jo', '2Jo',
             '3Jo', 'Jud', 'Rev']
_CODE_ALIASES = {'Jol': 'Joe', 'Nam': 'Nah'}


def _load_books():
    """[{slug, name, title, t, code, v, first}] in canonical order, then the books beyond the canon
    (t='apoc'; add new ones here, with the chapter or page they open at as first)."""
    path = os.path.join(settings.BASE_DIR, 'static', 'data', 'bible-index.json')
    with open(path, encoding='utf-8') as fh:
        index = json.load(fh)
    codes = _OT_CODES + _NT_CODES
    books = []
    for i, entry in enumerate(index[:66]):
        books.append({
            'slug': entry['slug'], 'name': entry['name'], 't': entry['t'], 'v': entry['v'],
            'code': codes[i], 'title': rbt_books.get(entry['name'], entry['name']), 'first': 1,
        })
    books.append({'slug': 'aseneth', 'name': 'Joseph and Aseneth', 't': 'apoc', 'v': [],
                  'code': 'Asen', 'title': 'He Adds and Storehouse', 'first': 1})
    books.append({'slug': 'judas', 'name': 'Gospel of Judas', 't': 'apoc', 'v': [],
                  'code': 'Judas', 'title': 'Gospel of Judas', 'first': 33})
    return books


BOOKS = _load_books()
BOOK_BY_CODE = {b['code']: i for i, b in enumerate(BOOKS)}
BOOK_BY_SLUG = {b['slug']: i for i, b in enumerate(BOOKS)}
_BOOK_BY_LOWER_CODE = {b['code'].lower(): i for i, b in enumerate(BOOKS)}
ASENETH = BOOK_BY_SLUG['aseneth']
JUDAS = BOOK_BY_SLUG['judas']


def _book_index(code):
    code = _CODE_ALIASES.get(code, code)
    if code in BOOK_BY_CODE:
        return BOOK_BY_CODE[code]
    return _BOOK_BY_LOWER_CODE.get((code or '').lower())


def verse_url(book_i, chapter, verse=None):
    book = BOOKS[book_i]
    if book_i == ASENETH:
        return f'/aseneth/{chapter}/'
    if book_i == JUDAS:
        return f'/judas/{chapter}/'
    if not verse:
        return f"/{book['slug']}/{chapter}/"
    return f"/{book['slug']}/{chapter}/{verse}/"


def ref_label(book_i, chapter, verse=None):
    book = BOOKS[book_i]
    if book_i == JUDAS:
        return f'Gospel of Judas {chapter}' + (f', line {verse}' if verse else '')
    return f"{book['name']} {chapter}" + (f':{verse}' if verse else '')


# --------------------------------------------------------------------------------------------
# Text: HTML to plain text, normalisation, highlighting
# --------------------------------------------------------------------------------------------

_SKIP_TAGS = {'sup', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'script', 'style', 'figure', 'video',
              'audio', 'svg', 'noscript', 'object', 'iframe', 'template'}
_SKIP_CLASSES = {'tooltip-container', 'tooltip', 'tooltip2', 'rbt-media-row', 'touch-indicator',
                 'note-location', 'verse_ref', 'sdfootnoteanc', 'sdfootnotesym', 'rbt-media'}
_VOID = {'img', 'br', 'hr', 'input', 'source', 'meta', 'link', 'wbr', 'col', 'area', 'embed',
         'track', 'param', 'base'}
_BLOCK = {'p', 'div', 'li', 'tr', 'td', 'th', 'blockquote', 'ul', 'ol', 'table', 'section',
          'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}


class _TextExtractor(HTMLParser):
    """Reader-visible text: no footnote numbers, headings, picture captions or media."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _VOID:
            if tag == 'br' and not self.skip:
                self.out.append(' ')
            return
        if self.skip:
            self.skip += 1
            return
        classes = set()
        for name, value in attrs:
            if name == 'class' and value:
                classes.update(value.split())
        if tag in _SKIP_TAGS or classes & _SKIP_CLASSES:
            self.skip = 1
            return
        if tag in _BLOCK:
            self.out.append(' ')

    def handle_endtag(self, tag):
        if tag in _VOID:
            return
        if self.skip:
            self.skip -= 1
            return
        if tag in _BLOCK:
            self.out.append(' ')

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


_WS = re.compile(r'\s+')
_SPACE_BEFORE_PUNCT = re.compile(r'\s+([,.;:!?' + re.escape(chr(0x05C3)) + r'])')


def plain_text(markup):
    if not markup:
        return ''
    if '<' not in markup and '&' not in markup:
        text = markup
    else:
        parser = _TextExtractor()
        try:
            parser.feed(markup)
            parser.close()
            text = ''.join(parser.out)
        except Exception:                            # malformed markup: a crude strip
            text = html_lib.unescape(re.sub(r'<[^>]+>', ' ', markup))
    text = _WS.sub(' ', text.replace(NBSP, ' ')).strip()
    return _SPACE_BEFORE_PUNCT.sub(r'\1', text)


# Removed before matching: spacing modifier letters (ʼ ʾ), combining accents and breathings
# (Greek after NFD), Hebrew points and cantillation, Arabic harakat, other combining marks.
_MARKS = re.compile('[' + _ranges((0x02B0, 0x02FF), (0x0300, 0x036F), (0x0483, 0x0489),
                                  (0x0591, 0x05BD), (0x05BF, 0x05BF), (0x05C1, 0x05C2),
                                  (0x05C4, 0x05C5), (0x05C7, 0x05C7), (0x0610, 0x061A),
                                  (0x064B, 0x065F), (0x1DC0, 0x1DFF), (0x20D0, 0x20FF),
                                  (0xFE20, 0xFE2F)) + ']')
_HEB_FINALS = str.maketrans({0x05DA: 0x05DB, 0x05DD: 0x05DE, 0x05DF: 0x05E0, 0x05E3: 0x05E4,
                             0x05E5: 0x05E6})
_NON_WORD = re.compile(r'[\W_]+')
_HEBREW = re.compile('[' + _ranges((0x05D0, 0x05EA)) + ']')
_GREEK = re.compile('[' + _ranges((0x0370, 0x03FF), (0x1F00, 0x1FFF)) + ']')


def normalize(text):
    """' words like this ' - no accents or points, folded case, Hebrew final letters as
    medial, punctuation as single spaces, padded so ' word' finds a word start."""
    t = _MARKS.sub('', unicodedata.normalize('NFD', text or ''))
    t = t.casefold().translate(_HEB_FINALS)
    t = _NON_WORD.sub(' ', t).strip()
    return f' {t} ' if t else ''


def _normalize_char(c):
    t = _MARKS.sub('', unicodedata.normalize('NFD', c)).casefold().translate(_HEB_FINALS)
    return _NON_WORD.sub(' ', t)


def _normalize_with_map(text):
    """normalize(text) plus, for each of its characters, the index in text it came from."""
    chars, origin = [' '], [0]
    for i, c in enumerate(text):
        for n in _normalize_char(c):
            if n == ' ' and chars[-1] == ' ':
                continue
            chars.append(n)
            origin.append(i)
    if chars[-1] != ' ':
        chars.append(' ')
        origin.append(len(text))
    return ''.join(chars), origin


def script_of(text):
    if _HEBREW.search(text):
        return 'hebrew'
    if _GREEK.search(text):
        return 'greek'
    return 'latin'


# --------------------------------------------------------------------------------------------
# Queries
# --------------------------------------------------------------------------------------------

# Too common to mark on their own; still required to match.
_QUIET = {'the', 'a', 'an', 'and', 'of', 'to', 'in', 'is', 'it', 'he', 'she', 'his', 'her', 'be',
          'on', 'at', 'as', 'by', 'for', 'or', 'with', 'from', 'that', 'this', 'are', 'was'}


class Query:
    """A parsed query: needles that must all occur in one text, and a phrase that ranks first.

    Words match from a word start (Hebrew: anywhere, since prefixes attach); "quoted words"
    must occur as an exact phrase of whole words.
    """

    def __init__(self, raw):
        self.raw = (raw or '').strip()[:200]
        self.needles = []            # normalized needles (str), with their leading space if any
        self.phrase = None           # the unquoted words in order, ranked above scattered hits
        quoted = [a or b for a, b in re.findall(r'"([^"]+)"|“([^”]+)”', self.raw)]
        rest = re.sub(r'"[^"]*"|“[^”]*”', ' ', self.raw).replace('"', ' ')
        for text in quoted:
            norm = normalize(text)
            if norm.strip():
                self.needles.append(norm.strip() if script_of(norm) == 'hebrew' else norm)
        words = [w for w in normalize(rest).split() if w][:12]
        long_words = [w for w in words if len(w) >= 2] or words
        for w in long_words:
            self.needles.append(w if script_of(w) == 'hebrew' else ' ' + w)
        if len(words) > 1 and not quoted:
            joined = ' '.join(words)
            self.phrase = joined if script_of(joined) == 'hebrew' else ' ' + joined
            if len(long_words) < len(words):
                # "I am": a one-letter word is too common to look for alone, so the phrase
                # itself is what must match
                self.needles.append(self.phrase)
        self.scripts = {script_of(n) for n in self.needles}

    @property
    def ok(self):
        return bool(self.needles) and sum(len(n.strip()) for n in self.needles) >= 2

    def marks(self):
        """The needles worth marking in a text, longest first."""
        loud = [n for n in self.needles if n.strip() not in _QUIET] or self.needles
        return sorted(([self.phrase] if self.phrase else []) + loud, key=len, reverse=True)


def _spans(text, query):
    """Character ranges of text to mark for query, merged and sorted."""
    norm, origin = _normalize_with_map(text)
    spans = []
    for needle in query.marks():
        core = needle.strip()
        if not core:
            continue
        lead = len(needle) - len(needle.lstrip(' '))
        whole_word = script_of(core) != 'hebrew'
        start = 0
        while True:
            at = norm.find(needle, start)
            if at < 0:
                break
            a, b = at + lead, at + lead + len(core)
            o_start, o_end = origin[a], origin[b - 1] + 1
            if whole_word:                             # "light" marks all of "lightened"
                while o_end < len(text) and (text[o_end].isalnum()
                                             or unicodedata.category(text[o_end]).startswith('M')):
                    o_end += 1
            spans.append((o_start, o_end))
            start = at + 1
    spans.sort()
    merged = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def highlight(text, query, width=None):
    """HTML-escaped text with <mark> around the matches; with width, a window of about that
    many characters around the best match (the phrase, else the longest word), ellipses where
    the text is cut."""
    if not text:
        return ''
    spans = _spans(text, query)
    lo, hi = 0, len(text)
    if width and len(text) > width:
        anchor = max(spans, key=lambda s: s[1] - s[0]) if spans else (0, 0)
        lo = max(0, anchor[0] - width // 3)
        if lo:
            space = text.find(' ', lo)
            lo = space + 1 if 0 <= space < anchor[0] else lo
        hi = min(len(text), lo + width)
        if hi < len(text):
            space = text.rfind(' ', lo, hi)
            hi = space if space > anchor[1] else hi
    out = ['…' if lo else '']
    pos = lo
    for s, e in spans:
        if e <= pos or s >= hi:
            continue
        s, e = max(s, pos), min(e, hi)
        out.append(html_lib.escape(text[pos:s]))
        out.append('<mark>' + html_lib.escape(text[s:e]) + '</mark>')
        pos = e
    out.append(html_lib.escape(text[pos:hi]))
    if hi < len(text):
        out.append('…')
    return ''.join(out)


# --------------------------------------------------------------------------------------------
# References ("John 3:16", "ps 23", "1 cor 13", "In the Summit 2") and Strong's numbers
# --------------------------------------------------------------------------------------------

_ALIASES = {
    'jn': 'john', 'jhn': 'john', 'mt': 'matthew', 'mk': 'mark', 'mrk': 'mark', 'lk': 'luke',
    'ps': 'psalms', 'psa': 'psalms', 'psalm': 'psalms', 'pss': 'psalms', 'jas': 'james',
    'jm': 'james', 'sos': 'song-of-solomon', 'song': 'song-of-solomon',
    'songofsongs': 'song-of-solomon', 'canticles': 'song-of-solomon', 'qoheleth': 'ecclesiastes',
    'qoh': 'ecclesiastes', 'jdg': 'judges', 'jg': 'judges', 'ezk': 'ezekiel', 'eze': 'ezekiel',
    'ez': 'ezekiel', 'jl': 'joel', 'na': 'nahum', 'zep': 'zephaniah', 'zph': 'zephaniah',
    'hg': 'haggai', 'zec': 'zechariah', 'php': 'philippians', 'phil': 'philippians',
    'phm': 'philemon', 'phlm': 'philemon', 'apocalypse': 'revelation',
    'revelations': 'revelation', 'dt': 'deuteronomy', 'nm': 'numbers', 'lv': 'leviticus',
    'gn': 'genesis', 'ex': 'exodus', 'jb': 'job', 'pr': 'proverbs', 'prv': 'proverbs',
    'am': 'amos', 'ob': 'obadiah', 'mi': 'micah', 'hb': 'habakkuk', 'ml': 'malachi',
    'josephandaseneth': 'aseneth', 'asenath': 'aseneth', 'gospelofjudas': 'judas',
}
_ORDINALS = {'first': '1', 'second': '2', 'third': '3', 'i': '1', 'ii': '2', 'iii': '3'}
_REF = re.compile(r'^(.*?)\s*(\d+)?(?:\s*[:.,\s]\s*(\d+))?\s*$')
_STRONGS = re.compile(r'^\s*([hg])\s*0*(\d{1,5})[a-z]?\s*$', re.I)


def _key(text):
    t = _MARKS.sub('', unicodedata.normalize('NFD', (text or '').casefold()))
    return re.sub(r'[\W_]+', '', t)


_BOOK_KEYS = [[k for k in {_key(b['name']), _key(b['slug']), _key(b['title'])} if k]
              for b in BOOKS]


def match_books(k, starts_only=False):
    """(book indexes matching key k, best first; sure) - as the verse page's go-to picker."""
    if k in _ALIASES and _ALIASES[k] in BOOK_BY_SLUG:
        return [BOOK_BY_SLUG[_ALIASES[k]]], True
    exact, starts, inside = [], [], []
    for i, keys in enumerate(_BOOK_KEYS):
        if k in keys:
            exact.append(i)
        elif any(x.startswith(k) for x in keys):
            starts.append(i)
        elif not starts_only and len(k) > 2 and any(k in x for x in keys):
            inside.append(i)
    found = exact + starts + inside
    return found, bool(exact) or len(found) == 1


def parse_reference(raw):
    """[{kind, label, sub, url}]: the places a query names, best first; [] for plain words."""
    text = (raw or '').strip().lower()
    if not text or len(text) > 60:
        return []
    m = _STRONGS.match(text)
    if m:
        letter, num = m.group(1).upper(), int(m.group(2))
        if num:
            lang = 'hebrew' if letter == 'H' else 'greek'
            return [{'kind': 'word', 'label': f"Strong's {letter}{num}",
                     'sub': 'Every occurrence of the word', 'url': f'/word/{lang}/{num}/'}]
    text = re.sub(r'\s*[-–—]\s*\d+(?:\s*[:.]\s*\d+)?\s*$', '', text)     # "gen 1:1-5" -> "gen 1:1"
    m = _REF.match(text)
    if not m:
        return []
    name, chapter, verse = m.group(1).strip(), m.group(2), m.group(3)
    lead = re.match(r'^(first|second|third|iii|ii|i)\s+(.*)$', name)
    if lead:
        name = _ORDINALS[lead.group(1)] + lead.group(2)
    if not name:
        return []
    k = _key(name)
    if not k or (not chapter and len(k) < 4):
        return []
    books, sure = match_books(k, starts_only=not chapter)
    if not books:
        return []
    if chapter:
        if not sure:
            return []
        bi = books[0]
        book = BOOKS[bi]
        ch, vs = int(chapter), int(verse) if verse else 0
        counts = book['v']
        if counts and not 1 <= ch <= len(counts):
            n = len(counts)
            return [{'kind': 'book', 'label': book['name'], 'url': verse_url(bi, 1),
                     'sub': f"{book['name']} has {n} chapter{'s' if n != 1 else ''}"}]
        if vs and counts and vs > counts[ch - 1]:
            return [{'kind': 'chapter', 'label': ref_label(bi, ch), 'url': verse_url(bi, ch),
                     'sub': f"{book['name']} {ch} has {counts[ch - 1]} verses"}]
        kind = 'verse' if vs else 'chapter'
        return [{'kind': kind, 'label': ref_label(bi, ch, vs), 'url': verse_url(bi, ch, vs),
                 'sub': book['title'] if book['title'] != book['name'] else ''}]
    out = []
    for bi in books[:3]:
        book = BOOKS[bi]
        out.append({'kind': 'book', 'label': book['name'], 'url': verse_url(bi, 1),
                    'sub': book['title'] if book['title'] != book['name'] else ''})
    return out


# --------------------------------------------------------------------------------------------
# Building
# --------------------------------------------------------------------------------------------

FIELD_LABELS = ['Literal', 'Paraphrase', 'RBT', 'English', 'Scene', 'Note', 'Hebrew', 'Greek',
                'Coptic']
_F = {name: i for i, name in enumerate(FIELD_LABELS)}
_LATIN_FIELDS = {_F['Literal'], _F['Paraphrase'], _F['RBT'], _F['English'], _F['Scene'],
                 _F['Note']}
BUCKETS = ('latin', 'hebrew', 'greek')

_GREEK_LATIN = {'α': 'a', 'β': 'b', 'γ': 'g', 'δ': 'd', 'ε': 'e', 'ζ': 'z', 'η': 'e', 'θ': 'th',
                'ι': 'i', 'κ': 'k', 'λ': 'l', 'μ': 'm', 'ν': 'n', 'ξ': 'x', 'ο': 'o', 'π': 'p',
                'ρ': 'r', 'σ': 's', 'ς': 's', 'τ': 't', 'υ': 'u', 'φ': 'ph', 'χ': 'ch', 'ψ': 'ps',
                'ω': 'o'}
_ROUGH = chr(0x0314)


def greek_translit(word):
    """λόγος -> 'logos', ἀγάπη -> 'agape', ἁμαρτία -> 'hamartia' (for matching only)."""
    out = []
    decomposed = unicodedata.normalize('NFD', (word or '').lower())
    for i, c in enumerate(decomposed):
        if c == _ROUGH and len(out) == 1:
            out.insert(0, 'h')
        elif c in _GREEK_LATIN:
            if c == 'γ' and i + 1 < len(decomposed) and decomposed[i + 1] in 'γκξχ':
                out.append('n')
            else:
                out.append(_GREEK_LATIN[c])
    return ''.join(out)


def _ref_parts(ref):
    """'Exo.3.14-05' -> ('Exo', 3, 14, 5); None when malformed."""
    m = re.match(r'^([1-3]?[A-Za-z]+)\.(\d+)\.(\d+)(?:-(\d+))?', ref or '')
    if not m:
        return None
    return m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4) or 0)


def _strongs_entries(field):
    """'H9001=ו=seq/H0559=אָמַר=to say' -> [(559, 'אָמַר', 'to say')], grammar codes dropped."""
    out = []
    for part in (field or '').split('/'):
        bits = part.split('=')
        m = re.match(r'^H0*(\d+)', bits[0].strip())
        if not m:
            continue
        num = int(m.group(1))
        if not num or num >= 9000:
            continue
        lemma = bits[1].strip() if len(bits) > 1 else ''
        gloss = '='.join(bits[2:]).split('_§')[0].split('@')[0].strip() if len(bits) > 2 else ''
        out.append((num, lemma, gloss))
    return out


def _stream(sql, name, size=5000):
    """Rows of sql through a server-side cursor, so a 300k-row table never sits in memory."""
    from django.db import connection, transaction
    connection.ensure_connection()
    with transaction.atomic():
        cur = connection.connection.cursor(name=name)
        cur.itersize = size
        try:
            cur.execute(sql)
            for row in cur:
                yield row
        finally:
            cur.close()


def _rows(sql):
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute(sql)
        return cur.fetchall()


class Builder:
    """Collects the texts; write() turns them into an index file."""

    def __init__(self):
        self.verses = {}                 # (book_i, chapter, verse) -> {field: text}
        self.notes = []                  # (book_i, chapter, verse, text)
        self.heb = defaultdict(lambda: [0, Counter(), Counter(), Counter(), set()])
        self.grk = defaultdict(lambda: [0, Counter(), Counter(), Counter(), set()])
        self.heb_translit = {}
        self.greek_heads = {}

    def put(self, book_i, chapter, verse, field, text):
        if text:
            self.verses.setdefault((book_i, chapter, verse or 0), {})[field] = text

    # -- sources ---------------------------------------------------------------------------
    def load_database(self):
        self._hebrewdata()
        self._hebrew_dictionary()
        self._genesis()
        self._nt()
        self._greek_words()
        self._storehouse()
        from search.greek_headwords import _table as greek_headword_table
        self.greek_heads = greek_headword_table()[0]

    def _hebrewdata(self):
        sql = ('SELECT ref, eng, strongs, combined_heb_niqqud, html, footnote '
               'FROM old_testament.hebrewdata ORDER BY ref COLLATE "C"')
        group, group_key = [], None
        for ref, eng, strongs, heb, html, footnote in _stream(sql, 'rbt_search_hebrewdata'):
            parts = _ref_parts(ref)
            if not parts:
                continue
            bi = _book_index(parts[0])
            if bi is None:
                continue
            key = (bi, parts[1], parts[2])
            if key != group_key:
                self._hebrew_verse(group_key, group)
                group, group_key = [], key
            eng = plain_text(eng) if eng else ''
            heb = (heb or '').strip()
            group.append((parts[3], eng, heb))
            if html and parts[3] == 1 and parts[0] != 'Gen':
                self.put(bi, parts[1], parts[2], _F['Paraphrase'], plain_text(html))
            if footnote and footnote.strip():
                note = plain_text(footnote)
                if note:
                    self.notes.append((bi, parts[1], parts[2], note))
            for num, lemma, gloss in _strongs_entries(strongs):
                w = self.heb[num]
                w[0] += 1
                if lemma:
                    w[1][lemma] += 1
                if gloss:
                    w[2][gloss] += 1
                if eng:
                    w[3][eng] += 1
                if heb:
                    w[4].add(normalize(heb).strip())
                break                    # the word's main entry; the rest are particles
        self._hebrew_verse(group_key, group)

    def _hebrew_verse(self, key, items):
        if not key or not items:
            return
        bi, ch, vs = key
        items.sort()
        if BOOKS[bi]['code'] != 'Gen':     # Genesis has its own literal (genesis.html)
            self.put(bi, ch, vs, _F['Literal'], _WS.sub(' ', ' '.join(g for _, g, _ in items if g)).strip())
        hebrew = ' '.join(h for _, _, h in items if h).replace(MAQAF + ' ', MAQAF)
        self.put(bi, ch, vs, _F['Hebrew'], hebrew)

    def _hebrew_dictionary(self):
        try:
            for number, xlit in _rows('SELECT strong_number, xlit '
                                      'FROM old_testament.strongs_hebrew_dictionary'):
                m = re.match(r'^H0*(\d+)$', (number or '').strip())
                if m and xlit:
                    self.heb_translit[int(m.group(1))] = xlit.strip()
        except Exception:
            logger.exception('search index: Hebrew dictionary not loaded')

    def _genesis(self):
        gen = BOOK_BY_CODE['Gen']
        for ch, vs, html, para in _rows('SELECT chapter, verse, html, rbt_reader FROM genesis'):
            self.put(gen, ch, vs, _F['Literal'], plain_text(html))
            self.put(gen, ch, vs, _F['Paraphrase'], plain_text(para))
        for fid, body in _rows('SELECT footnote_id, footnote_html FROM genesis_footnotes'):
            m = re.match(r'^(\d+)-(\d+)', fid or '')
            note = plain_text(body)
            if m and note:
                self.notes.append((gen, int(m.group(1)), int(m.group(2)), note))

    def _nt(self):
        anchors = {}                     # (book code, note number) -> (chapter, verse)
        for code, ch, vs, rbt, greek in _stream(
                'SELECT book, chapter, startverse, rbt, versetext FROM new_testament.nt',
                'rbt_search_nt', 2000):
            bi = _book_index(code)
            if bi is None or ch is None or vs is None:
                continue
            self.put(bi, ch, vs, _F['RBT'], plain_text(rbt))
            self.put(bi, ch, vs, _F['Greek'], plain_text(greek))
            for c, v, n in re.findall(r'footnote=(\d+)-(\d+)-([0-9A-Za-z]+)', rbt or ''):
                anchors.setdefault((BOOKS[bi]['code'], n.lower()), (int(c), int(v)))
        tables = _rows("SELECT table_name FROM information_schema.tables "
                       "WHERE table_schema = 'new_testament' AND table_name LIKE '%footnotes'")
        for (table,) in tables:
            if not re.match(r'^[a-z0-9_]+$', table):
                continue
            for fid, body in _rows(f'SELECT footnote_id, footnote_html FROM new_testament."{table}"'):
                m = re.match(r'^([1-3]?[A-Za-z]+)-([0-9A-Za-z]+)$', (fid or '').strip())
                if not m:
                    continue
                bi = _book_index(m.group(1))
                place = anchors.get((BOOKS[bi]['code'], m.group(2).lower())) if bi is not None else None
                note = plain_text(body) if place else ''
                if note:
                    self.notes.append((bi, place[0], place[1], note))

    def _greek_words(self):
        for strongs, lemma, translit, english in _stream(
                'SELECT strongs, lemma, translit, english FROM rbt_greek.strongs_greek',
                'rbt_search_greek', 10000):
            m = re.match(r'^\s*G?0*(\d+)', str(strongs or ''))
            if not m or not int(m.group(1)):
                continue
            w = self.grk[int(m.group(1))]
            w[0] += 1
            if lemma:
                w[1][lemma.strip()] += 1
                w[4].add(normalize(lemma).strip())
            if translit:
                w[2][translit.strip()] += 1
            if english:
                w[3][english.strip()] += 1

    def _storehouse(self):
        try:
            for ch, vs, english, greek in _rows(
                    'SELECT chapter, verse, english, greek FROM joseph_aseneth.aseneth'):
                if ch is not None:
                    self.put(ASENETH, ch, vs, _F['English'], plain_text(english))
                    self.put(ASENETH, ch, vs, _F['Greek'], plain_text(greek))
        except Exception:
            logger.exception('search index: Joseph and Aseneth not loaded')
        try:
            for codex, scene, content in _rows(
                    'SELECT codex, scene_title, content FROM gospel_of_judas.judas_prose'):
                self.put(JUDAS, codex, 0, _F['Scene'], plain_text(content))
            for codex, line, coptic, greek, english, notes in _rows(
                    'SELECT codex, line_num, coptic, greek, english, notes '
                    'FROM gospel_of_judas.judas_interlinear'):
                self.put(JUDAS, codex, line, _F['English'], plain_text(english))
                self.put(JUDAS, codex, line, _F['Greek'], plain_text(greek))
                self.put(JUDAS, codex, line, _F['Coptic'], plain_text(coptic))
                self.put(JUDAS, codex, line, _F['Note'], plain_text(notes))
        except Exception:
            logger.exception('search index: Gospel of Judas not loaded')

    # -- the words list ---------------------------------------------------------------------
    def _words(self):
        words = []
        for num, (count, lemmas, glosses, renders, forms) in self.heb.items():
            lemma = lemmas.most_common(1)[0][0] if lemmas else ''
            gloss = glosses.most_common(1)[0][0] if glosses else ''
            top = [r for r, _ in renders.most_common(4)]
            translit = self.heb_translit.get(num, '')
            words.append(('hebrew', num, lemma, translit, gloss, top, count, forms, [translit]))
        for num, (count, lemmas, translits, renders, forms) in self.grk.items():
            head = self.greek_heads.get(str(num)) or (lemmas.most_common(1)[0][0] if lemmas else '')
            translit = translits.most_common(1)[0][0] if translits else ''
            top = [r for r, _ in renders.most_common(4)]
            words.append(('greek', num, head, greek_translit(head), top[0] if top else '', top,
                          count, forms | {normalize(head).strip()},
                          [greek_translit(head), translit]))
        words.sort(key=lambda w: -w[6])
        return words

    # -- writing ----------------------------------------------------------------------------
    def write(self, path, build_seconds=0.0):
        sections = OrderedDict()
        keys = sorted(self.verses)
        sections['verse_book'] = array('B', (k[0] for k in keys))
        sections['verse_ch'] = array('H', (k[1] for k in keys))
        sections['verse_vs'] = array('H', (min(k[2], 65535) for k in keys))
        buckets = {b: ([], [], [], []) for b in BUCKETS}          # norm, display, owner, label
        for vi, key in enumerate(keys):
            for label, text in sorted(self.verses[key].items()):
                norm = normalize(text)
                if not norm:
                    continue
                bucket = 'latin' if label in _LATIN_FIELDS else script_of(text)
                parts = buckets[bucket]
                parts[0].append(norm)
                parts[1].append(text)
                parts[2].append(vi)
                parts[3].append(label)
        for b, (norms, displays, owners, labels) in buckets.items():
            _blob(sections, f'{b}_norm', norms, sep='\n')
            _blob(sections, f'{b}_disp', displays)
            sections[f'{b}_owner'] = array('I', owners)
            sections[f'{b}_label'] = array('B', labels)
        self.notes.sort(key=lambda n: (n[0], n[1], n[2]))
        _blob(sections, 'note_norm', [normalize(n[3]) for n in self.notes], sep='\n')
        _blob(sections, 'note_disp', [n[3] for n in self.notes])
        sections['note_book'] = array('B', (n[0] for n in self.notes))
        sections['note_ch'] = array('H', (n[1] for n in self.notes))
        sections['note_vs'] = array('H', (min(n[2], 65535) for n in self.notes))
        words = self._words()
        sections['word_lang'] = array('B', (0 if w[0] == 'hebrew' else 1 for w in words))
        sections['word_num'] = array('I', (w[1] for w in words))
        _blob(sections, 'word_meta', [json.dumps({
            'lang': w[0], 'num': w[1], 'lemma': w[2], 'translit': w[3], 'gloss': w[4],
            'renders': w[5], 'count': w[6]}, ensure_ascii=False) for w in words])
        _blob(sections, 'word_forms', [_spaced(set(w[7]) | {normalize(w[2]).strip()}) for w in words],
              sep='\n')
        _blob(sections, 'word_tr', [_spaced(_translit_keys(w[8])) for w in words], sep='\n')
        _blob(sections, 'word_lemma', [normalize(w[2]) or ' ' for w in words], sep='\n')
        _blob(sections, 'word_rend', ['|' + '|'.join(sorted({normalize(r).strip() for r in [w[4]] + w[5]
                                                             if r} - {''})) + '|' for w in words], sep='\n')
        _blob(sections, 'word_text', [normalize(' '.join([w[4]] + w[5])) for w in words], sep='\n')
        header = {'version': INDEX_VERSION, 'built': time.time(), 'build_seconds': build_seconds,
                  'counts': {'verses': len(keys), 'notes': len(self.notes), 'words': len(words)},
                  'sections': {}}
        _write_file(path, header, sections)
        return header


def _translit_keys(values):
    """Normalized transliterations plus plainer spellings: Strong's 'ʼĕlôhîym' -> 'elohiym'
    and 'elohim', 'ʼôwr' -> 'owr' and 'or'."""
    keys = set()
    for value in values:
        norm = normalize(value).strip()
        if norm:
            keys.add(norm)
            keys.add(re.sub(r'iy', 'i', re.sub(r'([ou])w', r'\1', norm)))
    return keys


def _spaced(items):
    return ' ' + ' '.join(sorted(i for i in items if i)) + ' '


def _blob(sections, name, texts, sep=''):
    """texts joined as UTF-8 under name, their byte offsets (n + 1) under name_off."""
    offsets = array('I', [0])
    chunks = []
    total = 0
    for text in texts:
        data = (text + sep).encode('utf-8')
        chunks.append(data)
        total += len(data)
        offsets.append(total)
    sections[name] = b''.join(chunks)
    sections[name + '_off'] = offsets


def _write_file(path, header, sections):
    """MAGIC, header length (8 bytes), header JSON, then each section 8-byte aligned."""
    layout, cursor = {}, 0
    payloads = []
    for name, data in sections.items():
        raw = data.tobytes() if isinstance(data, array) else data
        kind = data.typecode if isinstance(data, array) else 'bytes'
        layout[name] = [cursor, len(raw), kind]
        pad = (-len(raw)) % 8
        payloads.append(raw + b'\0' * pad)
        cursor += len(raw) + pad
    header['sections'] = layout
    head = json.dumps(header).encode('utf-8')
    head += b' ' * ((-(len(MAGIC) + 8 + len(head))) % 8)
    directory = os.path.dirname(path) or '.'
    fd, tmp = tempfile.mkstemp(dir=directory, prefix='.rbt-search-')
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(MAGIC)
            fh.write(struct.pack('<Q', len(head)))
            fh.write(head)
            for chunk in payloads:
                fh.write(chunk)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def build_index_file(path=INDEX_PATH):
    started = time.time()
    builder = Builder()
    builder.load_database()
    header = builder.write(path, round(time.time() - started, 2))
    logger.info('search index built in %.1fs: %s', time.time() - started, header['counts'])
    return header


# --------------------------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------------------------

class Index:
    """A memory-mapped index file."""

    def __init__(self, path):
        with open(path, 'rb') as fh:
            st = os.fstat(fh.fileno())
            self.mm = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
        if self.mm[:len(MAGIC)] != MAGIC:
            raise ValueError('not a search index file')
        (head_len,) = struct.unpack('<Q', self.mm[len(MAGIC):len(MAGIC) + 8])
        start = len(MAGIC) + 8
        self.header = json.loads(self.mm[start:start + head_len].decode('utf-8'))
        self.identity = (st.st_ino, st.st_mtime_ns, st.st_size)
        self.built = self.header['built']
        base = start + head_len
        view = memoryview(self.mm)
        self.ranges, self.arrays = {}, {}
        for name, (offset, length, kind) in self.header['sections'].items():
            a = base + offset
            if kind == 'bytes':
                self.ranges[name] = (a, a + length)
            else:
                self.arrays[name] = view[a:a + length].cast(kind)

    def verse_index(self, book_i, chapter, verse):
        """The verse's index, by binary search over the sorted (book, chapter, verse) arrays."""
        books, chs, vss = self.arrays['verse_book'], self.arrays['verse_ch'], self.arrays['verse_vs']
        lo, hi, want = 0, len(books), (book_i, chapter, verse)
        while lo < hi:
            mid = (lo + hi) // 2
            if (books[mid], chs[mid], vss[mid]) < want:
                lo = mid + 1
            else:
                hi = mid
        if lo < len(books) and (books[lo], chs[lo], vss[lo]) == want:
            return lo
        return None

    def verse_fields(self, vi):
        """[(label, bucket, field index)] of verse vi."""
        out = []
        for bucket in BUCKETS:
            owners = self.arrays[f'{bucket}_owner']
            i = bisect_right(owners, vi - 1)
            while i < len(owners) and owners[i] == vi:
                out.append((self.arrays[f'{bucket}_label'][i], bucket, i))
                i += 1
        return sorted(out)

    def text(self, name, i):
        a = self.ranges[name][0]
        offs = self.arrays[name + '_off']
        return self.mm[a + offs[i]:a + offs[i + 1]].decode('utf-8').rstrip('\n')

    def scan(self, name, needles, phrase=None):
        """[(doc index, has phrase)] for the docs of blob name containing every needle."""
        mm = self.mm
        a0, end = self.ranges[name]
        offs = self.arrays[name + '_off']
        encoded = [n.encode('utf-8') for n in needles]
        driver = max(encoded, key=len)
        others = [n for n in encoded if n is not driver]
        phrase_b = phrase.encode('utf-8') if phrase else None
        out, pos = [], a0
        while True:
            p = mm.find(driver, pos, end)
            if p < 0:
                break
            i = bisect_right(offs, p - a0) - 1
            a, b = a0 + offs[i], a0 + offs[i + 1]
            if all(mm.find(n, a, b) >= 0 for n in others):
                out.append((i, bool(phrase_b) and mm.find(phrase_b, a, b) >= 0))
            pos = b
        return out


_state = {'index': None, 'thread': None, 'error': None}
_guard = threading.Lock()


def _open_current():
    """The index object for the file on disk, reopened when the file has been replaced."""
    try:
        st = os.stat(INDEX_PATH)
    except OSError:
        return None
    current = _state['index']
    if current and current.identity == (st.st_ino, st.st_mtime_ns, st.st_size):
        return current
    try:
        current = Index(INDEX_PATH)
    except (OSError, ValueError, KeyError, struct.error):
        logger.exception('search index: file unreadable')
        return _state['index']
    _state['index'] = current
    _match_cache.clear()
    return current


def _refresh():
    """Build a new index file unless another worker has just done so (one builder at a time)."""
    from django.db import connection
    try:
        with open(LOCK_PATH, 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                try:
                    age = time.time() - os.path.getmtime(INDEX_PATH)
                except OSError:
                    age = None
                if age is None or age > INDEX_TTL:
                    build_index_file(INDEX_PATH)
                _state['error'] = None
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
    except Exception as exc:                           # keep serving the old file, if any
        logger.exception('search index: build failed')
        _state['error'] = str(exc)
    finally:
        connection.close()


def _start_refresh():
    with _guard:
        thread = _state['thread']
        if thread and thread.is_alive():
            return thread
        thread = threading.Thread(target=_refresh, name='rbt-search-index', daemon=True)
        _state['thread'] = thread
        thread.start()
        return thread


def get_index(wait=6.0):
    """The current index; None while the very first build is still running after `wait` s."""
    index = _open_current()
    if index is None:
        _start_refresh().join(wait)
        return _open_current()
    if time.time() - index.built > INDEX_TTL:
        _start_refresh()
    return index


def index_status():
    index = _state['index']
    thread = _state['thread']
    return {'ready': index is not None, 'building': bool(thread and thread.is_alive()),
            'error': _state['error'],
            'age_seconds': round(time.time() - index.built) if index else None}


# --------------------------------------------------------------------------------------------
# Searching
# --------------------------------------------------------------------------------------------

_match_cache = OrderedDict()
_MATCH_CACHE_SIZE = 32


def _matches(index, query):
    """({verse idx: [(bucket, field idx)]}, {phrase verse idxs}, {note idx: has phrase}),
    cached per index and query so paging and switching tabs cost nothing."""
    key = (index.identity, query.raw.casefold())
    hit = _match_cache.get(key)
    if hit is not None:
        _match_cache.move_to_end(key)
        return hit
    verses, phrase = {}, set()
    for bucket in BUCKETS:
        if query.scripts and bucket not in query.scripts:
            continue
        owners = index.arrays[f'{bucket}_owner']
        for i, has_phrase in index.scan(f'{bucket}_norm', query.needles, query.phrase):
            vi = owners[i]
            verses.setdefault(vi, []).append((bucket, i))
            if has_phrase:
                phrase.add(vi)
    notes = dict(index.scan('note_norm', query.needles, query.phrase))
    result = (verses, phrase, notes)
    _match_cache[key] = result
    if len(_match_cache) > _MATCH_CACHE_SIZE:
        _match_cache.popitem(last=False)
    return result


def search(index, raw, tab='verses', t='all', book=None, offset=0, limit=30):
    """The /api/find/ payload for one query."""
    started = time.perf_counter()
    query = Query(raw)
    book_i = BOOK_BY_SLUG.get(book) if book else None
    if book_i is None:
        book = None
    out = {'q': query.raw, 'go': parse_reference(query.raw), 'tab': tab, 't': t, 'book': book,
           'words': [], 'verses': {'total': 0, 'phrase_total': 0, 'items': []},
           'notes': {'total': 0, 'items': []}, 'books': [],
           'by_t': {'all': 0, 'ot': 0, 'nt': 0, 'apoc': 0}, 'query_ok': query.ok}
    for go in out['go']:
        if go['kind'] == 'verse':
            go['preview'] = verse_preview(index, go)
    # a bare reference ("john 3:16", "ps 23", "H1961") is a place to go, not words to find
    if not query.ok or (re.search(r'\d', query.raw) and out['go']):
        out['took_ms'] = round((time.perf_counter() - started) * 1000, 1)
        if out['go'] and _STRONGS.match(query.raw):
            out['words'] = find_words(index, query)
        return out
    if book_i is not None:
        def keep(bi):
            return bi == book_i
    elif t in ('ot', 'nt', 'apoc'):
        def keep(bi):
            return BOOKS[bi]['t'] == t
    else:
        def keep(bi):
            return True

    verses, phrase, notes = _matches(index, query)
    verse_book = index.arrays['verse_book']
    per_book = Counter(verse_book[vi] for vi in verses)
    for bi, n in per_book.items():
        out['by_t'][BOOKS[bi]['t']] += n
        out['by_t']['all'] += n
    ordered = sorted((vi for vi in verses if keep(verse_book[vi])),
                     key=lambda vi: (vi not in phrase, vi))
    out['verses']['total'] = len(ordered)
    out['verses']['phrase_total'] = sum(1 for vi in ordered if vi in phrase)
    out['books'] = [{'slug': BOOKS[bi]['slug'], 'name': BOOKS[bi]['name'], 't': BOOKS[bi]['t'],
                     'count': n} for bi, n in sorted(per_book.items())]

    note_book = index.arrays['note_book']
    note_hits = sorted((i for i in notes if keep(note_book[i])), key=lambda i: (not notes[i], i))
    out['notes']['total'] = len(note_hits)

    if tab == 'verses':
        ch, vs = index.arrays['verse_ch'], index.arrays['verse_vs']
        for vi in ordered[offset:offset + limit]:
            bi = verse_book[vi]
            book_meta = BOOKS[bi]
            fields = sorted(verses[vi], key=lambda f: index.arrays[f'{f[0]}_label'][f[1]])
            texts = []
            for bucket, i in fields[:3]:
                label = index.arrays[f'{bucket}_label'][i]
                texts.append({'label': FIELD_LABELS[label], 'script': bucket,
                              'html': highlight(index.text(f'{bucket}_disp', i), query, width=320)})
            out['verses']['items'].append({
                'ref': ref_label(bi, ch[vi], vs[vi]), 'book': book_meta['slug'],
                't': book_meta['t'], 'url': verse_url(bi, ch[vi], vs[vi]),
                'title': book_meta['title'] if book_meta['title'] != book_meta['name'] else '',
                'phrase': vi in phrase, 'texts': texts,
            })
    elif tab == 'notes':
        ch, vs = index.arrays['note_ch'], index.arrays['note_vs']
        for i in note_hits[offset:offset + limit]:
            bi = note_book[i]
            out['notes']['items'].append({
                'ref': ref_label(bi, ch[i], vs[i]), 'book': BOOKS[bi]['slug'], 't': BOOKS[bi]['t'],
                'url': verse_url(bi, ch[i], vs[i]),
                'html': highlight(index.text('note_disp', i), query, width=380),
            })

    out['words'] = find_words(index, query)
    out['took_ms'] = round((time.perf_counter() - started) * 1000, 1)
    return out


_PREVIEW_ORDER = [_F['Paraphrase'], _F['RBT'], _F['Literal'], _F['English'], _F['Scene']]


def verse_preview(index, go):
    """{label, text} of the verse a go-to card opens: the paraphrase where there is one."""
    m = re.match(r'^/([a-z0-9-]+)/(\d+)/(\d+)/$', go.get('url') or '')
    if not m or m.group(1) not in BOOK_BY_SLUG:
        return None
    vi = index.verse_index(BOOK_BY_SLUG[m.group(1)], int(m.group(2)), int(m.group(3)))
    if vi is None:
        return None
    fields = {label: (bucket, i) for label, bucket, i in index.verse_fields(vi)}
    for label in _PREVIEW_ORDER:
        if label in fields:
            bucket, i = fields[label]
            text = index.text(f'{bucket}_disp', i)
            if len(text) > 420:
                text = text[:420].rsplit(' ', 1)[0] + '…'
            return {'label': FIELD_LABELS[label], 'text': text}
    return None


def _word_hits(index, name, needle):
    """Word indexes whose blob entry contains needle."""
    return [i for i, _ in index.scan(name, [needle])]


def find_words(index, query, limit=8):
    """Hebrew and Greek words whose form, lemma, transliteration or RBT rendering matches."""
    langs, nums = index.arrays['word_lang'], index.arrays['word_num']
    m = _STRONGS.match(query.raw)
    if m:
        lang = 0 if m.group(1).lower() == 'h' else 1
        num = int(m.group(2))
        found = [i for i in range(len(nums)) if nums[i] == num and langs[i] == lang]
        return [json.loads(index.text('word_meta', i)) | _word_url(nums[i], langs[i]) | {'exact': True}
                for i in found]
    if query.phrase:
        core = query.phrase.strip()
    elif len(query.needles) == 1:
        core = query.needles[0].strip()
    else:
        return []
    if len(core) < 2:
        return []
    script = script_of(core)
    single = ' ' not in core
    best = {}

    def rank(ids, r, lang=None):
        for i in ids:
            if lang is not None and langs[i] != lang:
                continue
            if i not in best or best[i] > r:
                best[i] = r

    if script in ('hebrew', 'greek'):
        lang = 0 if script == 'hebrew' else 1
        rank(_word_hits(index, 'word_forms', f' {core} '), 0, lang)
        if len(core) >= 3:
            # Hebrew forms carry prefixes (ו, ה, ב...), so only the lemma may start with the query
            blob = 'word_lemma' if script == 'hebrew' else 'word_forms'
            rank(_word_hits(index, blob, f' {core}'), 1, lang)
    else:
        rank(_word_hits(index, 'word_tr', f' {core} '), 0)
        rank(_word_hits(index, 'word_rend', f'|{core}|'), 1)
        if single:
            rank(_word_hits(index, 'word_text', f' {core} '), 2)
            if len(core) >= 3:
                rank(_word_hits(index, 'word_tr', f' {core}'), 3)
    ordered = sorted(best, key=lambda i: (best[i], i))[:limit]
    # exact: the query is this word's form or transliteration, not only part of a rendering
    return [json.loads(index.text('word_meta', i)) | _word_url(nums[i], langs[i]) |
            {'exact': best[i] == 0 and (script in ('hebrew', 'greek') or single)} for i in ordered]


def _word_url(num, lang):
    language = 'hebrew' if lang == 0 else 'greek'
    letter = 'H' if lang == 0 else 'G'
    return {'strongs': f'{letter}{num}', 'url': f'/word/{language}/{num}/'}
