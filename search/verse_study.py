"""
The verse page's study layout (search/templates/verse.html): texts on the left, the words in the
middle, a word inspector on the right.

The helpers here reshape data the verse view already has:
  - split_signs(): pull the verse's pictures and videos out of its texts, so the texts stay
    readable in a narrow column and the signs get a section of their own.
  - paraphrase_passage(): the part of a chapter's published Reader's Paraphrase that holds
    one verse (the paraphrase is written per chapter, in paragraphs covering verse ranges).
  - hebrew_word_info() / greek_words(): the fields the word columns and the inspector show.
  - renderings(): how the RBT renders each Strong's number across the testament, for the
    inspector. Fetched by the page after it loads (one request per verse), never during the
    page render, because the reader is scraped continuously.
"""
import html as html_lib
import re
from collections import Counter

from bs4 import BeautifulSoup
from django.core.cache import cache

from search import paraphrase, paraphrase_translation
from search.db_utils import safe_cache_set
from search.word_occurrences import CACHE_SECONDS, has_page, strongs_verses

RENDERINGS_SHOWN = 6
RENDERINGS_MAX_NUMBERS = 60


# ---- Signs ---------------------------------------------------------------------------

def _media_src(container):
    for el in container.find_all(['img', 'video', 'source']):
        if el.find_parent(class_=['tooltip', 'tooltip2']):
            continue
        src = el.get('src')
        if src:
            return src
    return None


def split_signs(*texts):
    """
    ([texts without their image/video blocks], [image/video block HTML]) for a verse's texts.
    A sign stored in more than one text (the literal and the translation often both carry it)
    is listed once. Blocks inside a note (.tooltip) stay where they are.
    """
    signs, seen, cleaned = [], set(), []
    for text in texts:
        if not text:
            cleaned.append(text)
            continue
        soup = BeautifulSoup(text, 'html.parser')
        blocks = [b for b in soup.find_all(class_='tooltip-container')
                  if not b.find_parent(class_=['tooltip', 'tooltip2', 'tooltip-container'])]
        changed = False
        for block in blocks:
            src = _media_src(block)
            if not src:
                continue
            if src not in seen:
                seen.add(src)
                signs.append(str(block))
            # the <br> that put a full-width image on its own line would leave a blank line
            nxt = block.next_sibling
            while isinstance(nxt, str) and not nxt.strip():
                nxt = nxt.next_sibling
            if getattr(nxt, 'name', None) == 'br':
                nxt.decompose()
            block.decompose()
            changed = True
        cleaned.append(str(soup).strip() if changed else text)
    return cleaned, signs


# ---- Reader's Paraphrase ------------------------------------------------------------------

def paraphrase_passage(book, chapter, verse, language='en'):
    """
    {'html', 'verses', 'language'} for the paragraph(s) of the chapter's published paraphrase
    that cover `verse`, with the section heading in front of the first one; None when the
    chapter has no published paraphrase. 'verses' is the range label ('4–5') when a paragraph
    covers more than this verse. A translated paraphrase is used when one is current or stale;
    otherwise the English.
    """
    try:
        verse = int(verse)
    except (TypeError, ValueError):
        return None
    english = paraphrase.published_for(book, chapter)
    if not english:
        return None
    row, used = english, 'en'
    if language and language != 'en':
        translated, _how = paraphrase_translation.state(book, chapter, language, english)
        if translated and translated.html:
            row, used = translated, language

    soup = BeautifulSoup(row.html or '', 'html.parser')
    blocks = [b for b in soup.find_all(attrs={'data-v': True})
              if verse in paraphrase.verse_range(b.get('data-v', ''))
              and not b.find_parent(attrs={'data-v': True})]
    if not blocks:
        return None

    parts, ranges = [], []
    for i, block in enumerate(blocks):
        if i == 0:
            heading = block.find_previous_sibling()
            if heading is not None and heading.name == 'h5':
                parts.append(f'<h5 class="vs-pp-head">{heading.decode_contents()}</h5>')
        for junk in block.select('.pp-anchor, .pp-cue, template, .pp-media-store'):
            junk.decompose()
        ranges.extend(paraphrase.verse_range(block.get('data-v', '')))
        del block['data-v']
        parts.append(str(block))
    covered = sorted(set(ranges))
    label = ''
    if covered and covered != [verse]:
        label = f'{covered[0]}–{covered[-1]}' if len(covered) > 1 else str(covered[0])
    return {'html': '\n'.join(parts), 'verses': label, 'language': used}


