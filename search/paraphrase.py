"""
AI chapter paraphrases: the "Paraphrase" reader view on chapter pages (NT, Genesis and the
rest of the OT).

Staff generate a whole chapter as flowing, readable English with one or more models at
once (translate/paraphrase_api.py, driven by the Paraphrase Studio in chapter-editor/),
compare the results and publish one. Every generation is kept in ChapterParaphrase.

Pipeline for one generation:
  1. prepare_source(): the chapter's stored RBT verse HTML (chapter_verses()) is
     reduced to text plus the color/hayah spans worth keeping. Images, videos and
     tooltip blocks are pulled out as numbered media items with their captions; notes
     that quote verses are sent whole so those verses are paraphrased too.
  2. build_system_prompt(): the editable preset (style + word guidance + the shared
     translation glossary) followed by OUTPUT_RULES, which the page depends on and
     staff can't edit.
  3. The model runs in a background thread (a chapter takes minutes; gunicorn times
     requests out at 60s). The row's status moves pending -> running -> done/failed.
  4. finalize_output(): sanitise to an allowlist, turn each <rbt-media n=".."> marker into
     a small inline image cue (a round thumbnail at the end of the sentence; clicking it
     opens the image and its notes in a modal, static/reader-paraphrase.js), keep the
     original media HTML in inert <template>s (so a model can never alter an image URL and
     nothing loads until opened), add cues for media the model skipped, add #vN anchors,
     and list verses no data-v range covers. Verses quoted in notes are swapped for their
     paraphrases only where the model copied the passage exactly (apply_note_edits).
"""
import hashlib
import html as html_lib
import json
import logging
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, replace as replace_dataclass
from datetime import timedelta

import nh3
from bs4 import BeautifulSoup
from django.core.cache import cache
from django.db import close_old_connections, transaction
from django.utils import timezone

from search.db_utils import execute_query
from search.models import ChapterParaphrase, ParaphrasePrompt, PromptGlossaryTerm
from translate.translator import book_abbreviations, new_testament_books, old_testament_books

logger = logging.getLogger(__name__)

# One model call may run this long before it's abandoned.
REQUEST_TIMEOUT_SECONDS = 600
# Rows still pending/running after this long were interrupted (e.g. a worker restart).
STALE_AFTER_SECONDS = REQUEST_TIMEOUT_SECONDS + 300
MAX_MODELS_PER_BATCH = 8

DEFAULT_GEMINI_MODELS = ['gemini-3.8-flash', 'gemini-3.1-pro-preview', 'gemini-3.6-flash', 'gemini-3.5-flash-lite']

DEFAULT_PROMPT_NAME = 'Default'
DEFAULT_INSTRUCTIONS = """
You are writing the Reader's Paraphrase of one chapter of the RBT (Real Bible Translation): a smooth, highly readable English page that a modern reader can read straight through, while staying faithful to the RBT's meaning and its distinctive vocabulary.

- Combine verses into natural paragraphs. Never present one verse per line.
- Smooth awkward literal word order and phrasing into fluent contemporary English.
- Keep the RBT's distinctive renderings of names and key terms (for example "the Logos Ratio") rather than replacing them with traditional wording.
- Where the source gives a name with its original, e.g. Aim of Wholeness ("Jerusalem"), keep the pair every time the name appears: readers see one or the other.
- Do not add headings. Mark a shift of subject with a new paragraph instead.
- Level of paraphrase: moderate. Clarify and smooth; do not reinterpret or add ideas.
""".strip()

# Appended to every system prompt, whatever the preset: fidelity requirements staff
# shouldn't be able to edit away, and the format the reader page, the sanitiser and the
# coverage check depend on.
OUTPUT_RULES = """
FIDELITY (required):
- Preserve the text's deliberate features even where ordinary English would trim or vary them: repetitions ("and he spoke the same, and he did not deny, and he spoke the same" keeps both "he spoke the same"), parallel lines, wordplay and emphatic word order. Smooth the grammar around them, never away.
- Never drop or merge a clause, a repeated phrase, or a named person or place.

OUTPUT FORMAT (required; the page depends on it):
- Return only an HTML fragment. No markdown, no code fences, no <html>, <head>, <body>, <style> or <script>.
- Allowed elements: p, blockquote, ul, ol, li, em, strong, span, br, hr, rbt-media, h5 (only as the HEADINGS rule below allows) and rbt-note after the chapter (below).
- Put data-v on every paragraph, blockquote or list that carries verse content, giving the verse range it covers: <p data-v="3-5">...</p> or <p data-v="7">...</p>. Together the ranges must cover every verse of the chapter.
- Keep the RBT color coding where it still fits by reusing the source's spans exactly: <span style="color: blue;"> and <span style="color: #ff00aa;">. Keep <span class="hayah"> as it is.
- Names come as a pair, the RBT's name and the original: <span class="rbt-name" style="color: blue;"><span class="name-rbt">Small One</span><span class="name-orig"> ("Paul")</span></span>. Copy the whole pair with its tags every time the name appears, whatever else is said about names: the page shows readers one half or the other, so a name without its pair can't be switched. Smooth only the words around it.
- Optional classes: <p class="pp-indent"> for an indented paragraph, <blockquote class="pp-poetry"> for poetic or quoted lines (use <br> between lines).
- Mark every media item exactly once with an inline marker inside the paragraph, right after the sentence it best illustrates (after the sentence's closing punctuation): <rbt-media n="N"></rbt-media>. Readers see a small image cue there that opens the image and its notes, so the text itself stays uninterrupted; never put a marker between paragraphs.
- If the input has a NOTES section: after the chapter, paraphrase the Bible verses quoted in those notes the same way as the chapter, one block per quoted passage: <rbt-note n="N"><rbt-find>the passage exactly as it appears in note N's HTML, copied character for character with its tags</rbt-find><rbt-replace>its paraphrase</rbt-replace></rbt-note>. Only verse text: leave commentary, titles, definitions and references such as (Revelation 21:3 RBT) out of rbt-find. Keep the color spans where they still fit. Skip notes that quote no verses.
- Do not invent content, add commentary or explain your choices.
""".strip()

NO_HEADINGS = 'HEADINGS: none. The page flows as paragraphs; write no heading of any kind.'

