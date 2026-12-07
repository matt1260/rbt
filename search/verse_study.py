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


_OCC = re.compile(r'<a[^>]*class="nt-occ"[^>]*href="/word/hebrew/(\d+)/"[^>]*>(.*?)</a>', re.S)
_OCC_N = re.compile(r'class="nt-occ-n">([^<]*)<')
_OCC_W = re.compile(r'width:\s*(\d+)%')
_HEADWORD = re.compile(r'class="strongs-headword">([^<]*)<')
_XLIT = re.compile(r'class="strong-xlit">([^<]*)<')
_TAG = re.compile(r'<[^>]+>')


def hebrew_word_info(card):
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
    # Strong's entries come prefixes first, the word itself last
    heads = _HEADWORD.findall(strongs)
    xlits = _XLIT.findall(strongs)
    lemma = html_lib.unescape(heads[-1]).strip() if heads else ''
    xlit = html_lib.unescape(xlits[-1]).strip() if xlits else ''
    # the stored parse carries colour spans for gender (<span style="color:#FF1493;">Verb ...</span>)
    morph = ' '.join(html_lib.unescape(_TAG.sub(' ', card.get('morph') or '')).split())
    morph = re.sub(r'\s+,', ',', morph)
    last = morph.split(',')[-1] if morph else ''
    return {
        'number': number, 'count': count, 'bar': width, 'lemma': lemma, 'xlit': xlit,
        'morph_text': morph, 'short_morph': short_morph(morph), 'gender': _gender(last),
    }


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
