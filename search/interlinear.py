"""The New Testament chapter interlinear: /interlinear/titus/2/ (search/views/interlinear_views.py).

Each word of a chapter as the verse pages show it: the Greek text the RBT translates (Westcott-Hort), with the readings of
other editions beside it (search/greek_variants.py), the RBT's gloss, and the parsing. The verse pages read one verse at a
time and look their gloss table up for every word; a chapter has up to 1,240 words, so everything here is read once:

  chapter(book, number) -> {'verses': [...], 'lexicon': {...}, 'parses': {...}}   three queries, cached by what they return

Punctuation comes from the Greek verse text (new_testament.nt.versetext): the word table has none.
"""
import difflib
import hashlib
import json
import re
import unicodedata
from functools import lru_cache
from html import escape

from search.db_utils import execute_query
from search.greek_headwords import _table, plain_word
from search.greek_variants import DOUBLE_BRACKET_NOTE, _key, splice_rbt_words, verse_variants

# name -> (abbreviation in the tables, slug, chapters), in the order of the canon
BOOKS = {name: (abbrev, slug, chapters) for name, abbrev, slug, chapters in (
    ('Matthew', 'Mat', 'matthew', 28), ('Mark', 'Mar', 'mark', 16), ('Luke', 'Luk', 'luke', 24), ('John', 'Joh', 'john', 21),
    ('Acts', 'Act', 'acts', 28), ('Romans', 'Rom', 'romans', 16), ('1 Corinthians', '1Co', '1-corinthians', 16),
    ('2 Corinthians', '2Co', '2-corinthians', 13), ('Galatians', 'Gal', 'galatians', 6), ('Ephesians', 'Eph', 'ephesians', 6),
    ('Philippians', 'Php', 'philippians', 4), ('Colossians', 'Col', 'colossians', 4), ('1 Thessalonians', '1Th', '1-thessalonians', 5),
    ('2 Thessalonians', '2Th', '2-thessalonians', 3), ('1 Timothy', '1Ti', '1-timothy', 6), ('2 Timothy', '2Ti', '2-timothy', 4),
    ('Titus', 'Tit', 'titus', 3), ('Philemon', 'Phm', 'philemon', 1), ('Hebrews', 'Heb', 'hebrews', 13), ('James', 'Jam', 'james', 5),
    ('1 Peter', '1Pe', '1-peter', 5), ('2 Peter', '2Pe', '2-peter', 3), ('1 John', '1Jo', '1-john', 5), ('2 John', '2Jo', '2-john', 1),
    ('3 John', '3Jo', '3-john', 1), ('Jude', 'Jud', 'jude', 1), ('Revelation', 'Rev', 'revelation', 22))}
STRONGS_MAX = 5624           # Strong's own numbers; the few above it (ἕλιγμα 9993) have no lexicon page


def by_slug(slug):
    """'1-peter' -> '1 Peter', or None."""
    return next((name for name, (_a, s, _c) in BOOKS.items() if s == slug), None)


def href(book, number):
    """The address of a chapter's interlinear, for the links on the chapter and verse pages; '' outside the New Testament."""
    _abbrev, slug, chapters = BOOKS.get(str(book), ('', '', 0))
    return f'/interlinear/{slug}/{number}/' if str(number).isdigit() and 1 <= int(number) <= chapters else ''


# ---- The RBT's text of a verse ------------------------------------------------------------------

_DROP_TAGS = {'img', 'video', 'iframe', 'script', 'style'}
_DROP_CLASSES = {'tooltip-container', 'tooltip', 'tooltip2', 'touch-indicator'}


def split_translation(html):
    """(text without its headings and signs, [headings]) of a verse's stored RBT text."""
    html = (html or '').replace('href="?footnote=', 'href="/?footnote=')
    if not html.strip():
        return '', []
    if '<h5' not in html and 'tooltip' not in html and '<img' not in html and '<video' not in html:
        return html.strip(), []
    from bs4 import BeautifulSoup
    body = BeautifulSoup(html, 'html.parser')
    for el in body.find_all(lambda t: t.name in _DROP_TAGS or _DROP_CLASSES.intersection(t.get('class') or ())):
        if not el.decomposed:
            el.decompose()
    headings = []
    for el in body.find_all('h5'):
        if el.get_text(strip=True):
            headings.append(el.decode_contents().strip())
        el.decompose()
    text = body.decode_contents().strip()
    return ('' if not body.get_text(strip=True) else text), headings