# Section headings, when the studio asks for them (its "Add section headings" box), and
# the brief for the "Suggest headings" tool. Both are shown the editor's own published
# headings for their style (published_headings()).
HEADING_STYLE = """
A heading marks where a new section begins (a new scene, a new speaker's discourse, or a turn in the argument) and names it in the RBT's own terms and imagery: two to seven words, in title case, often drawing out the theme or the earlier Scripture the RBT sees in the passage. Never use the traditional Bible section titles ("The Wedding at Cana", "Nicodemus Visits Jesus"). The input's RBT SECTION NOTES, when given, are the notes the RBT itself places at those verses: draw on them.
""".strip()

HEADING_RULES = """
HEADINGS:
- Give the chapter section headings: put <h5>Heading</h5> directly before a paragraph that opens a new section, usually one every three to six paragraphs. The first paragraph may have one. Never two headings in a row, never one after the last paragraph, nothing inside a heading but its words (and the RBT color spans, if a colored word is in it).
""".strip()

NAME_CLASSES = ('rbt-name', 'name-rbt', 'name-orig')
ALLOWED_TAGS = {'p', 'blockquote', 'ul', 'ol', 'li', 'em', 'strong', 'span', 'br', 'hr', 'rbt-media'}
ALLOWED_ATTRIBUTES = {
    'p': {'data-v', 'class'},
    'blockquote': {'data-v', 'class'},
    'ul': {'data-v'},
    'ol': {'data-v'},
    'li': {'data-v'},
    'span': {'style', 'class'},
    'rbt-media': {'n'},
}
ALLOWED_CLASSES = {
    'p': {'pp-lead', 'pp-indent'},
    'blockquote': {'pp-poetry'},
    # sun-icon: the glowing sun behind a word (base.html); the rest: a name pair (search/name_tags.py)
    'span': {'hayah', 'sun-icon', *NAME_CLASSES},
}
# The only styles kept: the two RBT colors, 'color: blue;' and 'color: #ff00aa;'. Other
# spellings of them (the page's color toggles leave rgb() behind, models drop spaces) are
# rewritten to those.
COLOR_SPELLINGS = {
    'blue': 'color: blue;', '#00f': 'color: blue;', '#0000ff': 'color: blue;', 'rgb(0,0,255)': 'color: blue;',
    '#ff00aa': 'color: #ff00aa;', '#f0a': 'color: #ff00aa;', 'rgb(255,0,170)': 'color: #ff00aa;',
}
VERSE_RANGE = re.compile(r'^(\d+)(?:-(\d+))?$')

# Media notes worth sending whole, for the verses they quote: RBT color spans or a reference.
NOTE_VERSE_HINT = re.compile(r'color:\s*(?:blue|#ff00aa)|\b\d+:\d+\b|\bRBT\b', re.I)
NOTE_EDIT = re.compile(r'<rbt-note\s+n="(\d+)"\s*>(.*?)</rbt-note>', re.S | re.I)
NOTE_FIND = re.compile(r'<rbt-find>(.*?)</rbt-find>', re.S | re.I)
NOTE_REPLACE = re.compile(r'<rbt-replace>(.*?)</rbt-replace>', re.S | re.I)
# A shorter passage could match the wrong words.
MIN_NOTE_FIND_CHARS = 12


# ---------------------------------------------------------------------------
# Models available to the studio

def available_models():
    """{'gemini': [...], 'openai': [...]} plus whether each provider has an API key."""
    gemini = [m.strip() for m in os.getenv('PARAPHRASE_GEMINI_MODELS', '').split(',') if m.strip()] or DEFAULT_GEMINI_MODELS
    from translate.views import CHATGPT_MODEL_CHOICES  # env-driven list shared with the verse editor
    return {
        'gemini': {'models': gemini, 'configured': bool(_gemini_key())},
        'openai': {'models': list(CHATGPT_MODEL_CHOICES), 'configured': bool(os.getenv('CHATGPT_KEY'))},
    }


def is_allowed_model(provider, model_name):
    info = available_models().get(provider)
    return bool(info and model_name in info['models'])


def model_prices():
    """Optional USD prices per million tokens from PARAPHRASE_MODEL_PRICES, e.g.
    'gemini-3.8-flash=0.3/2.5,gpt-5.6-terra=1.25/10' (input/output)."""
    prices = {}
    for item in os.getenv('PARAPHRASE_MODEL_PRICES', '').split(','):
        name, _, pair = item.partition('=')
        try:
            input_price, output_price = (float(x) for x in pair.split('/'))
        except ValueError:
            continue
        prices[name.strip()] = (input_price, output_price)
    return prices


# ---------------------------------------------------------------------------
# Source

@dataclass
class Media:
    n: int
    verse: str
    html: str
    kind: str
    caption: str
    title: str = ''


def nt_book_abbrev(book):
    return book_abbreviations.get(book, book) if book in new_testament_books else None


def supported_book(book):
    """Books with a paraphrase view: the NT, Genesis and the rest of the OT."""
    return book in new_testament_books or book == 'Genesis' or book in old_testament_books


def chapter_verses(book, chapter):
    """
    [(verse, stored RBT html)] for a chapter, in order: the RBT Translation as the chapter
    page's word-for-word view shows it. NT: new_testament.nt.rbt; Genesis: genesis.rbt_reader
    (genesis.html is the Hebrew literal); other OT books: the verse HTML on each verse's first
    hebrewdata row, grouped as the chapter page groups it.
    """
    if book in new_testament_books:
        rows = execute_query(
            "SELECT startVerse, rbt FROM new_testament.nt WHERE book = %s AND chapter = %s ORDER BY startVerse",
            (nt_book_abbrev(book), chapter),
            fetch='all',
        ) or []
        return [(str(verse), html or '') for verse, html in rows]
    if book == 'Genesis':
        from search.models import Genesis
        rows = Genesis.objects.filter(chapter=chapter).order_by('verse').values_list('verse', 'rbt_reader')
        return [(str(verse), html or '') for verse, html in rows]
    if book in old_testament_books:
        from search.views.chapter_views_part1 import get_results  # imported here: the views import this module
        verses = get_results(book, chapter).get('html')
        if not isinstance(verses, dict):
            return []
        keys = sorted((key for key in verses if str(key).isdigit()), key=int)
        return [(str(int(key)), verses[key][1] or '') for key in keys]
    return []


