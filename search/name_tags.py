"""
Names in the reader's texts: the RBT's translated name and the traditional one, tagged as a pair.

    <span class="rbt-name" style="color: blue;"><span class="name-rbt">Small One</span><span class="name-orig"> ("Paul")</span></span>

- .rbt-name holds the pair and its gender colour (blue masculine, #ff00aa feminine), so the reader's
  colour buttons keep working on it like on any other highlighted word.
- .name-orig keeps the space, brackets and quotes. With the tags taken out the text reads as it
  always has, Small One ("Paul"), for search, snippets, translation prompts and quoting.
- The Names button switches one class on the page (static/chapter-viewer.css and .js).

pair_html() writes a pair; tag_html() finds untagged ones, `rendering ("Original")`, and tags them.
Works on string offsets: everything outside the pair is left byte for byte.
"""
import re

COLOURS = {'m': 'color: blue;', 'f': 'color: #ff00aa;'}
_OPENQ = r'(?:["“”„«»‹›‘’]|&quot;|&ldquo;|&rdquo;|&laquo;|&raquo;|&bdquo;)'
_GAP = r'(?:<[^>]+>|\s|&nbsp;)*'
PAREN = re.compile(r'[(（](?:' + _GAP + r')' + _OPENQ + r'(?P<o>(?:<[^>]+>|[^()（）"“”„«»<])*?)' + _OPENQ + r'(?:' + _GAP + r')[)）]')
_TOKEN = re.compile(r'<!--.*?-->|<(/?)([a-zA-Z][\w-]*)([^>]*?)(/?)>', re.S)
_VOID = {'br', 'img', 'hr', 'input', 'source', 'wbr'}
_BLUE = re.compile(r'color[:=]\s*["\']?\s*(?:blue\b|#00f\b|#0000ff|rgb\(0, ?0, ?255\))', re.I)
_MAGENTA = re.compile(r'color[:=]\s*["\']?\s*(?:#ff00aa|#ff1493|#ff00ff|#ff32cc|rgb\(255, ?0, ?170\)|rgb\(255, ?20, ?147\)|'
                      r'rgb\(255, ?0, ?255\)|rgb\(255, ?50, ?204\)|magenta|fuchsia)', re.I)
_HEADINGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'sup', 'figcaption', 'script', 'style'}
_NOTE_CLASS = re.compile(r'class="[^"]*(?:\btooltip2?(?=[\s"])|\brbt-name\b|\bpp-media)')
_CLOSER = r'</(?:span|font|b|strong|em|i|u)>'
_PLAIN_SPAN = re.compile(r'\s*style="\s*color\s*:\s*[^;"]+;?\s*"\s*$|\s*color="[^"]+"\s*$', re.I)


def colour_of(attrs):
    return 'm' if _BLUE.search(attrs) else 'f' if _MAGENTA.search(attrs) else ''


def visible(html):
    text = re.sub(r'<[^>]+>', '', html).replace('&nbsp;', ' ').replace('\xa0', ' ').replace('&amp;', '&')
    return re.sub(r'\s+', ' ', text).strip()


def elements(html):
    """[(tag, attrs, open_start, open_end, close_start, close_end)] for each properly closed element."""
    stack, found = [], []
    for m in _TOKEN.finditer(html):
        tag = (m[2] or '').lower()
        if not tag or m[4] or tag in _VOID:
            continue
        if not m[1]:
            stack.append((tag, m[3], m.start(), m.end()))
            continue
        for i in range(len(stack) - 1, -1, -1):
            if stack[i][0] == tag:
                found.append(stack[i] + (m.start(), m.end()))
                del stack[i:]
                break
    return found


def balanced(fragment):
    depth = []
    for m in _TOKEN.finditer(fragment):
        tag = (m[2] or '').lower()
        if not tag or m[4] or tag in _VOID:
            continue
        if not m[1]:
            depth.append(tag)
        elif not depth or depth.pop() != tag:
            return False
    return not depth


def pair_html(rendering, original, gender=''):
    """The tagged pair. `original` is the text as shown after the rendering, brackets included."""
    style = f' style="{COLOURS[gender]}"' if gender in COLOURS else ''
    return (f'<span class="rbt-name"{style}><span class="name-rbt">{rendering}</span>'
            f'<span class="name-orig">{original}</span></span>')


