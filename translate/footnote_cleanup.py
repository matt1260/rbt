"""
Normalise NT footnote HTML into one clean, consistent form.

Footnotes were written over years with different tools (TinyMCE, the add-footnote form,
copy-paste from Word, ChatGPT, Gemini, Logeion, a browser translation extension), so the
same kinds of content are marked up in many ways. This module turns any footnote into:

- block content as <p>, <ul>/<ol>/<li>, <h3>/<h4>, <blockquote>, <table>, <figure>, <img>
  (no loose top-level text, no layout <div>s, no empty paragraphs);
- an optional title as <p><span class="footnote_header">…</span></p>, first; a title-styled
  line further down is a section heading, <h3>, and so is a paragraph that is one short
  bold phrase; <h1>/<h2> become <h3> and <h5>/<h6> <h4> (static/rbt-notes.css styles them);
- a picture on a line of its own as <figure><img></figure> (centred);
- <strong>/<em> for bold and italic, <a> links, <br> only inside a paragraph;
- Hebrew and Greek words marked <span class="hebrew"> / <span class="greek"> instead of
  inline font sizes and families, so pages style them consistently;
- no per-element "rbt_footnote" classes: pages style footnote text by where it is shown.

Inline formatting that carries meaning is kept: colour (shades of the two RBT colours,
magenta and blue, become exactly #ff00aa and blue), indentation (padding-left), small caps,
alignment, links, tables and images. Rendered maths (KaTeX) is left untouched
and flagged for review. Nothing changes the wording: normalize() reports whether the
visible text differs (it should not) so a caller can refuse such changes.
"""
import functools
import re
from urllib.parse import unquote_plus
import warnings
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Comment, MarkupResemblesLocatorWarning, NavigableString, Tag

# A one-line note that happens to look like a URL or file name is still a note.
warnings.filterwarnings('ignore', category=MarkupResemblesLocatorWarning)

# Classes with a meaning on the site; every other class is dropped.
KEEP_CLASSES = {
    'footnote_header', 'hebrew', 'greek', 'hayah', 'sun-icon', 'poetry-indent', 'last_center',
    'tooltip-container', 'tooltip', 'tooltip2', 'touch-indicator', 'sdfootnoteanc',
    'hebrew-header', 'greek-header', 'fn-cite', 'img-center', 'paleoheb',
}
RENAME_CLASSES = {'hebrew_footnote': 'hebrew', 'greek2': 'greek', 'heb': 'hebrew', 'hebrew2': 'hebrew',
                  'hebrew3': 'hebrew', 'Hebrew': 'hebrew', 'Hb': 'hebrew', 'he_GHG': 'hebrew',
                  'grkTextTag': 'greek'}

# The RBT colours: every shade pasted or picked over the years becomes one of the two.
MAGENTA = '#ff00aa'
BLUE = 'blue'
COLOR_ALIASES = {
    '#ff00aa': MAGENTA, 'rgb(255, 0, 170)': MAGENTA, '#fb37bb': MAGENTA, '#d426c9': MAGENTA,
    '#ff00ff': MAGENTA, '#e01acc': MAGENTA, 'magenta': MAGENTA, 'fuchsia': MAGENTA,
    'blue': BLUE, '#1857ff': BLUE, 'rgb(5, 0, 196)': BLUE, '#1137ce': BLUE, '#0000ff': BLUE,
    'rgb(0, 0, 255)': BLUE,
}
HEADING_LEVELS = {'h1': 'h3', 'h2': 'h3', 'h5': 'h4', 'h6': 'h4'}
PSEUDO_HEADING_MAX = 90  # a bold-only paragraph up to this long reads as a heading

# Runs of Hebrew / Greek in running text (words joined by spaces, maqaf, hyphens or slashes).
_HEB = '\u0591-\u05F4\uFB1D-\uFB4F'
HEBREW_RUN_RE = re.compile(f'[{_HEB}](?:[{_HEB}\\s\\-/]*[{_HEB}])?')
_GRK = '\u0370-\u03FF\u1F00-\u1FFF'
GREEK_RUN_RE = re.compile(f'[{_GRK}]{{2,}}(?:[\\s\\-·,]+[{_GRK}]{{2,}})*')
SCRIPT_HOSTS = {'hebrew', 'greek', 'hebrew-header', 'greek-header', 'hayah', 'paleoheb'}
# A short line ending a quotation that names its source.
CITATION_RE = re.compile(r'\d+:\d+|\bRBT\b|Gesenius|\bBDB\b|Strong|\bLXX\b|Septuagint|F(?:ue|ü)rst|Jastrow|Josephus|'
                         r'Philo|Talmud|Midrash|Rashi|Targum|Lexicon|Dictionary|Concordance', re.IGNORECASE)