def source_hash(verses):
    """Fingerprint of the chapter text, to flag a paraphrase whose source has since changed."""
    digest = hashlib.sha256()
    for verse, html in verses:
        digest.update(f'{verse}\x1f{html}\x1e'.encode('utf-8'))
    return digest.hexdigest()


def _color_style(value):
    """The canonical RBT color style for a style attribute that only sets one, else None."""
    match = re.fullmatch(r'\s*color\s*:\s*([^;]+?)\s*;?\s*', value or '', re.I)
    return COLOR_SPELLINGS.get(re.sub(r'\s+', '', match.group(1).lower())) if match else None


def _keep_source_attr(tag, attr, value):
    if attr == 'style':
        return _color_style(value)
    if attr == 'class':
        kept = [c for c in value.split() if c == 'hayah' or c in NAME_CLASSES]
        return ' '.join(kept) or None
    return value


def media_item(el, n, verse=''):
    """A Media item for a tooltip block or a bare image/video element."""
    caption_el = el.select_one('.tooltip, .tooltip2') if el.name == 'div' else None
    caption = ' '.join((caption_el.get_text(' ', strip=True) if caption_el else el.get('alt', '')).split())
    heading = caption_el.find(['b', 'strong']) if caption_el else None
    title = ' '.join(heading.get_text(' ', strip=True).split()) if heading else re.split(r'(?<=[.!?])\s', caption, 1)[0]
    kind = 'video' if (el.name == 'video' or el.find('video')) else 'image'
    return Media(n=n, verse=verse, html=str(el), kind=kind, caption=caption[:400], title=title.strip(' .:')[:90])


def prepare_source(verses):
    """Model input text for the chapter, and the media items pulled out of it."""
    media = []
    lines = []
    for verse, html in verses:
        soup = BeautifulSoup(html, 'html.parser')
        containers = soup.select('.tooltip-container')
        loose = [el for el in soup.find_all(['img', 'video']) if not el.find_parent(class_='tooltip-container')]
        for el in containers + loose:
            media.append(media_item(el, len(media) + 1, verse))
            el.decompose()
        for anchor in soup.select('a.sdfootnoteanc, a[href*="footnote="]'):
            anchor.decompose()
        text = nh3.clean(
            str(soup),
            tags={'span', 'strong', 'b', 'em', 'i', 'br'},
            # Section headings are editorial, not verse text; the paraphrase has none.
            clean_content_tags={'h5', 'h4', 'h6', 'script', 'style'},
            attributes={'span': {'style', 'class'}},
            attribute_filter=_keep_source_attr,
            strip_comments=True,
            link_rel=None,
        )
        text = ' '.join(text.split())
        if text:
            lines.append(f'[{verse}] {text}')
    return '\n'.join(lines), media


def section_notes(verses):
    """[(verse, text)] of the section headings in the RBT's own verse HTML (word studies and
    themes it draws out), which prepare_source leaves out of the source text."""
    notes = []
    for verse, html in verses:
        for heading in BeautifulSoup(html or '', 'html.parser').find_all(['h4', 'h5', 'h6']):
            text = ' '.join(heading.get_text(' ').split())
            if text:
                notes.append((verse, text))
    return notes


def build_user_prompt(book, chapter, source_text, media, notes=None):
    parts = [f'CHAPTER: {book} {chapter}', '', 'SOURCE (RBT, one line per verse, verse number in brackets):', source_text]
    if notes:
        parts += ['', 'RBT SECTION NOTES (the notes the RBT places at these verses; for headings only, not verse text):']
        parts += [f'[{verse}] {text}' for verse, text in notes]
    if media:
        parts += ['', 'MEDIA (mark each exactly once with <rbt-media n="N"></rbt-media> right after the sentence it illustrates):']
        for item in media:
            caption = f': "{item.caption}"' if item.caption else ''
            parts.append(f'{item.n}. {item.kind}, originally after verse {item.verse}{caption}')
        notes = [(item.n, note) for item in media if (note := prompt_note(item))]
        if notes:
            parts += ['', 'NOTES (the notes shown with media items; paraphrase the verses they quote with rbt-note blocks):']
            for n, note in notes:
                parts += [f'NOTE {n}:', note]
    else:
        parts += ['', 'MEDIA: none']
    return '\n'.join(parts)


def _canonical(html):
    """HTML as BeautifulSoup writes it, whitespace runs collapsed: the form notes are
    shown to the model in and the form its copied passages are matched in."""
    return ' '.join(str(BeautifulSoup(html, 'html.parser')).split())


def _note_element(soup):
    return soup.select_one('.tooltip, .tooltip2')


def prompt_note(item):
    """The note's HTML for the prompt, or '' when it quotes no verses."""
    note = _note_element(BeautifulSoup(item.html, 'html.parser'))
    if note is None:
        return ''
    html = _canonical(note.decode_contents())
    return html if NOTE_VERSE_HINT.search(html) else ''


def extract_note_edits(raw):
    """(raw without the rbt-note blocks, [(n, find, replace)]) from model output."""
    edits = []
    for match in NOTE_EDIT.finditer(raw):
        find, replace = NOTE_FIND.search(match.group(2)), NOTE_REPLACE.search(match.group(2))
        if find and replace:
            edits.append((int(match.group(1)), _canonical(find.group(1)), replace.group(1)))
    return NOTE_EDIT.sub('', raw), edits


def apply_note_edits(media, edits):
    """Media with the quoted verses in their notes replaced by the model's paraphrases.
    A passage is replaced only where it matches the note exactly (once), so commentary,
    titles and images can't be altered; the rest are skipped and logged."""
    by_n = {item.n: item for item in media}
    updated = {}
    for n, find, replace in edits:
        item = updated.get(n) or by_n.get(n)
        if item is None or len(BeautifulSoup(find, 'html.parser').get_text().strip()) < MIN_NOTE_FIND_CHARS or re.search(r'<(img|video|iframe)\b', find):
            logger.info('[PARAPHRASE] note edit for media %s skipped', n)
            continue
        soup = BeautifulSoup(item.html, 'html.parser')
        note = _note_element(soup)
        current = _canonical(note.decode_contents()) if note is not None else ''
        if find not in current:
            logger.info('[PARAPHRASE] note edit for media %s did not match the note', n)
            continue
        clean = nh3.clean(
            replace, tags={'span', 'em', 'strong', 'b', 'i', 'br'}, attributes={'span': {'style', 'class'}},
            attribute_filter=_keep_source_attr, strip_comments=True, link_rel=None,
            clean_content_tags={'script', 'style'},
        )
        note.clear()
        note.append(BeautifulSoup(current.replace(find, clean, 1), 'html.parser'))
        updated[n] = replace_dataclass(item, html=str(soup))
    return [updated.get(item.n, item) for item in media]