# ---- Compare ---------------------------------------------------------------------------------

_COLUMN_LABELS = {
    'Julia Smith Literal 1876 Translation:': 'Julia Smith Literal 1876',
    'LITV Translation:': 'LITV',
    'Brenton Septuagint Translation:': 'Brenton Septuagint',
}


def short_column_labels(*columns):
    """The Compare blocks with their short headings, in the order given."""
    result = []
    for html in columns:
        for long_label, short_label in _COLUMN_LABELS.items():
            html = html.replace(f'<strong>{long_label}</strong>', f'<strong>{short_label}</strong>') if html else html
        result.append(html)
    return result


# ---- Words ----------------------------------------------------------------------------------

_MORPH_ABBR = {
    'Verb': 'V', 'Noun': 'N', 'Adjective': 'Adj', 'Pronoun': 'Pron', 'common': '', 'active': '',
    'person': '', 'Qal': 'Qal', 'Piel': 'Piel', 'Pual': 'Pual', 'Niphal': 'Niph', 'Hiphil': 'Hiph',
    'Hophal': 'Hoph', 'Hithpael': 'Hith', 'perfect': 'Perf', 'imperfect': 'Impf', 'sequential': 'Seq',
    'participle': 'Ptc', 'passive': 'Pass', 'infinitive': 'Inf', 'imperative': 'Impv', 'jussive': 'Juss',
    'cohortative': 'Coh', 'construct': 'cst', 'absolute': 'abs', 'first': '1', 'second': '2', 'third': '3',
    'masculine': 'm', 'feminine': 'f', 'both': 'c', 'singular': 's', 'plural': 'p', 'dual': 'd',
}
_PGN = re.compile(r'^[123mfcspd]+$')


def short_morph(morph):
    """'Conjunction, Noun common masculine plural construct' -> 'Conj + N mp cst'."""
    out = []
    for seg in (morph or '').split(','):
        seg = seg.strip()
        if not seg:
            continue
        if seg.startswith('Conjunction'):
            out.append('Conj')
        elif seg.startswith('Particle definite article'):
            out.append('Art')
        elif seg.startswith('Prep-'):
            out.append('Prep-' + seg.split('-', 1)[1].split()[0].lower())   # Prep-M: the מ prefix
        elif seg.startswith('Prep'):
            out.append('Prep')
        elif seg.startswith('Suffix directional'):
            out.append('Sfx dir')
        elif seg.startswith('Suffix'):
            out.append('Sfx ' + ''.join(_MORPH_ABBR.get(w, '') for w in seg.split()[1:] if _PGN.match(_MORPH_ABBR.get(w, '') or '-')))
        else:
            words = []
            for w in seg.split():
                a = _MORPH_ABBR.get(w, w)
                if not a:
                    continue
                if _PGN.match(a) and words and _PGN.match(words[-1]):
                    words[-1] += a
                else:
                    words.append(a)
            out.append(' '.join(words))
    return ' + '.join(x.strip() for x in out if x.strip())


def _gender(text):
    text = text or ''
    if 'feminine' in text.lower():
        return 'f'
    if 'masculine' in text.lower():
        return 'm'
    return ''


_OWN_GENDER = re.compile(r'^(?:Noun|Verb|Adjective|Pronoun)\b')


