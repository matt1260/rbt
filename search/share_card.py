"""
The picture a shared verse link shows on X, Facebook and in messages (og:image): the verse's sign
beside its reference and text, 1200 x 630.

/signs/card/<book>/<chapter>/<verse>/<sign id>.jpg, or .../verse.jpg for the text alone. A verse with
several signs has a card for each: the reader's share buttons put the chosen one in the link as
?sign=<id> (static/verse-share.js), and the verse page then names that card. "-plain" leaves the
words out, for translated pages, whose script the card's font may not have.

A card is drawn from the sign's stored thumbnail (search/signs.py) when it is asked for, in well under
0.1 s, and is not kept here: only link previews ask for it, and the CDN and the browser keep it.
The pictures for Instagram and TikTok are drawn in the browser instead, in any script.
"""
import io
import os
import re
import zlib
from functools import lru_cache

from bs4 import BeautifulSoup
from django.conf import settings

SIZE = (1200, 630)
PAPER, INK, GOLD, RULE = (251, 249, 244), (42, 36, 28), (148, 112, 61), (217, 204, 182)
# Cormorant Garamond (SIL OFL) cut to Latin, Greek and Cyrillic, with lining figures: its own old-style
# 1 makes John 1:1 read I:I
FONT = os.path.join(settings.BASE_DIR, 'static', 'rbt-card-font.ttf')
SITE_LINE = 'REAL BIBLE TRANSLATION'
# letters the card's font lacks: Hebrew, with the brackets or quotes that held only them
_HEBREW = re.compile(r'[(\[“"]?[\u0590-\u05ff\ufb1d-\ufb4f][\s\u0590-\u05ff\ufb1d-\ufb4f]*[)\]”"]?')


def plain_verse_text(html):
    """
    A verse's words as plain text for previews: without section headings, footnote numbers, verse
    numbers, or image blocks and their notes (mirrors cleanVerseText in static/verse-share.js).
    """
    if not html:
        return ''
    soup = BeautifulSoup(html, 'html.parser')
    for el in soup.select(
        'h1, h2, h3, h4, h5, h6, .rbt-media-row, .tooltip-container, .tooltip, .tooltip2, '
        '.touch-indicator, a.sdfootnoteanc, sup, .verse_ref, .note-location, img, figure, script, style'
    ):
        el.decompose()
    # only a new block or line parts two words: "<span>God</span>'s" is one
    for el in soup.find_all(['br', 'p', 'div', 'li']):
        el.insert_before(' ')
        el.insert_after(' ')
    text = re.sub(r'\s+', ' ', soup.get_text())
    return re.sub(r'\s+([,.;:!?])', r'\1', text).strip()


def share_signs(blocks):
    """[{'id', 'title', 'kind', 'url'}] for the picture and video blocks of a verse page."""
    from search import signs

    found, seen = [], set()
    for block in blocks:
        for sign in signs.extract_signs(block):
            sid = signs.sign_id(sign['url'])
            if sid not in seen:
                seen.add(sid)
                found.append({'id': sid, 'title': sign['title'], 'kind': sign['kind'],
                              'url': re.sub(r'^http:', 'https:', sign['url'])})
    return found


def card_path(slug, chapter, verse, sid, text, plain=False):
    """The card's address. The ?v= changes with the verse's text, so an edited verse gets a new card."""
    version = format(zlib.crc32((text or '').encode('utf-8')), 'x')
    return f"/signs/card/{slug}/{chapter}/{verse}/{sid or 'verse'}{'-plain' if plain else ''}.jpg?v={version}"


def verse_for_card(slug, chapter, verse):
    """(reference, text) for a verse, or None when there is no such verse with a translation."""
    from search import signs

    position = next((i for i, book in enumerate(signs.books()) if book['slug'] == slug), None)
    if position is None:
        return None
    html = signs._fetch_verses([(position, chapter, verse)]).get((position, chapter, verse))
    if not html:
        return None
    return f"{signs.books()[position]['name']} {chapter}:{verse}", plain_verse_text(html)


@lru_cache(maxsize=64)
def _font(size, weight):
    from PIL import ImageFont

    font = ImageFont.truetype(FONT, size)
    font.set_variation_by_axes([weight])
    return font


def _wrap(text, font, width):
    lines, line = [], ''
    for word in text.split():
        longer = f'{line} {word}'.strip()
        if line and font.getlength(longer) > width:
            lines.append(line)
            line = word
        else:
            line = longer
    return lines + [line] if line else lines


def _fit(text, width, height, sizes):
    """(font, line height, lines): the largest size whose lines fit; the smallest, cut, if none does."""
    for size in sizes:
        font, step = _font(size, 600), round(size * 1.16)
        lines = _wrap(text, font, width)
        if len(lines) * step <= height:
            return font, step, lines
    lines = lines[:max(1, height // step)]
    while lines[-1] and font.getlength(lines[-1] + '…') > width:
        lines[-1] = lines[-1].rpartition(' ')[0]
    lines[-1] = lines[-1].rstrip(' ,;:') + '…'
    return font, step, lines


def _spaced(draw, x, y, text, font, fill, gap):
    for letter in text:
        draw.text((x, y), letter, font=font, fill=fill)
        x += font.getlength(letter) + gap


def draw_card(reference='', text='', picture=None):
    """JPEG bytes. `picture` is the sign's thumbnail as image bytes, or None for the words alone."""
    from PIL import Image, ImageDraw

    width, height = SIZE
    card = Image.new('RGB', SIZE, PAPER)
    draw = ImageDraw.Draw(card)
    draw.rectangle((16, 16, width - 17, height - 17), outline=RULE, width=2)
    text = re.sub(r'\s+([,.;:!?])', r'\1', re.sub(r'\s+', ' ', _HEBREW.sub(' ', text))).strip()
    words = bool(reference or text)

    left, right = 90, width - 90
    if picture:
        sign = Image.open(io.BytesIO(picture)).convert('RGB')
        box = 510
        scale = min(box / sign.width, box / sign.height)
        sign = sign.resize((round(sign.width * scale), round(sign.height * scale)), Image.LANCZOS)
        x = (56 + (box - sign.width) // 2) if words else (width - sign.width) // 2
        y = (height - sign.height) // 2 if words else 40
        mask = Image.new('L', sign.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, sign.width - 1, sign.height - 1), 22, fill=255)
        card.paste(sign, (x, y), mask)
        draw.rounded_rectangle((x, y, x + sign.width - 1, y + sign.height - 1), 22, outline=RULE, width=2)
        left, right = 612, width - 56

    small = _font(24, 700)
    if words:
        title = _font(46, 700)
        body, step, lines = _fit(text, right - left, 380, range(56, 27, -2)) if text else (title, 0, [])
        block = 72 + len(lines) * step
        y = max(52, (height - 40 - block) // 2)
        draw.text((left, y), reference, font=title, fill=GOLD)
        for i, line in enumerate(lines):
            draw.text((left, y + 72 + i * step), line, font=body, fill=INK)
        _spaced(draw, left, height - 74, SITE_LINE, small, GOLD, 3)
    else:
        length = sum(small.getlength(c) + 3 for c in SITE_LINE)
        _spaced(draw, (width - length) / 2, height - 62, SITE_LINE, small, GOLD, 3)

    out = io.BytesIO()
    card.save(out, 'JPEG', quality=86, optimize=True)
    return out.getvalue()