def glossary_block():
    lines = []
    for term in PromptGlossaryTerm.objects.filter(active=True):
        line = f'- "{term.term}": {term.sense}'
        if term.avoid:
            line += f' Avoid: {term.avoid}'
        lines.append(line)
    return '\n'.join(lines)


def published_headings(limit=30):
    """Headings the editor has given published English paraphrases, newest first: examples of
    the style wanted."""
    found = []
    rows = ChapterParaphrase.objects.filter(is_published=True, language_code='en').order_by('-published_at')
    for html in rows.values_list('html', flat=True):
        for heading in BeautifulSoup(html or '', 'html.parser').find_all('h5', recursive=False):
            text = ' '.join(heading.get_text(' ').split())
            if text and text not in found:
                found.append(text)
            if len(found) >= limit:
                return found
    return found


def heading_examples():
    examples = published_headings()
    return ('Headings written for other chapters, for their style:\n' + '\n'.join(f'- {text}' for text in examples)) if examples else ''


def build_system_prompt(instructions, word_guidance='', include_glossary=True, headings=False):
    parts = [instructions.strip() or DEFAULT_INSTRUCTIONS]
    if word_guidance.strip():
        parts.append('WORD AND USAGE GUIDANCE:\n' + word_guidance.strip())
    if include_glossary:
        glossary = glossary_block()
        if glossary:
            parts.append('RBT TERMS (keep these senses):\n' + glossary)
    parts.append(OUTPUT_RULES)
    if headings:
        parts.append('\n'.join(filter(None, [HEADING_RULES, '- ' + HEADING_STYLE, heading_examples()])))
    else:
        parts.append(NO_HEADINGS)
    return '\n\n'.join(parts)


def default_prompt():
    """The default preset, created from DEFAULT_INSTRUCTIONS on first use."""
    prompt = ParaphrasePrompt.objects.filter(is_default=True).first()
    if prompt:
        return prompt
    prompt, _ = ParaphrasePrompt.objects.get_or_create(
        name=DEFAULT_PROMPT_NAME,
        defaults={'instructions': DEFAULT_INSTRUCTIONS, 'is_default': True},
    )
    if not prompt.is_default:
        prompt.is_default = True
        prompt.save(update_fields=['is_default'])
    return prompt


# ---------------------------------------------------------------------------
# Output

def _keep_output_attr(tag, attr, value):
    if attr == 'class':
        kept = [c for c in value.split() if c in ALLOWED_CLASSES.get(tag, ())]
        return ' '.join(kept) or None
    if attr == 'style':
        return _color_style(value)
    if attr == 'data-v':
        return value.strip() if VERSE_RANGE.match(value.strip()) else None
    if attr == 'n':
        return value if value.isdigit() else None
    return value


def _strip_fences(text):
    text = text.strip()
    text = re.sub(r'^```[a-zA-Z]*\s*', '', text)
    return re.sub(r'\s*```$', '', text).strip()


def verse_range(value):
    match = VERSE_RANGE.match(value or '')
    if not match:
        return []
    start = int(match.group(1))
    end = int(match.group(2) or start)
    return list(range(start, end + 1)) if start <= end <= start + 200 else []


PLAY_ICON = (
    '<svg class="pp-cue__icon" viewBox="-3 -3 30 30" aria-hidden="true" focusable="false">'
    '<path d="M9.5 6.8v10.4l8-5.2z" fill="currentColor"/></svg>'
)
IMAGE_ICON = (
    '<svg class="pp-cue__icon" viewBox="-3 -3 30 30" aria-hidden="true" focusable="false">'
    '<rect x="4" y="5" width="16" height="14" rx="2" fill="none" stroke="currentColor" stroke-width="2"/>'
    '<path d="M6.5 16.5l3.5-4.5 2.8 3 1.9-2 2.8 3.5z" fill="currentColor"/></svg>'
)


def _cue(soup, item):
    """Small round thumbnail button that opens the media in the reader's modal."""
    label = f'View {"video" if item.kind == "video" else "image"}' + (f': {item.title}' if item.title else '')
    cue = soup.new_tag('button', attrs={
        'type': 'button', 'class': f'pp-cue pp-cue--{item.kind}', 'data-media': str(item.n),
        'aria-label': label, 'title': item.title or label,
    })
    source = BeautifulSoup(item.html, 'html.parser')
    img = source.find('img')
    if item.kind == 'image' and img and img.get('src'):
        cue.append(soup.new_tag('img', attrs={
            'class': 'pp-cue__thumb', 'src': img['src'], 'alt': '', 'loading': 'lazy', 'decoding': 'async',
        }))
    else:
        # An SVG, not a text glyph: a glyph sits on its font baseline, several pixels lower
        # than the thumbnails, and may render as an emoji. Like a thumbnail it fills the whole
        # cue (the drawing is inset by the viewBox), so every cue aligns the same way.
        cue.append(BeautifulSoup(PLAY_ICON if item.kind == 'video' else IMAGE_ICON, 'html.parser'))
    return cue


def _store(soup, media):
    """The original media HTML, inert until the reader opens a cue (templates don't load images)."""
    store = soup.new_tag('div', attrs={'class': 'pp-media-store', 'hidden': ''})
    for item in media:
        template = soup.new_tag('template', attrs={'data-media': str(item.n)})
        template.append(BeautifulSoup(item.html, 'html.parser'))
        store.append(template)
    return store


def _add_anchors(soup, block):
    """Anchors so /john/1/#v12 links land on the paragraph holding verse 12."""
    for verse in reversed(verse_range(block.get('data-v', ''))):
        if not soup.find(id=f'v{verse}'):
            block.insert(0, soup.new_tag('span', attrs={'id': f'v{verse}', 'class': 'pp-anchor'}))


def _attach_cue(block, cue):
    """Put a cue at the end of a block's text (before any trailing whitespace)."""
    block.append(' ')
    block.append(cue)