QUOTE_OPENERS = ('“', '"', '‘', "'", '«')

# Inline style properties with a meaning; the rest (fonts, sizes, spacing, positioning,
# backgrounds pasted from other pages) are dropped.
KEEP_STYLE = {'color', 'text-align', 'padding-left', 'font-style', 'font-weight', 'font-variant',
              'text-decoration', 'vertical-align', 'list-style-type'}
KEEP_STYLE_SIZED = {'width', 'height', 'border', 'border-collapse', 'border-width', 'border-style',
                    'border-color', 'text-align', 'vertical-align', 'color', 'padding-left'}
SIZED_TAGS = {'img', 'table', 'td', 'th', 'col', 'video', 'iframe'}

KEEP_ATTRS = {'class', 'style', 'href', 'target', 'rel', 'title', 'src', 'alt', 'width', 'height',
              'colspan', 'rowspan', 'start', 'type', 'controls', 'autoplay', 'muted',
              'loop', 'playsinline', 'allowfullscreen', 'frameborder'}

BLOCK_TAGS = {'p', 'ul', 'ol', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'table',
              'thead', 'tbody', 'tfoot', 'tr', 'td', 'th', 'div', 'section', 'hr', 'figure',
              'center', 'pre'}
TOP_BLOCKS = {'p', 'ul', 'ol', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'table', 'hr',
              'figure', 'pre', 'img', 'video', 'iframe'}
MEDIA_TAGS = {'img', 'video', 'iframe', 'audio', 'source', 'hr'}
LAYOUT_TAGS = {'div', 'section', 'center', 'article', 'aside', 'header', 'footer', 'main', 'nav'}

ICON_CLASS_RE = re.compile(r'^fa[srbl]?$|^fa-')  # Font Awesome icons (e.g. the touch hint on images)
HEBREW_RE = re.compile('[\u0590-\u05FF]')
GREEK_RE = re.compile('[\u0370-\u03FF\u1F00-\u1FFF]')
LATIN_RE = re.compile('[A-Za-z]')
RELATIVE_UP_RE = re.compile(r'^(?:\.\./)+')
NEW_TAB_RE = re.compile(r'^https://(?:www\.realbible\.tech/|read\.realbible\.tech/lexicon/)')
OLD_READER_RE = re.compile(r'^(?:edit/)?\?book=(?P<book>[^&]+)&(?:amp;)?chapter=(?P<chapter>\d+)(?:&(?:amp;)?verse=(?P<verse>\d+))?')


@dataclass
class Result:
    html: str
    changes: list = field(default_factory=list)  # human-readable, one entry per kind
    text_changed: bool = False                    # visible wording differs: do not apply blindly
    review: list = field(default_factory=list)    # things a person should look at

    @property
    def changed(self):
        return bool(self.changes)


def _is_junk(tag):
    """Markup a browser extension injected into the page while the note was being edited."""
    if not isinstance(tag, Tag):
        return False
    if (tag.get('id') or '').startswith('simple-translate'):
        return True
    return any(cls.startswith('simple-translate') for cls in tag.get('class', []))


def visible_text(html):
    """The words a reader sees, whitespace collapsed (junk the editor never showed excluded)."""
    soup = BeautifulSoup(html or '', 'html.parser')
    for el in soup.find_all(_is_junk):
        el.decompose()
    for el in soup.find_all(['script', 'style']):
        el.decompose()
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    return re.sub(r'\s+', ' ', soup.get_text(' ').replace('\xa0', ' ')).strip()


def _letters(html):
    """visible_text without any whitespace: what wording comparisons use (tag boundaries and
    spacing are not wording)."""
    return re.sub(r'\s+', '', visible_text(html))


def _words(html):
    """The note's words in order: like _letters, but a lost or added word break (were made →
    weremade) counts too. Blocks and line breaks separate words; inline tags don't."""
    soup = BeautifulSoup(html or '', 'html.parser')
    for el in soup.find_all(_is_junk):
        el.decompose()
    for el in soup.find_all(['script', 'style']):
        el.decompose()
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for el in soup.find_all(list(BLOCK_TAGS | {'br', 'img', 'figure', 'figcaption'})):
        el.insert_after(' ')
        el.insert_before(' ')
    return soup.get_text('').replace('\xa0', ' ').split()