def word_gender(morph):
    """
    The gender of the word itself, not of a pronoun on its end: אצבעתיך 'the fingers of yourself'
    is feminine though its suffix is 2ms. Nouns and verbs of common gender get none. Only words
    with no gender to have (prepositions, את, particles) take their pronoun's.
    """
    stem, _, suffix = (morph or '').partition('Suffix')
    stem = [s.strip() for s in stem.split(',') if s.strip()]
    last = stem[-1] if stem else ''
    return _gender(last if _OWN_GENDER.match(last) else last + ' ' + suffix)


_OCC = re.compile(r'<a[^>]*class="nt-occ"[^>]*href="/word/hebrew/(\d+)/"[^>]*>(.*?)</a>', re.S)
_OCC_N = re.compile(r'class="nt-occ-n">([^<]*)<')
_OCC_W = re.compile(r'width:\s*(\d+)%')
_HEADWORD = re.compile(r'class="strongs-headword">([^<]*)<')
_XLIT = re.compile(r'class="strong-xlit">([^<]*)<')
_TAG = re.compile(r'<[^>]+>')


def morph_info(morph):
    """{'morph_text', 'short_morph', 'gender'} for one OT word's stored parse."""
    # the stored parse carries colour spans for gender (<span style="color:#FF1493;">Verb ...</span>)
    morph = ' '.join(html_lib.unescape(_TAG.sub(' ', morph or '')).split())
    morph = re.sub(r'\s+,', ',', morph)
    return {'morph_text': morph, 'short_morph': short_morph(morph), 'gender': word_gender(morph)}


def hebrew_word_info(card, main=None):
    """
    Strong's number, occurrence count, lemma, transliteration and gender for one OT card.
    Regular expressions over the stored HTML, not a parser: a verse's cards carry ~200KB of
    lexicon popups, and parsing them on every request (the reader is scraped continuously)
    took 0.2-0.35s of CPU per verse and saturated the workers.
    """
    strongs = card.get('strongs') or ''
    number = count = width = ''
    occ = _OCC.search(strongs)
    if occ:
        number = occ.group(1)
        n = _OCC_N.search(occ.group(2))
        w = _OCC_W.search(occ.group(2))
        count = html_lib.unescape(n.group(1)).strip() if n else ''
        width = w.group(1) if w else ''
    # Strong's entries follow the word's parts. `main` is the stem's entry when word_parts()
    # found it; otherwise the last entry, which is right unless a suffix follows the stem.
    heads = _HEADWORD.findall(strongs)
    xlits = _XLIT.findall(strongs)
    pick = main if main is not None and main < len(heads) and len(heads) == len(xlits) else -1
    lemma = html_lib.unescape(heads[pick]).strip() if heads else ''
    xlit = html_lib.unescape(xlits[pick]).strip() if xlits else ''
    return {
        'number': number, 'count': count, 'bar': width, 'lemma': lemma, 'xlit': xlit,
        **morph_info(card.get('morph')),
    }


# ---- Word explosion ----------------------------------------------------------------------------
# hebrewdata stores each word in up to six parts (heb1..heb6, reading order) and one Strong's
# segment per part ('H9002=ו=and/H8104=שָׁמַר=to keep_§2_guard/H9034=Os3f=her/H9016=׃=verseEnd').
# Numbers from H9001 up are the morphemes: prefixes, suffixes and punctuation. Where the RBT
# reads a stem as more than one root (אלה = oath / mighty one / these) the stem's part carries
# several lexical segments, so parts are matched from both ends and the stem takes the rest.