HEADED_BLOCKS = ('p', 'blockquote', 'ul', 'ol')


def _tidy_headings(soup):
    """Keep only section headings the reader page can show: a top-level <h5> with words in
    it, directly followed by a paragraph, quote or list. A media marker put in a heading is
    dropped (its cue then goes at the end of the paragraph covering its verse)."""
    for heading in soup.find_all('h5'):
        for marker in heading.find_all('rbt-media'):
            marker.decompose()
        if heading.parent is not soup or not heading.get_text(strip=True):
            heading.decompose()
    for heading in soup.find_all('h5', recursive=False):
        following = heading.next_sibling
        while isinstance(following, str) and not following.strip():
            following = following.next_sibling
        if getattr(following, 'name', None) not in HEADED_BLOCKS:
            heading.decompose()


def finalize_output(raw, media, verse_numbers):
    """Sanitised reader HTML and the list of verses no data-v range covers."""
    raw, note_edits = extract_note_edits(_strip_fences(raw))
    media = apply_note_edits(media, note_edits)
    clean = nh3.clean(
        raw,
        tags=ALLOWED_TAGS | {'h5'},
        attributes=ALLOWED_ATTRIBUTES,
        attribute_filter=_keep_output_attr,
        strip_comments=True,
        link_rel=None,
        # Other headings are dropped with their text (section headings are <h5>). A
        # malformed rbt-note block goes too rather than leaking into the chapter.
        clean_content_tags={'script', 'style', 'h1', 'h2', 'h3', 'h4', 'h6', 'rbt-note'},
    )
    soup = BeautifulSoup(clean, 'html.parser')
    _tidy_headings(soup)
    by_number = {item.n: item for item in media}
    placed = set()

    for placeholder in soup.find_all('rbt-media'):
        n = int(placeholder.get('n') or 0)
        item = by_number.get(n)
        if not item or n in placed:
            placeholder.decompose()
            continue
        placed.add(n)
        cue = _cue(soup, item)
        if placeholder.parent is not soup:
            placeholder.replace_with(cue)
            continue
        # A marker left between paragraphs joins the end of the paragraph before it
        # (or the start of the one after, at the very top).
        previous = placeholder.find_previous_sibling(lambda tag: tag.name in ('p', 'blockquote', 'ul', 'ol'))
        following = placeholder.find_next_sibling(lambda tag: tag.name in ('p', 'blockquote', 'ul', 'ol'))
        placeholder.decompose()
        if previous:
            _attach_cue(previous.find_all('li')[-1] if previous.name in ('ul', 'ol') and previous.find('li') else previous, cue)
        elif following:
            following.insert(0, cue)
        else:
            soup.append(cue)

    blocks = soup.find_all(attrs={'data-v': True})
    covered = set()
    for block in blocks:
        covered.update(verse_range(block['data-v']))
        _add_anchors(soup, block)

    # Media the model left out: a cue at the end of the paragraph covering its verse.
    for item in media:
        if item.n in placed:
            continue
        target = next((b for b in reversed(blocks) if item.verse.isdigit() and int(item.verse) in verse_range(b['data-v'])), None)
        target = target or (blocks[-1] if blocks else None)
        if target:
            _attach_cue(target, _cue(soup, item))
        else:
            soup.append(_cue(soup, item))

    if media:
        soup.append(_store(soup, media))

    missing = sorted(int(v) for v in verse_numbers if v.isdigit() and int(v) not in covered)
    return str(soup).strip(), missing


# ---------------------------------------------------------------------------
# Editing a paraphrase in place

EDITABLE_BLOCKS = ('p', 'blockquote')


def html_hash(html):
    return hashlib.sha1((html or '').encode('utf-8')).hexdigest()


def editable_blocks(soup):
    """Top-level paragraphs and quotes, in order; the reader page indexes them the same way."""
    return [node for node in soup.children if getattr(node, 'name', None) in EDITABLE_BLOCKS]


def stored_media(soup):
    """{n: Media} from the paraphrase's inert template store."""
    media = {}
    for template in soup.select('.pp-media-store template[data-media]'):
        element = BeautifulSoup(template.decode_contents(), 'html.parser').find(True)
        n = template['data-media']
        if element is not None and n.isdigit():
            media[int(n)] = media_item(element, int(n))
    return media


def _clean_edit(soup, edit_html):
    """Inline HTML typed in the editor, sanitised like model output, with image cues rebuilt
    from the stored media (so an edit can't alter them) and verse anchors dropped."""
    edit = BeautifulSoup(edit_html, 'html.parser')
    # A word colored while the page's Blue/Magenta toggle hid it: style is "color: inherit".
    for span in edit.select('span[data-orig-color-magenta], span[data-orig-color-blue]'):
        span['style'] = 'color: #ff00aa;' if span.has_attr('data-orig-color-magenta') else 'color: blue;'
    for cue in edit.select('button.pp-cue'):
        n = cue.get('data-media', '')
        cue.replace_with(edit.new_tag('rbt-media', attrs={'n': n}) if n.isdigit() else '')
    for anchor in edit.select('span.pp-anchor'):
        anchor.decompose()
    clean = BeautifulSoup(nh3.clean(
        str(edit), tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRIBUTES, attribute_filter=_keep_output_attr,
        strip_comments=True, link_rel=None, clean_content_tags={'script', 'style'},
    ), 'html.parser')
    media = stored_media(soup)
    for placeholder in clean.find_all('rbt-media'):
        item = media.get(int(placeholder.get('n') or 0))
        placeholder.replace_with(_cue(clean, item) if item else '')
    return list(clean.contents)


def _heading_before(block):
    """The <h5> directly above a paragraph, if it has one."""
    previous = block.previous_sibling
    while isinstance(previous, str) and not previous.strip():
        previous = previous.previous_sibling
    return previous if getattr(previous, 'name', None) == 'h5' else None


def _leading_heading(edit_html):
    """(heading inner HTML or None, the rest): an edit may open with <h5>, the paragraph's heading."""
    edit = BeautifulSoup(edit_html, 'html.parser')
    first = next((node for node in edit.contents if not (isinstance(node, str) and not node.strip())), None)
    if getattr(first, 'name', None) != 'h5':
        return None, edit_html
    heading = first.extract()
    return heading.decode_contents(), str(edit)