def _has_content(tag):
    if tag.find(MEDIA_TAGS):
        return True
    return bool(tag.get_text().replace('\xa0', ' ').strip())


def _style_dict(style):
    out = {}
    for decl in (style or '').split(';'):
        if ':' in decl:
            key, _, value = decl.partition(':')
            key, value = key.strip().lower(), value.strip()
            if key and value:
                out[key] = value
    return out


def _style_str(d):
    return '; '.join(f'{k}: {v}' for k, v in d.items()) + (';' if d else '')


def _script_class(text):
    if HEBREW_RE.search(text) and not LATIN_RE.search(text):
        return 'hebrew'
    if GREEK_RE.search(text) and not HEBREW_RE.search(text) and len(LATIN_RE.findall(text)) <= 2:
        return 'greek'
    return None


def relative_link_target(href):
    """
    The full address of a link written relative to the old WordPress pages ("../../x/"):
    a lexicon scan (../lexicon/fuerst/….jpg) is the reader's scan viewer; an old reader address
    (../?book=Genesis&chapter=3&verse=10, ../edit/?book=…) the reader's page for that verse or
    chapter; anything else an article on www.realbible.tech.
    """
    rest = RELATIVE_UP_RE.sub('', href)
    if rest.startswith('lexicon/'):
        return 'https://read.realbible.tech/' + rest
    m = OLD_READER_RE.match(rest)
    if m:
        book = re.sub(r'\s+', '-', unquote_plus(m.group('book')).strip().lower())
        path = f"{book}/{m.group('chapter')}/" + (f"{m.group('verse')}/" if m.group('verse') else '')
        return 'https://read.realbible.tech/' + path
    return 'https://www.realbible.tech/' + rest


def _kids(tag):
    """A tag's children without whitespace-only text."""
    return [k for k in tag.contents if not (isinstance(k, NavigableString) and not k.strip())]


def _lone_image(block):
    """The single picture a block holds when it holds nothing else (spaces and line breaks
    aside), or None."""
    images = block.find_all('img')
    if len(images) != 1 or block.find(['video', 'iframe', 'table', 'audio']):
        return None
    if block.get_text().replace('\xa0', ' ').strip():
        return None
    return images[0]


def _centred_image(img):
    style = _style_dict(img.get('style'))
    return (style.get('display') == 'block' or 'aligncenter' in img.get('class', [])
            or (style.get('margin-left') == 'auto' and style.get('margin-right') == 'auto'))


def _color(value):
    key = re.sub(r'\s*,\s*', ', ', (value or '').strip().lower())
    return COLOR_ALIASES.get(key, value)


def _bold_phrase(p):
    """The <strong> of a paragraph that is nothing but one short bold phrase (a heading
    written as bold text), or None. A phrase ending like a sentence or a lead-in (. , ; :),
    or one without Latin letters (a set-off Hebrew word), is not a heading."""
    kids = _kids(p)
    if len(kids) != 1 or not isinstance(kids[0], Tag) or kids[0].name != 'strong':
        return None
    if kids[0].find(list(BLOCK_TAGS | MEDIA_TAGS)) or kids[0].find('br'):
        return None
    text = re.sub(r'\s+', ' ', p.get_text(' ').replace('\xa0', ' ')).strip()
    if not (2 < len(text) <= PSEUDO_HEADING_MAX) or text.endswith(('.', ',', ';', ':')) or not LATIN_RE.search(text):
        return None
    return kids[0]


def _wholly_em(p):
    kids = _kids(p)
    return bool(kids) and all(isinstance(k, Tag) and k.name == 'em' for k in kids)


def _indented(el):
    return isinstance(el, Tag) and el.name == 'p' and 'padding-left' in _style_dict(el.get('style')) \
        and not el.find(list(MEDIA_TAGS))