# ---- Punctuation --------------------------------------------------------------------------------

_TAIL = re.compile(r'[\]\)]*([,.;·:\u0387\u037e—–!?]+)[\]\)]*$')


def punctuation(words, verse_text):
    """The mark that follows each word in the verse's Greek text ('' for most), one per word of `words`."""
    out = [''] * len(words)
    tokens = []
    for raw in (verse_text or '').split():
        if _key(raw):
            m = _TAIL.search(unicodedata.normalize('NFC', raw))
            tokens.append((_key(raw), m.group(1) if m else ''))
        elif tokens and raw.strip('[]') in ('—', '–'):            # a dash standing by itself
            tokens[-1] = (tokens[-1][0], tokens[-1][1] + ' ' + raw.strip('[]'))
    if not any(mark for _, mark in tokens):
        return out
    a, b = [_key(w) for w in words], [k for k, _ in tokens]
    if a == b:
        return [mark for _, mark in tokens]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == 'equal' or (tag == 'replace' and i2 - i1 == j2 - j1):
            for i, j in zip(range(i1, i2), range(j1, j2)):
                out[i] = tokens[j][1]
        elif tag == 'replace':                                    # one word printed as two: the mark goes on the last
            out[i2 - 1] = tokens[j2 - 1][1]
    return out


# ---- Words ---------------------------------------------------------------------------------------

def number_of(strongs):
    m = re.search(r'\d+', str(strongs or ''))
    return str(int(m.group(0))) if m else ''


def _clean_gloss(english):
    return ' '.join((english or '').replace('\xa0', ' ').split())


@lru_cache(maxsize=1)
def _headwords():
    from lexicon.greek import LEMMAS
    return {**_table()[0], **LEMMAS}


@lru_cache(maxsize=6000)
def _sound(lemma):
    from lexicon.greek import transliterate
    return transliterate(lemma)


def _gender(parse):
    return 'f' if 'Feminine' in parse else 'm' if 'Masculine' in parse else ''


def _verse_words(ref, rows, mapping, text):
    """One verse's words in reading order: [{greek, mark, sound, gloss, number, code, parse, gender, kind, edition, note}]."""
    from translate.translator import resolve_interlinear_gloss
    words = [{'seq': token.rsplit('-', 1)[-1], 'token': token, 'strongs': strongs, 'lemma': lemma, 'translit': translit,
              'english': english, 'morph': morph, 'morph_desc': desc}
             for token, strongs, translit, lemma, english, morph, desc in rows]
    column = splice_rbt_words(words, verse_variants(ref)) if words else []
    out = []
    for w in column:
        parse = (w['morph_desc'] or '').strip()
        out.append({
            'greek': plain_word(w['lemma']), 'sound': (w['translit'] or '').strip(), 'number': number_of(w['strongs']),
            'gloss': _clean_gloss(resolve_interlinear_gloss(mapping, w['strongs'], w['lemma'], w['english'], w.get('token'))),
            'code': (w['morph'] or '').strip(), 'parse': parse, 'gender': _gender(parse), 'kind': w['kind'],
            'edition': w['edition'] or '', 'note': w['note'] or '', 'na27': bool(w.get('na27')), 'mark': ''})
    read = [w for w in out if w['kind'] != 'variant']
    for w, mark in zip(read, punctuation([w['greek'] for w in read], text)):
        w['mark'] = mark
    return out


def _fetch(abbrev, number):
    rows = execute_query("""SELECT verse, strongs, translit, lemma, english, morph, morph_desc FROM rbt_greek.strongs_greek
                             WHERE verse LIKE %s ORDER BY id""", (f'{abbrev}.{number}.%',), fetch='all') or []
    texts = execute_query('SELECT startverse, versetext, rbt FROM new_testament.nt WHERE book = %s AND chapter = %s '
                          'ORDER BY startverse', (abbrev, number), fetch='all') or []
    return rows, texts