def editor_html(block):
    """A paragraph as the inline editor edits it: its heading (if any), then its contents."""
    heading = _heading_before(block)
    return (str(heading) if heading else '') + block.decode_contents()


def _set_heading(soup, block, heading_html):
    """Give `block` the heading heading_html (sanitised) above it, or none if that's empty."""
    heading = _heading_before(block)
    contents = _clean_edit(soup, heading_html) if heading_html is not None else []
    if ''.join(node.get_text() if hasattr(node, 'get_text') else str(node) for node in contents).strip():
        if heading is None:
            heading = soup.new_tag('h5')
            block.insert_before(heading)
        heading.clear()
        for node in contents:
            heading.append(node)
    elif heading is not None:
        heading.decompose()


def replace_block(html, index, new_inner_html):
    """The paraphrase HTML with block `index`'s contents replaced by an edit, and the block
    as the editor now sees it (editor_html). The edit is sanitised like model output; image
    cues in it are rebuilt from the stored media and verse anchors are re-added. A leading
    <h5> in the edit sets the heading above the paragraph; without one (or with an empty
    one) the paragraph has no heading. (The form editors before replace_blocks sent.)"""
    soup = BeautifulSoup(html, 'html.parser')
    blocks = editable_blocks(soup)
    if not 0 <= index < len(blocks):
        raise IndexError(f'No paragraph {index}.')
    block = blocks[index]
    heading_html, body_html = _leading_heading(new_inner_html)

    block.clear()
    for node in _clean_edit(soup, body_html):
        block.append(node)
    _add_anchors(soup, block)
    _set_heading(soup, block, heading_html)
    return str(soup).strip(), editor_html(block)


def replace_blocks(html, index, count, unit_html):
    """
    Replace `count` consecutive paragraphs/quotes from `index` (and the heading above the
    first) with an edited unit: an optional <h5>, then one or more <p>/<blockquote> blocks,
    so an edit can turn a paragraph into a quote or split part of it out. Blocks keep their
    allowed classes and data-v (a block without a valid one takes the first replaced
    block's); loose inline content becomes a paragraph. Returns the new HTML, the unit as
    the editor now sees it (heading + blocks), and how many blocks it has.
    """
    soup = BeautifulSoup(html, 'html.parser')
    blocks = editable_blocks(soup)
    if count < 1 or not 0 <= index or index + count > len(blocks):
        raise IndexError(f'No paragraphs {index}-{index + count - 1}.')
    old = blocks[index:index + count]
    default_v = old[0].get('data-v', '')
    heading_html, body_html = _leading_heading(unit_html)

    new_blocks = []
    loose = []

    def add(tag, classes, data_v, inner, keep_empty=False):
        block = soup.new_tag(tag)
        kept = [c for c in (classes or []) if c in ALLOWED_CLASSES.get(tag, ())]
        if kept:
            block['class'] = ' '.join(kept)
        data_v = (data_v or '').strip()
        data_v = data_v if VERSE_RANGE.match(data_v) else default_v
        if data_v:
            block['data-v'] = data_v
        for node in _clean_edit(soup, inner):
            block.append(node)
        # A piece left with no text (only spaces or line breaks) after a split is dropped.
        if keep_empty or block.get_text().strip() or block.find('button'):
            new_blocks.append(block)

    def flush_loose():
        if ''.join(str(node) for node in loose).strip():
            add('p', None, '', ''.join(str(node) for node in loose))
        loose.clear()

    for node in list(BeautifulSoup(body_html, 'html.parser').contents):
        if getattr(node, 'name', None) in EDITABLE_BLOCKS:
            flush_loose()
            add(node.name, node.get('class'), node.get('data-v'), node.decode_contents())
        else:
            loose.append(node)
    flush_loose()
    if not new_blocks:
        add('p', None, '', '', keep_empty=True)

    heading = _heading_before(old[0])
    if heading is not None:
        heading.decompose()
    for block in new_blocks:
        old[0].insert_before(block)
    for block in old:
        block.decompose()
    for block in new_blocks:
        _add_anchors(soup, block)
    _set_heading(soup, new_blocks[0], heading_html)
    heading = _heading_before(new_blocks[0])
    unit = (str(heading) if heading else '') + ''.join(str(block) for block in new_blocks)
    return str(soup).strip(), unit, len(new_blocks)


# Notes are staff-written verse HTML (images, lists, centred lines), so an edited note keeps
# that markup; scripts, event handlers and unknown elements are removed.
NOTE_TAGS = {
    'a', 'b', 'big', 'blockquote', 'br', 'center', 'code', 'div', 'em', 'font', 'h3', 'h4', 'h5', 'h6', 'hr',
    'i', 'img', 'li', 'mark', 'ol', 'p', 'q', 's', 'small', 'source', 'span', 'strong', 'sub', 'sup',
    'table', 'tbody', 'td', 'th', 'thead', 'tr', 'u', 'ul', 'video',
}
NOTE_ATTRIBUTES = {
    '*': {'class', 'style', 'title'},
    'a': {'href', 'target'},
    'font': {'color', 'size'},
    'img': {'src', 'alt', 'width', 'height', 'loading'},
    'video': {'src', 'controls', 'width', 'height', 'poster', 'autoplay', 'loop', 'muted', 'playsinline'},
    'source': {'src', 'type'},
    'td': {'colspan', 'rowspan'},
    'th': {'colspan', 'rowspan'},
}


def replace_note(html, n, new_html):
    """The paraphrase HTML with media item `n`'s notes replaced by an edit, and the new notes."""
    soup = BeautifulSoup(html, 'html.parser')
    template = soup.select_one(f'.pp-media-store template[data-media="{int(n)}"]')
    note = _note_element(template) if template is not None else None
    if note is None:
        raise LookupError(f'Media {n} has no notes.')
    clean = nh3.clean(
        new_html, tags=NOTE_TAGS, attributes=NOTE_ATTRIBUTES, strip_comments=True, link_rel=None,
        clean_content_tags={'script', 'style'},
    )
    note.clear()
    note.append(BeautifulSoup(clean, 'html.parser'))
    return str(soup).strip(), note.decode_contents()


def set_heading(html, index, text):
    """The paraphrase HTML with paragraph `index`'s heading set to plain text `text` (an
    empty text removes it)."""
    soup = BeautifulSoup(html, 'html.parser')
    blocks = editable_blocks(soup)
    if not 0 <= index < len(blocks):
        raise IndexError(f'No paragraph {index}.')
    _set_heading(soup, blocks[index], html_lib.escape(' '.join((text or '').split())))
    return str(soup).strip()