_PREFIX_ROLES = {
    9001: 'Sequential ו', 9002: 'Conjunction', 9003: 'Preposition', 9004: 'Preposition',
    9005: 'Preposition', 9006: 'Preposition', 9007: 'Relative', 9008: 'Question marker',
    9009: 'Article',
}
_SUFFIX_ROLES = {
    9010: 'Emphatic א (Aramaic “the”)', 9011: 'Direction ה', 9012: 'Paragogic ה', 9013: 'Paragogic נ',
}
_MARKS = range(9014, 9020)       # maqaf, paseq, sof pasuq, petucha, setuma, inverted nun
_PRONOUN_KINDS = {'P': 'Possessive suffix', 'O': 'Object suffix', 'S': 'Subject suffix'}
_PERSON = {'1': '1st', '2': '2nd', '3': '3rd'}
_GENDER = {'m': 'masculine', 'f': 'feminine', 'c': 'common'}
_MARK_TEXT = re.compile(r'^[\s\u05be\u05c0\u05c3\u05c6\u05e4\u05e1]*$')   # ־ ׀ ׃ ׆ פ ס alone
_GLOSS_FIX = {9001: 'and', 9008: 'is it…?', 9011: 'toward', 9012: '', 9013: ''}


def _segment(text):
    """'H1004b«H1005=בַּ֫יִת=house_§1_home|temple' -> (1004, 'H1004b', 'בַּ֫יִת', 'house', 'home / temple')."""
    bits = text.split('=')
    code = bits[0].split('«')[0].strip()
    m = re.match(r'H0*(\d+)', code)
    if not m:
        return None
    number = int(m.group(1))
    lemma = bits[1].strip() if len(bits) > 1 else ''
    gloss = '='.join(bits[2:]).strip() if len(bits) > 2 else ''
    main, _, sense = gloss.partition('_§')
    sense = re.sub(r'^\d*_?', '', sense.split('@')[0]).replace('_', ' ').replace('|', ' / ').strip()
    main = main.replace('_', ' ').strip()
    if sense.lower() == main.lower():
        sense = ''
    return number, code, lemma, main, sense


def _kind(number):
    if number in _MARKS:
        return 'mark'
    if number in _PREFIX_ROLES:
        return 'prefix'
    if 9010 <= number < 9100:
        return 'suffix'
    return 'stem'


def _pronoun(lemma):
    """'Os3f' -> 'Object suffix · 3rd feminine singular'."""
    m = re.match(r'^([POS])([sp])([123])([mfc])$', lemma or '')
    if not m:
        return 'Suffix', ''
    kind, num, person, gender = m.groups()
    pgn = f"{_PERSON[person]} {_GENDER[gender]} {'singular' if num == 's' else 'plural'}"
    return _PRONOUN_KINDS[kind], pgn


def part_rows(word_ids):
    """
    {hebrewdata id: {'parts', 'strongs_raw', 'morphology_raw'}} for word_parts(). One primary-key
    query per verse page. The parts are read here rather than carried on the interlinear cards so
    that the cached cards (INTERLINEAR_CACHE_VERSION) stay valid.
    """
    ids = [int(i) for i in word_ids if str(i or '').isdigit()]
    if not ids:
        return {}
    from django.db import connection
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, heb1, heb2, heb3, heb4, heb5, heb6, heb1_n, heb2_n, heb3_n, heb4_n, heb5_n, heb6_n, "
                "strongs, morphology FROM old_testament.hebrewdata WHERE id = ANY(%s)", [ids])
            rows = cursor.fetchall()
    except Exception:
        return {}
    return {
        row[0]: {
            'parts': [(row[k] or '', row[k + 6] or '') for k in range(1, 7) if (row[k] or '').strip()],
            'strongs_raw': row[13] or '',
            'morphology_raw': row[14] or '',
        }
        for row in rows
    }


def stem_entry(parts):
    """Index of the stem's Strong's popup entry among a word's parts, or None."""
    for part in parts or ():
        if part['kind'] == 'stem' and part['roots']:
            return part['roots'][0]['lex']
    return None