def _build(abbrev, number, rows, texts):
    from search.word_occurrences import strongs_counts
    from translate.translator import load_json
    mapping = load_json()
    text_of = {int(v): (greek or '', rbt or '') for v, greek, rbt in texts}
    rows_of = {}
    for row in rows:
        rows_of.setdefault(int(row[0].split('.')[2].split('-')[0]), []).append(row)
    counts, heads = strongs_counts('greek'), _headwords()
    verses, lexicon, parses = [], {}, {}
    for v in sorted(set(rows_of) | set(text_of)):
        greek, rbt = text_of.get(v, ('', ''))
        ref = f'{abbrev}.{number}.{v}'
        words = _verse_words(ref, rows_of.get(v, []), mapping, greek)
        text, headings = split_translation(rbt)
        for w in words:
            n = w['number']
            if w['code']:
                parses.setdefault(w['code'], w['parse'])
            if n and n not in lexicon:
                lemma = heads.get(n) or ''
                page = bool(lemma and counts.get(n) and int(n) <= STRONGS_MAX)
                lexicon[n] = [lemma or w['greek'], _sound(lemma) if lemma else w['sound'], counts.get(n, 0), int(page)]
        notes = (verse_variants(ref) or {}).get('notes') or []
        verses.append({'n': v, 'words': words, 'rbt': text, 'headings': headings, 'notes': notes,
                       'doubted': DOUBLE_BRACKET_NOTE in notes})
    return {'verses': verses, 'lexicon': lexicon, 'parses': parses}


_RECENT = {}
_RECENT_MAX = 4                # about a megabyte each; one is rebuilt in some 60 ms


def chapter(book, number):
    """The chapter's words and texts, or None when there is no such chapter. Built again only when a word, a gloss or the
    translation has changed, so an edit shows at once: what the queries return is the key of the copy this process keeps."""
    from search.models import InterlinearConfig
    if book not in BOOKS or not 1 <= int(number) <= BOOKS[book][2]:
        return None
    abbrev = BOOKS[book][0]
    rows, texts = _fetch(abbrev, int(number))
    if not rows:
        return None
    stamp = InterlinearConfig.objects.order_by('-updated_at').values_list('updated_at', flat=True).first()
    key = hashlib.md5(repr((rows, texts, stamp)).encode()).hexdigest()
    spot = (abbrev, int(number))
    found = _RECENT.get(spot)
    if not found or found[0] != key:
        found = (key, _build(abbrev, int(number), rows, texts))
        _RECENT.pop(spot, None)
        _RECENT[spot] = found
        while len(_RECENT) > _RECENT_MAX:
            _RECENT.pop(next(iter(_RECENT)), None)
    return found[1]


# ---- HTML ----------------------------------------------------------------------------------------

def word_html(w, ref, lexicon):
    """One word as a link to its lexicon page: <a class="w …"><span class="g">…</span><span class="t">…<span class="e">…</a>.
    The page's script adds the other lines (dictionary form, parsing, number) from the chapter's tables when they are asked for."""
    n = w['number']
    entry = lexicon.get(n) or ['', '', 0, 0]
    classes = ['w']
    if w['gender']:
        classes.append('is-' + w['gender'])
    if w['kind'] == 'variant':
        classes.append('is-other')
    elif w['kind'] == 'rbt' or w['na27']:
        classes.append('is-added')
    href = f' href="/lexicon/greek/g{n}/"' if entry[3] else ' tabindex="0" role="button"'
    extra = ''
    if w['note']:
        extra += f' title="{escape(w["note"])}"'
    if w['edition']:
        extra += f' data-ed="{escape(w["edition"])}"'
    mark = f'<span class="p">{escape(w["mark"])}</span>' if w['mark'] else ''
    return (f'<a class="{" ".join(classes)}" id="{ref}"{href} data-n="{n}" data-c="{escape(w["code"])}"{extra}>'
            f'<span class="g" lang="grc">{escape(w["greek"])}{mark}</span>'
            f'<span class="t">{escape(w["sound"])}</span><span class="e">{escape(w["gloss"]) or "&nbsp;"}</span></a>')


def words_html(verse, lexicon):
    return '\n'.join(word_html(w, f'v{verse["n"]}w{i}', lexicon) for i, w in enumerate(verse['words'], start=1))


def page_json(data):
    return json.dumps({'lexicon': data['lexicon'], 'parses': data['parses']}, ensure_ascii=False,
                      separators=(',', ':')).replace('<', '\\u003c')