def normalize(html):
    """Normalise one footnote. Returns a Result; Result.html is unchanged when nothing applies."""
    original = html or ''
    soup = BeautifulSoup(original, 'html.parser')
    changes = {}

    def note(kind, n=1):
        changes[kind] = changes.get(kind, 0) + n

    review = []

    # Rendered maths: leave its markup alone (it renders from its own spans). Tracked by
    # id(): a bs4 Tag hashes by serialising itself, which made set lookups quadratic.
    protected = set()
    for el in soup.find_all(class_=re.compile(r'^katex')):
        if not any(id(p) in protected for p in el.parents):
            protected.add(id(el))
    if protected:
        review.append('contains rendered maths (KaTeX); its markup was left as is')

    def is_protected(el):
        if not protected or el is None:
            return False
        return id(el) in protected or any(id(p) in protected for p in el.parents)

    # 1. Junk: browser-extension pop-ups, comments, Word's <o:p>, scripts.
    for el in soup.find_all(_is_junk):
        el.decompose()
        note('removed a browser translation pop-up pasted into the note')
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
        note('removed HTML comments')
    for el in soup.find_all(['script', 'style', 'meta', 'link']):
        el.decompose()
        note('removed scripts/styles')
    for el in soup.find_all(lambda t: isinstance(t, Tag) and ':' in t.name):
        el.unwrap()
        note('removed Word markup')

    # 2. Tags: <b>/<i> → <strong>/<em>; <font> unwrapped.
    for el in soup.find_all(['b', 'i']):
        if is_protected(el) or any(c.startswith('fa') for c in el.get('class', [])):
            continue
        el.name = 'strong' if el.name == 'b' else 'em'
        note('<b>/<i> → <strong>/<em>')
    for el in soup.find_all('font'):
        el.unwrap()
        note('removed <font> tags')
    # Underlining a link that is underlined anyway.
    for el in soup.find_all('u'):
        kids = _kids(el)
        if not is_protected(el) and ((len(kids) == 1 and isinstance(kids[0], Tag) and kids[0].name == 'a')
                                     or (el.parent is not None and el.parent.name == 'a' and len(_kids(el.parent)) == 1)):
            el.unwrap()
            note('removed underlining around links')

    # 2b. Hebrew pasted from Word carries a language tag (lang="ar-SA") instead of a class.
    for el in soup.find_all(attrs={'lang': True}):
        if not is_protected(el) and el.name == 'span' and _script_class(el.get_text()) == 'hebrew' \
                and 'hebrew' not in el.get('class', []):
            el['class'] = el.get('class', []) + ['hebrew']
            note('language-tagged Hebrew → class "hebrew"')

    # 2c. A picture on a line of its own becomes a centred <figure>; a centred picture within
    # text keeps its centring as a class (its inline style goes in step 3).
    for img in list(soup.find_all('img')):
        if img.parent is None or is_protected(img) or img.find_parent(['figure', 'table']) \
                or img.find_parent(class_=re.compile(r'^tooltip')):
            continue
        top = img
        while top.parent is not None and top.parent is not soup:
            top = top.parent
        media = img.parent if (img.parent is not None and img.parent.name == 'a' and len(_kids(img.parent)) == 1) else img
        if top is img or (top.name in ('p', 'center', 'div') and _lone_image(top) is img):
            figure = soup.new_tag('figure')
            top.insert_before(figure)
            figure.append(media.extract())
            if top is not media and top.parent is not None:
                top.decompose()
            note('pictures on their own line → centered figures')
        elif _centred_image(img) and 'img-center' not in img.get('class', []):
            img['class'] = img.get('class', []) + ['img-center']
            note('centered pictures within text keep their centering')

    # 3. Attributes, classes and inline styles.
    for el in soup.find_all(True):
        if is_protected(el):
            continue
        for attr in list(el.attrs):
            if attr not in KEEP_ATTRS:
                del el[attr]
                note('removed editor/paste attributes (data-*, id, dir…)')
        classes = el.get('class', [])
        if classes:
            kept = []
            for cls in classes:
                cls = RENAME_CLASSES.get(cls, cls)
                if (cls in KEEP_CLASSES or ICON_CLASS_RE.match(cls)) and cls not in kept:
                    kept.append(cls)
            if 'rbt_footnote' in classes:
                note('removed rbt_footnote classes')
            if [c for c in classes if c != 'rbt_footnote' and RENAME_CLASSES.get(c, c) not in KEEP_CLASSES and not ICON_CLASS_RE.match(c)]:
                note('removed classes pasted from other sites')
            if [c for c in classes if c in RENAME_CLASSES]:
                note('hebrew_footnote/greek2 → hebrew/greek')
            if kept:
                el['class'] = kept
            else:
                del el['class']
        if el.get('style') is not None:
            style = _style_dict(el['style'])
            keep = KEEP_STYLE_SIZED if el.name in SIZED_TAGS else KEEP_STYLE
            # A Hebrew or Greek word set in its own size or font becomes a hebrew/greek span.
            if el.name == 'span' and ({'font-size', 'font-family'} & set(style)):
                script = _script_class(el.get_text())
                if script and script not in el.get('class', []):
                    el['class'] = el.get('class', []) + [script]
                    note(f'sized/fonted {script} words → class "{script}"')
            dropped = [k for k in style if k not in keep]
            if dropped:
                note('removed pasted fonts, sizes and layout styles')
                style = {k: v for k, v in style.items() if k in keep}
            if style.get('font-variant', '').lower() == 'normal':
                style.pop('font-variant')
            if 'color' in style and _color(style['color']) != style['color']:
                style['color'] = _color(style['color'])
                note('colors → the two RBT colors (#ff00aa, blue)')
            if style:
                el['style'] = _style_str(style)
            else:
                del el['style']

    # 3b. A "hebrew" span around running text (English, or a translation of it) sets the prose
    # in the Hebrew face at 1.2× its size, and 1.44× when nested in another. Neither is a
    # Hebrew word: the class goes (step 4 unwraps a span left with nothing) and step 7e marks
    # the Hebrew words inside again.
    for el in soup.find_all('span', class_='hebrew'):
        if is_protected(el):
            continue
        other_letters = any(ch.isalpha() and not HEBREW_RE.match(ch) for ch in el.get_text())
        nested = any(isinstance(p, Tag) and p.name == 'span' and 'hebrew' in p.get('class', []) for p in el.parents)
        if other_letters or nested:
            kept = [c for c in el.get('class', []) if c != 'hebrew']
            if kept:
                el['class'] = kept
            else:
                del el['class']
            note('running text taken out of Hebrew spans')

    # 3c. Links written relative to the old WordPress pages ("../../mighty-ones/") lead nowhere
    # on the reader, where notes are shown now (relative_link_target).
    for a in soup.find_all('a', href=RELATIVE_UP_RE):
        if not is_protected(a):
            a['href'] = relative_link_target(a['href'])
            note('relative links → full addresses')
    # 3d. Links that leave the reader (articles on www.realbible.tech, the lexicon scan viewer)
    # open in a new tab, so the reader keeps its place.
    for a in soup.find_all('a', href=NEW_TAB_RE):
        if not is_protected(a) and a.get('target') != '_blank':
            a['target'] = '_blank'
            a['rel'] = 'noopener'
            note('article and lexicon links open in a new tab')

    # 4. Unwrap spans that no longer carry anything (e.g. the old <span class="rbt_footnote">).
    for el in soup.find_all('span'):
        if not is_protected(el) and not el.attrs:
            el.unwrap()
            note('unwrapped empty <span>s')

    # 4b. A title written as two or more title spans side by side is one title.
    for el in list(soup.find_all('span', class_='footnote_header')):
        if el.parent is None or is_protected(el):
            continue
        while True:
            gap, nxt = [], el.next_sibling
            # Between the pieces: spaces, or a separator such as ⇒ or > (Son/Daughter⇒Builder).
            while isinstance(nxt, NavigableString) and not isinstance(nxt, Comment) \
                    and re.fullmatch(r'[\s\xa0⇒→>»|/·•–—-]*', str(nxt)):
                gap.append(nxt)
                nxt = nxt.next_sibling
            if not (isinstance(nxt, Tag) and nxt.name == 'span' and nxt.get('class') == el.get('class')
                    and nxt.get('style') == el.get('style')):
                break
            for g in gap:
                el.append(g.extract())
            for k in list(nxt.contents):
                el.append(k.extract())
            nxt.decompose()
            note('joined title lines split into pieces')

    # 5. Layout boxes (<div>, <section>, <aside>…): a box of inline content becomes a
    # paragraph, otherwise unwrap. Left in place, a box the parser doesn't count as a block
    # (e.g. <aside>) would be wrapped in a <p> by step 9, which browsers split apart.
    for el in soup.find_all(LAYOUT_TAGS):
        if is_protected(el) or 'tooltip-container' in el.get('class', []) or 'tooltip' in el.get('class', []) \
                or 'tooltip2' in el.get('class', []) or 'sun-icon' in el.get('class', []):
            continue
        if el.find(BLOCK_TAGS - LAYOUT_TAGS) or el.find(LAYOUT_TAGS - {'center'}):
            el.unwrap()
        else:
            el.name = 'p'
        note('replaced layout <div>s')

    # 6. A list item holding a single paragraph: just the item (consistent list spacing).
    for li in soup.find_all('li'):
        kids = [k for k in li.contents if not (isinstance(k, NavigableString) and not k.strip())]
        if len(kids) == 1 and isinstance(kids[0], Tag) and kids[0].name == 'p' and not kids[0].attrs:
            kids[0].unwrap()
            note('unwrapped paragraphs inside list items')

    # 7. Paragraphs split at a double line break; trailing line breaks dropped.
    for p in list(soup.find_all('p')):
        if is_protected(p):
            continue
        parts, current, run = [], [], []
        for child in list(p.contents):
            if isinstance(child, Tag) and child.name == 'br':
                run.append(child)
                continue
            if isinstance(child, NavigableString) and not child.strip() and run:
                run.append(child)
                continue
            brs = [r for r in run if isinstance(r, Tag)]
            if len(brs) >= 2:
                parts.append(current)
                current = []
            else:
                current.extend(run)
            run = []
            current.append(child)
        parts.append(current)  # trailing <br>s (in `run`) are dropped
        if any(isinstance(r, Tag) for r in run):
            note('removed trailing line breaks')
        if len(parts) > 1:
            note('split paragraphs at double line breaks')
            for i, nodes in enumerate(parts):
                new_p = soup.new_tag('p', attrs=dict(p.attrs))
                for n in nodes:
                    new_p.append(n.extract())
                p.insert_before(new_p)
            p.decompose()
        elif run:
            for r in run:
                r.extract()

    # 7b. A line break ending a block, however deep (e.g. inside the heading span), shows nothing.
    for block in soup.find_all(['p', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'td', 'th']):
        if is_protected(block):
            continue
        while True:
            last = None
            for node in reversed(list(block.descendants)):
                if isinstance(node, NavigableString) and not isinstance(node, Comment):
                    if node.strip():
                        break
                    continue
                if isinstance(node, Tag) and node.name == 'br':
                    last = node
                    break
                if isinstance(node, Tag) and (node.name in MEDIA_TAGS):
                    break
            if last is None:
                break
            last.decompose()
            note('removed trailing line breaks')

    # 7c. Headings: <h3> sections and <h4> subsections; the title line only at the top.
    for el in soup.find_all(list(HEADING_LEVELS)):
        if not is_protected(el):
            el.name = HEADING_LEVELS[el.name]
            note('headings → h3 (sections) / h4 (subsections)')
    tops = [n for n in soup.contents if isinstance(n, Tag) and _has_content(n)]
    for i, top in enumerate(tops):
        if top.name != 'p' or is_protected(top):
            continue
        header = top.find('span', class_='footnote_header')
        if header is not None:
            rest = [k for k in _kids(top) if k is not header and not (isinstance(k, Tag) and k.name == 'br')]
            rest_text = ' '.join(k.get_text(' ') if isinstance(k, Tag) else str(k) for k in rest).strip()
            if i == 0 and rest and _kids(top)[0] is header and len(rest_text) <= 40 and not rest_text.endswith('.') \
                    and not any(isinstance(k, Tag) and k.find(list(MEDIA_TAGS)) for k in rest):
                # A title written in pieces (Evil-one + a coloured ⇒Ruined-one, or a Hebrew word
                # after it): the pieces are all title.
                for k in list(top.contents):
                    if k is not header:
                        header.append(k.extract())
                note('title written in pieces joined')
            elif i == 0 and rest and _kids(top)[0] is header:
                # The title line runs straight into the text: give the text its own paragraph.
                body = soup.new_tag('p')
                for k in list(top.contents):
                    if k is not header:
                        body.append(k.extract())
                top.insert_after(body)
                note('title line separated from the text after it')
            elif i > 0 and not rest:
                heading = soup.new_tag('h3')
                for k in list(header.contents):
                    heading.append(k.extract())
                top.replace_with(heading)
                note('title lines further down → section headings (h3)')
            continue
        strong = _bold_phrase(top) if not top.attrs and i < len(tops) - 1 else None
        if strong is not None and tops[i + 1].name in ('p', 'ul', 'ol', 'blockquote', 'table', 'figure'):
            if i == 0:
                title = soup.new_tag('span', attrs={'class': ['footnote_header']})
                for k in list(strong.contents):
                    title.append(k.extract())
                strong.replace_with(title)
                note('a bold first line → the title line')
            else:
                heading = soup.new_tag('h3')
                for k in list(strong.contents):
                    heading.append(k.extract())
                top.replace_with(heading)
                note('bold one-line paragraphs → section headings (h3)')

    # 7d. Indented lines that quote a source become a quotation (static/rbt-notes.css draws
    # it); a short last line naming the source becomes its citation. Indented lines that
    # are not quotations (set-off Hebrew examples) stay as they are.
    top_level = [n for n in soup.contents if isinstance(n, Tag)]
    i = 0
    while i < len(top_level):
        if not _indented(top_level[i]) or is_protected(top_level[i]):
            i += 1
            continue
        j = i
        while j + 1 < len(top_level) and _indented(top_level[j + 1]) and top_level[j + 1].previous_sibling is not None:
            j += 1
        run = top_level[i:j + 1]

        def is_cite(p):
            t = p.get_text(' ').replace('\xa0', ' ').strip()
            return len(t) <= 80 and bool(CITATION_RE.search(t)) and not _wholly_em(p) \
                and (t.startswith('(') or not t.startswith(QUOTE_OPENERS))

        cites = [p for p in run[1:] if is_cite(p)]
        body = [p for p in run if p not in cites]
        texts = [p.get_text(' ').replace('\xa0', ' ').strip() for p in body]
        quote_like = bool(body) and bool(LATIN_RE.search(' '.join(texts))) and (
            bool(cites) or any(t.startswith(QUOTE_OPENERS) for t in texts) or all(_wholly_em(p) for p in body))
        if quote_like:
            quote = soup.new_tag('blockquote')
            run[0].insert_before(quote)
            for p in run:
                style = _style_dict(p.get('style'))
                style.pop('padding-left', None)
                if style:
                    p['style'] = _style_str(style)
                elif p.get('style') is not None:
                    del p['style']
                if p in cites:
                    p['class'] = p.get('class', []) + ['fn-cite']
                quote.append(p.extract())
            note('indented quotations → quotation blocks')
        i = j + 1

    # A paragraph of its own that is a quotation followed by its reference
    # (“…” Ezekiel 27:26) is a quotation block too.
    for p in [n for n in soup.contents if isinstance(n, Tag) and n.name == 'p' and not n.attrs]:
        text = p.get_text(' ').replace('\xa0', ' ').strip()
        close = max(text.rfind('”'), text.rfind('"'))
        if not text.startswith(('“', '"')) or close < 20 or p.find(list(MEDIA_TAGS)) or is_protected(p):
            continue
        tail = text[close + 1:].strip()
        if tail and len(tail) <= 45 and CITATION_RE.search(tail) and len(text) <= 1200:
            quote = soup.new_tag('blockquote')
            p.insert_before(quote)
            quote.append(p.extract())
            note('quotations with their reference → quotation blocks')

    # 7e. Every Hebrew and Greek word in running text is marked, so all of them look alike
    # (only some were, by hand or by the Word paste).
    def in_script_host(node):
        for parent in node.parents:
            if parent is None or parent is soup:
                return False
            if set(parent.get('class', [])) & SCRIPT_HOSTS or parent.name in ('script', 'style', 'pre', 'code'):
                return True
        return False

    for text in list(soup.find_all(string=True)):
        if isinstance(text, Comment) or text.parent is None or is_protected(text.parent) or in_script_host(text):
            continue
        value = str(text)
        pieces, last = [], 0
        for m in sorted(list(HEBREW_RUN_RE.finditer(value)) + list(GREEK_RUN_RE.finditer(value)), key=lambda m: m.start()):
            if m.start() < last:
                continue
            pieces.append(value[last:m.start()])
            span = soup.new_tag('span', attrs={'class': ['hebrew' if HEBREW_RE.match(m.group(0)[0]) else 'greek']})
            span.string = m.group(0)
            pieces.append(span)
            last = m.end()
        if not pieces:
            continue
        # A span whose whole text is the run already marks it: add the class there instead.
        parent = text.parent
        if len(pieces) == 2 and pieces[0] == '' and last == len(value) and parent.name == 'span' \
                and len(parent.contents) == 1 and not (set(parent.get('class', [])) & (SCRIPT_HOSTS | {'footnote_header'})):
            parent['class'] = parent.get('class', []) + pieces[1]['class']
            note('marked Hebrew and Greek words')
            continue
        pieces.append(value[last:])
        for piece in pieces:
            if isinstance(piece, Tag):
                text.insert_before(piece)
            elif piece:
                text.insert_before(NavigableString(piece))
        text.extract()
        note('marked Hebrew and Greek words')

    # 8. Empty headings, paragraphs and list items.
    for el in soup.find_all(['p', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'strong', 'em', 'span', 'blockquote']):
        if el.parent is None or is_protected(el):
            continue
        if not _has_content(el) and (el.name in ('p', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote')
                                     or not el.find('br')):
            header = el.find('span', class_='footnote_header') or 'footnote_header' in el.get('class', [])
            if el.name in ('strong', 'em', 'span') and re.search(r'[\s\xa0]', el.get_text()):
                # Formatting around nothing but a space (were<em> </em>made): the space stays.
                el.replace_with(NavigableString(' '))
            else:
                el.decompose()
            note('removed empty headers' if header else 'removed empty paragraphs')
    for el in soup.find_all(['ul', 'ol']):
        if not el.find('li'):
            el.decompose()
            note('removed empty paragraphs')

    # 9. Loose top-level inline content goes into paragraphs.
    run = []

    def flush():
        if any((isinstance(n, NavigableString) and n.strip()) or isinstance(n, Tag) for n in run):
            if any((isinstance(n, NavigableString) and n.strip()) or (isinstance(n, Tag) and n.name != 'br') for n in run):
                p = soup.new_tag('p')
                run[0].insert_before(p)
                for n in run:
                    p.append(n.extract())
                note('wrapped loose text in paragraphs')
            else:
                for n in run:
                    n.extract()
        run.clear()

    for node in list(soup.contents):
        if isinstance(node, Tag) and (node.name in TOP_BLOCKS or node.name in BLOCK_TAGS or 'tooltip-container' in node.get('class', [])):
            flush()
        elif isinstance(node, NavigableString) and not node.strip():
            if run:
                run.append(node)
        else:
            run.append(node)
    flush()

    # 10. Spacing: runs of spaces/non-breaking spaces collapse; blocks are trimmed.
    soup.smooth()  # unwrapped spans leave neighbouring text in separate fragments
    # Whitespace directly inside list/table containers never shows; dropping it all at once
    # keeps a single pass final (trimming items one level at a time exposed more of it).
    for container in soup.find_all(['ul', 'ol', 'table', 'thead', 'tbody', 'tfoot', 'tr']):
        if is_protected(container):
            continue
        for child in list(container.children):
            if isinstance(child, NavigableString) and not isinstance(child, Comment) and not child.strip():
                child.extract()
    nbsp_fixed = 0
    for text in soup.find_all(string=True):
        if isinstance(text, Comment) or is_protected(text.parent) or text.parent.name in ('pre', 'code'):
            continue
        new = re.sub(r'[ \xa0\t]*\xa0[ \xa0\t]*', lambda m: '\xa0' if m.group(0) == '\xa0' else ' ', str(text))
        new = re.sub(r' {2,}', ' ', new)
        if new != str(text):
            text.replace_with(new)
            nbsp_fixed += 1
    for block in soup.find_all(['p', 'li', 'h3', 'h4', 'h5', 'td', 'th', 'figcaption']):
        if is_protected(block):
            continue
        # Trim from each end until real text: a fragment emptied by trimming exposes the next.
        for from_start in (True, False):
            texts = [t for t in block.find_all(string=True) if not isinstance(t, Comment) and str(t)]
            for t in (texts if from_start else reversed(texts)):
                value = str(t)
                stripped = value.lstrip(' \xa0\r\n\t') if from_start else value.rstrip(' \xa0\r\n\t')
                if stripped != value:
                    t.replace_with(stripped)
                    nbsp_fixed += 1
                if stripped:
                    break
    if nbsp_fixed:
        note('tidied spaces and non-breaking spaces', nbsp_fixed)

    # 11. One block per line.
    blocks = [str(n).strip() for n in soup.contents if not (isinstance(n, NavigableString) and not n.strip())]
    clean = '\n'.join(blocks)
    if clean.strip() == original.strip():
        return Result(html=original, changes=[], review=review)

    # Whitespace-only differences (line breaks between blocks) are not worth a write.
    if re.sub(r'\s+', '', clean) == re.sub(r'\s+', '', original) and not changes:
        return Result(html=original, changes=[], review=review)

    text_changed = _letters(original) != _letters(clean) or _words(original) != _words(clean)
    if text_changed:
        review.append('the visible wording would change; check before applying')
    summary = [f'{k} ({n})' if n > 1 else k for k, n in changes.items()] or ['reformatted HTML']
    return Result(html=clean, changes=summary, text_changed=text_changed, review=review)


def normalize_html(html):
    """The normalised HTML only (for save paths)."""
    return normalize(html).html


@functools.lru_cache(maxsize=1024)
def normalize_cached(html):
    """normalize(), remembered per input (the clean-up page re-plans the same notes on every
    load). Bounded: the app container is short of memory. Callers must not modify the Result."""
    return normalize(html)