# ---------------------------------------------------------------------------
# Suggested headings (the studio's "Suggest headings")

HEADING_JOB_KEY = 'paraphrase_headings:{uid}'
HEADING_JOB_TTL = 7 * 24 * 60 * 60
# A job still "running" after this long died with its worker.
HEADING_JOB_STALE_SECONDS = REQUEST_TIMEOUT_SECONDS + 120
MAX_HEADING_OPTIONS = 3
MAX_HEADING_CHARS = 80

SUGGEST_HEADINGS_PROMPT = """
You suggest section headings for the Reader's Paraphrase of one chapter of the RBT (Real Bible Translation).

{style}

{examples}

Choose where the chapter's sections begin: three to eight places, in order, at most one per paragraph (paragraph 1 only if the chapter opens with a section of its own). For each, offer {options} different headings. A paragraph that already has a heading may get suggestions too.

Return only JSON, no prose and no code fences:
{{"sections": [{{"before": <paragraph number>, "options": ["...", "...", "..."]}}]}}
Plain text in the options, no HTML.
""".strip()


def paragraph_outline(html):
    """[(paragraph number from 1, data-v, current heading or '', text)] of a paraphrase."""
    soup = BeautifulSoup(html, 'html.parser')
    for store in soup.select('.pp-media-store'):
        store.decompose()
    outline = []
    for i, block in enumerate(editable_blocks(soup), start=1):
        heading = _heading_before(block)
        text = ' '.join(block.get_text(' ').split())
        outline.append((i, block.get('data-v', ''), ' '.join(heading.get_text(' ').split()) if heading else '', text))
    return outline


def heading_prompts(book, chapter, html):
    """(system prompt, user prompt) asking for heading suggestions for a paraphrase."""
    system = SUGGEST_HEADINGS_PROMPT.format(style=HEADING_STYLE, examples=heading_examples(), options=MAX_HEADING_OPTIONS)
    parts = [f'CHAPTER: {book} {chapter}']
    notes = section_notes(chapter_verses(book, chapter))
    if notes:
        parts += ['', 'RBT SECTION NOTES (the notes the RBT places at these verses):'] + [f'[{v}] {t}' for v, t in notes]
    parts += ['', 'PARAGRAPHS (number, verses, current heading if any, text):']
    for n, verses, heading, text in paragraph_outline(html):
        parts.append(f'[{n}] (verses {verses or "?"})' + (f' (current heading: {heading})' if heading else '') + f' {text}')
    return system, '\n'.join(parts)


def parse_heading_suggestions(raw, paragraph_count):
    """[{'index': paragraph index from 0, 'options': [...]}] from the model's JSON, keeping
    only paragraphs that exist and plain-text options of sensible length."""
    text = _strip_fences(raw or '')
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end < start:
        raise ValueError('The model returned no JSON.')
    data = json.loads(text[start:end + 1])
    sections, seen = [], set()
    for item in data.get('sections') or []:
        if not isinstance(item, dict):
            continue
        before = item.get('before')
        if isinstance(before, str) and before.strip().isdigit():
            before = int(before)
        if not isinstance(before, int) or isinstance(before, bool) or not 1 <= before <= paragraph_count or before in seen:
            continue
        options = []
        for option in item.get('options') or []:
            if not isinstance(option, str):
                continue
            option = ' '.join(BeautifulSoup(option, 'html.parser').get_text(' ').split()).strip(' "“”')
            if option and len(option) <= MAX_HEADING_CHARS and option not in options:
                options.append(option)
        if options:
            seen.add(before)
            sections.append({'index': before - 1, 'options': options[:MAX_HEADING_OPTIONS]})
    if not sections:
        raise ValueError('The model suggested no usable headings.')
    return sorted(sections, key=lambda section: section['index'])


def heading_suggestions(uid):
    """The suggestion job for a paraphrase: {'status': 'idle'|'running'|'done'|'failed', ...}."""
    job = cache.get(HEADING_JOB_KEY.format(uid=uid)) or {'status': 'idle'}
    if job.get('status') == 'running' and time.time() - job.get('started', 0) > HEADING_JOB_STALE_SECONDS:
        job = {**job, 'status': 'failed', 'error': 'Interrupted: the server restarted before this finished. Try again.'}
    return job


def start_heading_suggestions(row, provider, model_name):
    """Ask a model for heading suggestions for a paraphrase, in the background."""
    key = HEADING_JOB_KEY.format(uid=row.uid)
    if heading_suggestions(row.uid).get('status') == 'running':
        return heading_suggestions(row.uid)
    job = {'status': 'running', 'model': model_name, 'started': time.time()}
    cache.set(key, job, HEADING_JOB_TTL)
    threading.Thread(
        target=_run_heading_suggestions, args=(row.pk, provider, model_name, key, job['started']),
        name=f'paraphrase-headings-{row.uid}', daemon=True,
    ).start()
    return job


def _run_heading_suggestions(pk, provider, model_name, key, started):
    close_old_connections()
    try:
        row = ChapterParaphrase.objects.get(pk=pk)
        system, user = heading_prompts(row.book, row.chapter, row.html)
        raw, _usage = PROVIDERS[provider](model_name, system, user)
        sections = parse_heading_suggestions(raw, len(paragraph_outline(row.html)))
        cache.set(key, {'status': 'done', 'model': model_name, 'started': started, 'sections': sections,
                        'duration_ms': int((time.time() - started) * 1000)}, HEADING_JOB_TTL)
    except Exception as exc:
        logger.exception('Heading suggestions for paraphrase %s failed', pk)
        cache.set(key, {'status': 'failed', 'model': model_name, 'started': started,
                        'error': f'{type(exc).__name__}: {exc}'[:500]}, HEADING_JOB_TTL)
    finally:
        close_old_connections()


# ---------------------------------------------------------------------------
# Providers

def _gemini_key():
    """GEMINI_API_KEY only; the GEMINI_API_KEYS pool is left to the page translator."""
    return os.getenv('GEMINI_API_KEY', '').strip()


# Waits before retrying when the model is overloaded (503 "high demand" and similar).
TRANSIENT_BACKOFF_SECONDS = (10, 30, 60)