def untagged(html):
    """
    Each `rendering ("Original")` that is not tagged yet, outside headings and pop-up notes:
    {start, end (of the bracket), original, before (visible text in front of it), span, gender}.
    `span` is the coloured element that ends right before the bracket, `around` the one that
    ends right after it: either one marks where the rendering starts.
    """
    if '(' not in html and '（' not in html:
        return
    els = elements(html)
    skip = [(x[2], x[5]) for x in els if x[0] in _HEADINGS or _NOTE_CLASS.search(x[1])]
    for m in PAREN.finditer(html):
        s, e = m.span()
        if any(a < s < b for a, b in skip) or re.search(r'<[^>]*$', html[:s]):
            continue
        gap = r'(?:<[^>]+>|\s|&nbsp;|\xa0)*'
        tail = re.search(gap + r'(?:<a\b[^>]*footnote[^>]*>\s*<sup>[^<]*</sup>\s*</a>)?' + gap + '$', html[max(0, s - 600):s]).start() + max(0, s - 600)
        ends = [x for x in els if tail <= x[4] and x[5] <= s and colour_of(x[1]) and visible(html[x[3]:x[4]])]
        span = min(ends, key=lambda x: x[2]) if ends else None
        around = None
        if not span:
            after = e + re.match(r'(?:</\w+>)*', html[e:]).end()
            holds = [x for x in els if colour_of(x[1]) and x[2] < s and e <= x[4] < after and visible(html[x[3]:s])]
            around = min(holds, key=lambda x: x[4] - x[3]) if holds else None
        mark = span or around
        yield {'start': s, 'end': e, 'original': visible(m['o']), 'span': span, 'around': around,
               'gender': colour_of(mark[1]) if mark else '',
               'marked': visible(html[mark[3]:min(mark[4], s)]) if mark else '',
               'before': _before(html, s, skip)}


def _before(html, s, skip):
    """The words in front of offset s; notes, headings and block ends count as a break (' | ')."""
    start = max(0, s - 700)
    out, at = [], start
    marks = [m.span() for m in re.finditer(r'<a\b[^>]*footnote[^>]*>\s*<sup>[^<]*</sup>\s*</a>', html[:s])]
    skip = [x for x in skip if not any(a <= x[0] and x[1] <= b for a, b in marks)]
    for a, b in sorted(x for x in skip if x[1] <= s and x[1] > start):
        if b > at:
            out += [html[at:max(at, a)], ' | ']
            at = b
    out.append(html[at:s])
    text = re.sub(r'</?(?:p|div|br|li|ul|ol|blockquote|hr)\b[^>]*>', ' | ', ''.join(out))
    return visible(re.sub(r'<a\b[^>]*footnote[^>]*>\s*<sup>[^<]*</sup>\s*</a>', '', text))


def region(html, end, phrase):
    """
    (a, b): the smallest slice of html before `end` that reads as `phrase` and has whole tags only,
    or None. Whitespace, closing tags and a footnote mark may stand between b and `end`.
    """
    b = end
    while True:                                             # step back over what separates the two
        m = (re.search(r'(?:\s|&nbsp;|\xa0)+$', html[:b])
             or (re.search(r'(?<=\w)[\'"’”!?,]+$', html[:b]) if not re.search(r'\W$', phrase) else None)
             or re.search(r'<a\b[^>]*footnote[^>]*>\s*<sup>[^<]*</sup>\s*</a>$', html[:b]))
        if not m:
            break
        b = m.start()
    want = phrase.replace(' ', '')
    a, got = b, ''
    while len(got) < len(want):
        m = re.search(r'(?:<[^>]+>|&\w+;|&#\d+;|[^<>])$', html[:a], re.S)
        if not m:
            return None
        a, piece = m.start(), m[0]
        if not piece.startswith('<'):
            got = visible(piece).replace(' ', '') + got
    if got != want:
        return None
    # take in opening tags whose closing tags are inside, or leave out closing tags at the end
    first, last = a, b
    while not balanced(html[first:last]):
        opened = re.search(r'<[a-zA-Z][^>]*>\s*$', html[:first])
        closed = re.search(r'\s*</\w+>\s*$', html[first:last])
        if opened and balanced(html[opened.start():last]):
            first = opened.start()
        elif closed and balanced(html[first:first + closed.start()]):
            return first, first + closed.start()
        elif opened:
            first = opened.start()
        elif closed:
            last = first + closed.start()
        else:
            return None
    return first, last