def word_parts(card):
    """
    The word's parts for the exploded view, in reading order (a one-piece word is one stem part;
    [] when the word has no parts or Strong's data).
    Each part: heb (pointed), plain, kind (prefix / stem / suffix), role, pgn, gloss, morph,
    gender, lex (index of its Strong's popup entry) and, for the stem,
    roots [{number, code, lemma, gloss, sense, lex, link}].
    """
    # punctuation (maqaf, sof pasuq, paragraph marks) is left out before parts and segments are
    # matched; a maqaf part does not always have a segment of its own
    parts = [p for p in (card.get('parts') or []) if (p[0] or '').strip() and not _MARK_TEXT.match(p[0])]
    # Each segment also gets the index of its entry in the Strong's popup, which has one entry
    # per H-number token outside H9014-H9018 (translator.build_strongs_popup), so the inspector
    # can jump from a part to its lexicon entry.
    segments, lex = [], 0
    for raw in (card.get('strongs_raw') or '').split('/'):
        seg = _segment(raw)
        if seg and _kind(seg[0]) != 'mark':
            segments.append(seg + (lex,))
        for token in re.split(r'[=«|]', raw):
            digits = re.sub(r'\D', '', token) if token.strip().startswith('H') else ''
            if digits and not 9014 <= int(digits) <= 9018:
                lex += 1
    if not parts or not segments:
        return []

    # match prefixes from the front and suffixes from the back; the stem takes the middle
    front = 0
    while front < len(segments) and front < len(parts) - 1 and _kind(segments[front][0]) == 'prefix':
        front += 1
    back = 0
    while (back < len(segments) - front and back < len(parts) - front - 1
           and _kind(segments[-1 - back][0]) == 'suffix'):
        back += 1
    middle_parts = parts[front:len(parts) - back]
    middle_segs = segments[front:len(segments) - back]
    groups = [[s] for s in segments[:front]]
    if len(middle_parts) == len(middle_segs):
        groups += [[s] for s in middle_segs]
    else:
        groups += [middle_segs] + [[] for _ in middle_parts[1:]]
    groups += [[s] for s in segments[len(segments) - back:]]
    groups += [[] for _ in range(len(parts) - len(groups))]

    out = []
    for (heb, plain), segs in zip(parts, groups):
        number = segs[0][0] if segs else None
        kind = _kind(number) if number is not None else 'stem'
        part = {'heb': heb, 'plain': plain or heb, 'kind': kind, 'role': '', 'pgn': '',
                'gloss': '', 'morph': '', 'gender': '', 'number': number or '', 'roots': [],
                'lex': segs[0][5] if segs else None}
        if kind == 'prefix':
            part['role'] = _PREFIX_ROLES[number]
            part['gloss'] = _GLOSS_FIX.get(number, segs[0][3])
        elif kind == 'suffix' and number >= 9020:
            part['role'], part['pgn'] = _pronoun(segs[0][2])
            part['gloss'] = segs[0][3]
            part['gender'] = {'m': 'm', 'f': 'f'}.get((segs[0][2] or ' ')[-1], '')
        elif kind == 'suffix':
            part['role'] = _SUFFIX_ROLES.get(number, 'Suffix')
            part['gloss'] = _GLOSS_FIX.get(number, segs[0][3])
        else:
            part['role'] = 'Stem' if len(segs) < 2 else f'Stem · read as {len(segs)} roots'
            for n, code, lemma, gloss, sense, lex_index in segs:
                part['roots'].append({
                    'number': n, 'code': f'H{n}', 'lemma': lemma, 'gloss': gloss, 'sense': sense,
                    'lex': lex_index,
                    'link': f'/word/hebrew/{n}/' if has_page(code, 'hebrew') else '',
                })
            part['gloss'] = ' / '.join(r['gloss'] for r in part['roots'] if r['gloss'])
        out.append(part)

    # the parse ('Conjunction, Preposition, Verb Qal infinitive construct, Suffix pronominal ...')
    # has one segment per part, marks excluded; skip it rather than guess when the counts differ
    morph = [' '.join(m.split()) for m in (card.get('morphology_raw') or '').split(',') if m.strip()]
    if len(morph) == len(out):
        for part, m in zip(out, morph):
            part['morph'] = m
            if part['kind'] == 'stem':
                part['gender'] = _gender(m)
    return out