def _is_transient(exc):
    text = str(exc)
    return any(marker in text for marker in ('503', 'UNAVAILABLE', '500 INTERNAL', 'DEADLINE_EXCEEDED', 'overloaded', 'high demand'))


def _call_gemini(model_name, system_prompt, user_prompt):
    from google import genai
    from google.genai import types
    from translate.views import get_ipv4_transport

    api_key = _gemini_key()
    if not api_key:
        raise RuntimeError('No Gemini API key is configured (GEMINI_API_KEY).')
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=REQUEST_TIMEOUT_SECONDS * 1000,
            client_args={'transport': get_ipv4_transport()},
        ),
    )
    # Wait and retry when the model is overloaded.
    transient_retries = 0
    while True:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(system_instruction=system_prompt),
            )
            break
        except Exception as exc:
            if _is_transient(exc) and transient_retries < len(TRANSIENT_BACKOFF_SECONDS):
                time.sleep(TRANSIENT_BACKOFF_SECONDS[transient_retries])
                transient_retries += 1
                logger.warning('Gemini overloaded (%s); retry %d', type(exc).__name__, transient_retries)
            else:
                raise
    usage = response.usage_metadata
    return response.text or '', {
        'input_tokens': getattr(usage, 'prompt_token_count', None),
        'output_tokens': getattr(usage, 'candidates_token_count', None),
        'thinking_tokens': getattr(usage, 'thoughts_token_count', None),
    }


def _call_openai(model_name, system_prompt, user_prompt):
    from openai import OpenAI

    # The OpenAI SDK retries overloaded/rate-limited requests itself with backoff.
    client = OpenAI(api_key=os.getenv('CHATGPT_KEY'), timeout=REQUEST_TIMEOUT_SECONDS, max_retries=4)
    response = client.chat.completions.create(
        model=model_name,
        messages=[{'role': 'system', 'content': system_prompt}, {'role': 'user', 'content': user_prompt}],
    )
    usage = response.usage
    details = getattr(usage, 'completion_tokens_details', None)
    return response.choices[0].message.content or '', {
        'input_tokens': getattr(usage, 'prompt_tokens', None),
        'output_tokens': getattr(usage, 'completion_tokens', None),
        'thinking_tokens': getattr(details, 'reasoning_tokens', None),
    }


PROVIDERS = {'gemini': _call_gemini, 'openai': _call_openai}


# ---------------------------------------------------------------------------
# Running generations

def start_batch(book, chapter, models, instructions, word_guidance, include_glossary, prompt_name, username, headings=False):
    """Create one row per (provider, model) and generate them all in parallel threads."""
    verses = chapter_verses(book, chapter)
    if not verses:
        raise ValueError(f'No verses found for {book} {chapter}.')
    # Much of the OT isn't translated yet: only verses with text are expected in the output.
    verse_numbers = [verse for verse, html in verses if html.strip()]
    if not verse_numbers:
        raise ValueError(f'{book} {chapter} has no RBT Translation text to paraphrase yet.')
    source_text, media = prepare_source(verses)
    user_prompt = build_user_prompt(book, chapter, source_text, media, section_notes(verses) if headings else None)
    system_prompt = build_system_prompt(instructions, word_guidance, include_glossary, headings=headings)
    batch_id = uuid.uuid4()

    def start_threads():
        for row in rows:
            threading.Thread(
                target=run_generation, args=(row.pk, user_prompt, media, verse_numbers),
                name=f'paraphrase-{row.uid}', daemon=True,
            ).start()

    # The threads use their own DB connections, so the rows must be committed first.
    with transaction.atomic():
        rows = [
            ChapterParaphrase.objects.create(
                batch_id=batch_id, book=book, chapter=chapter, provider=provider, model_name=model_name,
                prompt_name=prompt_name, system_prompt=system_prompt, source_hash=source_hash(verses),
                created_by=username,
            )
            for provider, model_name in models
        ]
        transaction.on_commit(start_threads)
    return batch_id, rows


def run_generation(pk, user_prompt, media, verse_numbers):
    close_old_connections()
    started = time.monotonic()
    try:
        row = ChapterParaphrase.objects.get(pk=pk)
        ChapterParaphrase.objects.filter(pk=pk).update(status='running', started_at=timezone.now())
        raw, usage = PROVIDERS[row.provider](row.model_name, row.system_prompt, user_prompt)
        if not raw.strip():
            raise RuntimeError('The model returned no text.')
        html, missing = finalize_output(raw, media, verse_numbers)
        ChapterParaphrase.objects.filter(pk=pk).update(
            status='done', raw_output=raw, html=html, missing_verses=missing,
            duration_ms=int((time.monotonic() - started) * 1000), finished_at=timezone.now(), **usage,
        )
    except Exception as exc:
        logger.exception('Paraphrase generation %s failed', pk)
        ChapterParaphrase.objects.filter(pk=pk).update(
            status='failed', error=f'{type(exc).__name__}: {exc}'[:2000],
            duration_ms=int((time.monotonic() - started) * 1000), finished_at=timezone.now(),
        )
    finally:
        close_old_connections()


def expire_stale(book, chapter):
    """Fail generations whose thread died (worker restart, deploy) so they don't spin forever."""
    cutoff = timezone.now() - timedelta(seconds=STALE_AFTER_SECONDS)
    ChapterParaphrase.objects.filter(
        book=book, chapter=chapter, status__in=['pending', 'running'], created_at__lt=cutoff,
    ).update(status='failed', error='Interrupted: the server restarted before this finished. Generate again.', finished_at=timezone.now())


@transaction.atomic
def publish(uid):
    row = ChapterParaphrase.objects.select_for_update().get(uid=uid)
    if row.status != 'done':
        raise ValueError('Only finished paraphrases can be published.')
    ChapterParaphrase.objects.filter(
        book=row.book, chapter=row.chapter, language_code=row.language_code, is_published=True,
    ).exclude(pk=row.pk).update(is_published=False)
    row.is_published = True
    row.published_at = timezone.now()
    row.save(update_fields=['is_published', 'published_at', 'updated_at'])
    return row


def published_for(book, chapter, language_code='en'):
    return ChapterParaphrase.objects.filter(
        book=book, chapter=chapter, language_code=language_code, is_published=True,
    ).first()