def unwrap_colour(fragment):
    """(inner, gender) of a fragment that is one plain coloured span; (fragment, '') otherwise."""
    gender = ''
    while True:
        m = re.match(r'<(span|font)([^>]*)>', fragment)
        if not m or not _PLAIN_SPAN.fullmatch(m[2]) or not colour_of(m[2]):
            return fragment, gender
        whole = [x for x in elements(fragment) if x[2] == 0 and x[5] == len(fragment)]
        if not whole:
            return fragment, gender
        gender = gender or colour_of(m[2])
        fragment = fragment[whole[0][3]:whole[0][4]]


def tag_pair(html, pair, phrase, gender=''):
    """html with this one pair tagged, or None when the tags around it cannot be kept whole."""
    s, e = pair['start'], pair['end']
    found = region(html, s, phrase)
    if not found:
        return None
    a, b = found
    # What stands between the two: spaces, a footnote mark (it goes behind the pair, where it
    # stays right whichever half shows), and closing tags of elements that
    # open before the rendering ("<span>the Praised Ones</span> (...)", the pair being "Praised
    # Ones"): the bracket then moves inside them.
    between = html[b:s]
    note = re.search(r'<a\b[^>]*footnote[^>]*>\s*<sup>[^<]*</sup>\s*</a>', between)
    rest = between.replace(note[0], '') if note else between
    closers = ''.join(re.findall(_CLOSER, rest))
    rest = re.sub(_CLOSER, '', rest)
    # 'What-is-he' ("Manna"): the closing quote goes behind the bracket, with the sentence
    quote = re.match(r'[\'"’”!?,]+', rest)
    if quote:
        rest, closers = rest[quote.end():], quote[0] + closers
    if not re.fullmatch(r'(?:\s|&nbsp;|\xa0)*', rest):
        return None
    rendering, own = unwrap_colour(html[a:b])
    trailing = re.search(r'(?:\s|&nbsp;|\xa0)*$', rendering)
    rendering, space = rendering[:trailing.start()], trailing[0]
    inside = any(x[2] < a and x[5] > b and colour_of(x[1]) for x in elements(html))
    if inside:
        gender = own                                        # the words around it carry the colour
    else:
        gender = own or gender
    bracket = re.sub(r'<[^>]+>', '', html[s:e])
    return html[:a] + pair_html(rendering, space + rest + bracket, gender) + (note[0] if note else '') + closers + html[e:]


def tag_html(html, choose=None):
    """
    (html, tagged, left): every untagged pair tagged, from the last to the first. choose(pair)
    returns (phrase, gender), or None to leave it; by default only pairs whose rendering is a
    coloured span are tagged, the span being the rendering.
    """
    tagged, left = [], []
    for pair in reversed(list(untagged(html or ''))):
        choice = choose(pair) if choose else ((pair['marked'], pair['gender']) if pair['span'] else None)
        new = tag_pair(html, pair, *choice) if choice and choice[0] else None
        (tagged if new else left).append((pair, choice))
        html = new or html
    return html, tagged[::-1], left[::-1]


def add_original(html, end, phrase, original, gender=''):
    """html with the rendering `phrase`, which ends at offset `end`, tagged and given its original; None if it cannot be."""
    found = region(html, end, phrase)
    while not found:                                        # the <span>Stone|</span>: take in the closing tag
        closing = re.match(r'</(?:span|font|b|strong|em|i|u)>', html[end:])
        if not closing:
            return None
        end += closing.end()
        found = region(html, end, phrase)
    a, b = found
    while True:                                             # the whole coloured span, when it holds nothing else
        opened = re.search(r'<(span|font)([^<>]*)>$', html[:a])
        if not (opened and html.startswith(f'</{opened[1]}>', b) and _PLAIN_SPAN.fullmatch(opened[2]) and colour_of(opened[2])):
            break
        a, b = opened.start(), b + len(opened[1]) + 3
    rendering, own = unwrap_colour(html[a:b])
    inside = any(x[2] < a and x[5] > b and colour_of(x[1]) for x in elements(html))
    return html[:a] + pair_html(rendering, f' ("{original}")', own if inside else own or gender) + html[b:]