def lexical_gloss(parts):
    """
    The stem's Strong's meaning, for words the RBT has not glossed yet. Words without a stem
    (בּוֹ, וְלָהֶם: prepositions carrying a pronoun) read as their pieces: 'in him', 'and to them'.
    """
    for part in parts or ():
        if part['kind'] == 'stem' and part['gloss']:
            return part['gloss']
    return ' '.join(part['gloss'] for part in parts or () if part['gloss'] and part['gloss'] != 'is it…?')


def greek_words(interlinear_html):
    """The NT interlinear column (chapter_views_part1.greek_word_cell tables) as word dicts."""
    soup = BeautifulSoup(interlinear_html or '', 'html.parser')
    words = []
    for table in soup.select('table.tablefloat'):
        td = table.select_one('td.interlinear')
        if td is None:
            continue
        eng = td.select_one('.eng')
        morph = td.select_one('.morph')
        number = re.sub(r'\D', '', (eng.get('data-strongs') if eng else '') or '')
        occ = td.select_one('a.nt-occ')
        bar = occ.select_one('.nt-occ-bar span') if occ else None
        m = re.search(r'width:\s*(\d+)%', (bar.get('style') or '') if bar else '')
        logeion = td.select_one('.strongsnt2 a[href*="logeion"]')
        perseus = td.select_one('a[href*="perseus"]')
        tag = td.select_one('.nt-variant-tag')
        classes = [c for c in table.get('class', []) if c.startswith('nt-variant')]
        morph_desc = morph.get('title', '') if morph else ''
        words.append({
            'greek': (td.select_one('.greek').get_text(strip=True) if td.select_one('.greek') else ''),
            'translit': (td.select_one('.translit').get_text(strip=True) if td.select_one('.translit') else ''),
            'english': eng.decode_contents() if eng else '',
            'morph': morph.get_text(strip=True) if morph else '',
            'morph_desc': morph_desc,
            'morph_parts': [p.strip() for p in morph_desc.split(' - ') if p.strip()],
            'gender': _gender(morph_desc),
            'number': number,
            'count': occ.select_one('.nt-occ-n').get_text(strip=True) if occ and occ.select_one('.nt-occ-n') else '',
            'bar': m.group(1) if m else '',
            'lemma': logeion.get('title', '') if logeion else '',
            'logeion': logeion.get('href', '') if logeion else '',
            'perseus': perseus.get('href', '') if perseus else '',
            'variant_tag': tag.get_text(strip=True) if tag else '',
            'variant_title': tag.get('title', '') if tag else '',
            'variant_class': ' '.join(classes),
            'note': table.get('title', ''),
        })
    return words


# ---- Renderings -------------------------------------------------------------------------------

def _renderings_one(number, language):
    key = f'{language}_renderings_v1_{number}'
    hit = cache.get(key)
    if hit is not None:
        return hit
    counts = Counter()
    verses = strongs_verses(number, language)
    for entry in verses:
        for gloss in entry['glosses']:
            gloss = ' '.join(gloss.split())
            if gloss:
                counts[gloss.lower()] += 1
    result = {'verses': len(verses), 'forms': len(counts),
              'rows': [[g, n] for g, n in counts.most_common(RENDERINGS_SHOWN)]}
    safe_cache_set(key, result, CACHE_SECONDS)
    return result


def renderings(numbers, language):
    """{number: {'verses', 'forms', 'rows': [[gloss, verses], ...]}} for up to 60 numbers."""
    out = {}
    for raw in list(dict.fromkeys(numbers))[:RENDERINGS_MAX_NUMBERS]:
        m = re.search(r'\d+', str(raw))
        if not m:
            continue
        number = str(int(m.group(0)))
        if has_page(number, language):
            out[number] = _renderings_one(number, language)
    return out
