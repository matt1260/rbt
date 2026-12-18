"""
Proofread the RBT Hebrew literal of Genesis (genesis.html): the text in the reader's Literal panel.

What it changes, all mechanical and listed per verse (manage.py proof_genesis_literal):

- את: the accusative/"with" particle is written bare. Its vowel points were inconsistent
  (אֶת 765, את 172, אֵת 4); every standalone את loses them. Other Hebrew words are left alone.
- את-joins: "-אתRaised" (right-to-left typing slip) becomes "את-Raised"; "את- himself" loses the
  space; a note marker typed between the hyphen and the word ("את-¹himself") moves onto את.
- Quotation marks: the backtick (`) and the straight double quote become “ and ”, open or close
  by what is on either side. A mark that sits between two spaces or two letters is left and listed.
- Spaces: runs of spaces collapse to one (also across tags: "fish </font> of"); no space before
  a note marker ("front ¹ to" → "front¹ to") or before , ; : ? ! that ends a phrase; a space after
  a comma or semicolon glued to the next word ("Melchizedek,king").
- Dead note markers: a marker whose note does not exist (Gen-1-29-10 shows a stray "2").
- FIXES: a short list of by-hand corrections, each tied to its verse and exact old text.

Trailing spaces are kept: verses without <p> run on in the literal pane and those spaces are the
gap between them. Wording never changes except through FIXES; proof() checks that.
"""
import collections
import html as htmlmod
import re

HEB = 'א-ת'
POINTS = '֑-ׇ'
ET_RE = re.compile(rf'(?<![{HEB}{POINTS}])א[{POINTS}]*ת[{POINTS}]*(?![{HEB}{POINTS}])')
TOKEN_RE = re.compile(r'(<[^>]*>)')
BLOCK_TAG_RE = re.compile(r'<\s*/?\s*(br|p|div|h[1-6]|li|ul|ol|table|tr|td|blockquote)\b', re.I)
MARKER_RE = re.compile(r'<a\b[^>]*class="sdfootnoteanc"[^>]*>\s*<sup\b[^>]*>[^<]*</sup>\s*</a>', re.I)
MARKER_ID_RE = re.compile(r'\?footnote=([^"&]+)')
CLOSERS = r'(?:</(?:font|span|i|b|em|strong|u)>)*'

# (chapter, verse, old, new): by-hand corrections. old must occur exactly once in the verse.
FIXES = [
    (24, 8, '</font>. only ', '</font>. Only '),
    (31, 11, 'Heel. and I am saying, Behold-me.', '“Heel.” And I am saying, “Behold-me.”'),
    (44, 5, 'in-himStrong’s ? And', 'in-him? And'),
    (36, 6, 'Heel his brother </p>', 'Heel his brother. </p>'),
    (19, 12, 'from the Standing-place </p>', 'from the Standing-place. </p>'),
    # The saying ("In the mount of the LORD it shall be provided") had a closing mark only.
    (22, 14, '</a> in the mountain of ', '</a> `in the mountain of '),
]

OPEN, CLOSE = '“', '”'


def _visible(tokens):
    """[(token index, offset in token, char)] for the text a reader sees; entities count as one
    char (&nbsp; as a space); a block tag counts as a newline."""
    out, in_marker = [], False
    for i, tok in enumerate(tokens):
        if tok.startswith('<'):
            if BLOCK_TAG_RE.match(tok):
                out.append((i, -1, '\n'))
            elif re.match(r'<a\b[^>]*sdfootnoteanc', tok, re.I):
                in_marker = True
            elif in_marker and re.match(r'</a\s*>', tok, re.I):
                in_marker = False
            continue
        if in_marker:  # a note marker's number is not text (a quote mark before it still closes)
            continue
        for m in re.finditer(r'&[A-Za-z0-9#]+;|.', tok, re.S):
            ch = htmlmod.unescape(m.group(0)) if m.group(0).startswith('&') else m.group(0)
            out.append((i, m.start(), ' ' if ch == '\xa0' else ch))
    return out


def _words(html):
    """The wording, for the guard: letters and digits only, את without points, markers out."""
    text = MARKER_RE.sub(' ', html or '')
    text = htmlmod.unescape(re.sub(r'<[^>]+>', ' ', text))
    text = ET_RE.sub('את', text)
    return re.findall(rf'[A-Za-z0-9]+|[{HEB}{POINTS}]+', text)


class Result:
    def __init__(self, html, changes, review):
        self.html, self.changes, self.review = html, changes, review


def _quotes(html, changes, review):
    tokens = TOKEN_RE.split(html)
    vis = _visible(tokens)
    edits = {}  # (token index, offset) -> replacement text
    drop = []   # indexes into vis of spaces to delete
    for k, (ti, off, ch) in enumerate(vis):
        if ch not in '`"' or off < 0:
            continue
        prev = vis[k - 1][2] if k else None
        nxt = vis[k + 1][2] if k + 1 < len(vis) else None
        p_space = prev is None or prev.isspace() or prev in '([{—–'
        n_space = nxt is None or nxt.isspace() or nxt in '.,;:!?)]}—–'
        if p_space and not n_space:
            edits[(ti, off)] = OPEN
        elif n_space and not p_space:
            edits[(ti, off)] = CLOSE
        elif not p_space and prev in '.?!' and nxt.isalpha():
            edits[(ti, off)] = CLOSE + ' '  # "to-myself.`And" → "to-myself.” And"
        elif p_space and n_space and _around(vis, k)[0] in ',:' and (_around(vis, k)[1] or ' ').isalpha():
            edits[(ti, off)] = OPEN  # "saying, ` Do not" → "saying, “Do not"
            drop.append(k + 1)
        elif p_space and n_space and _around(vis, k)[0] in '.?!' and _around(vis, k)[1] is None:
            edits[(ti, off)] = CLOSE  # "Pressed.¹ `" (verse end) → "Pressed.¹”"
            drop.extend(j for j in range(k - 1, -1, -1) if vis[j][2] == ' ' and vis[j][1] >= 0 and
                        all(vis[x][2] == ' ' for x in range(j, k)))
        else:
            context = ''.join(c for _, _, c in vis[max(0, k - 20):k + 20]).replace('\n', ' ')
            review.append(f'quote mark left as it is: …{context.strip()}…')
    if not edits:
        return html
    for k in drop:
        if 0 <= k < len(vis) and vis[k][2] == ' ' and vis[k][1] >= 0 and tokens[vis[k][0]][vis[k][1]] == ' ':
            edits[(vis[k][0], vis[k][1])] = ''
    for (ti, off), rep in sorted(edits.items(), reverse=True):
        tok = tokens[ti]
        tokens[ti] = tok[:off] + rep + tok[off + 1:]
        if rep:
            changes['quotation marks'] += 1
    return ''.join(tokens)


def _around(vis, k):
    """(previous non-space char or None, next non-space char or None) around vis[k]."""
    p = next((vis[j][2] for j in range(k - 1, -1, -1) if not vis[j][2].isspace()), None)
    n = next((vis[j][2] for j in range(k + 1, len(vis)) if not vis[j][2].isspace()), None)
    return p, n


def _spaces(html, changes):
    tokens = TOKEN_RE.split(html)
    # Within a text: runs of spaces.
    for i, tok in enumerate(tokens):
        if tok.startswith('<') or '  ' not in tok:
            continue
        lead = len(tok) - len(tok.lstrip(' '))
        body = re.sub(r'(?<=\S) {2,}', ' ', tok[lead:])
        if body != tok[lead:]:
            changes['double spaces'] += 1
            tokens[i] = tok[:lead] + body
    # Across inline tags: a text that opens with a space after a text that ended with one.
    last = None  # the last visible char so far
    for i, tok in enumerate(tokens):
        if tok.startswith('<'):
            if BLOCK_TAG_RE.match(tok):
                last = '\n'
            continue
        if not tok:
            continue
        if last == ' ' and tok.startswith(' ') and tok.strip():
            tokens[i] = tok.lstrip(' ')
            changes['double spaces'] += 1
            tok = tokens[i]
        if tok:
            last = ' ' if tok.endswith((' ', '&nbsp;')) else tok[-1]
    return ''.join(tokens)


def proof(html, chapter=None, verse=None, known_notes=None):
    """Result(html, changes Counter, review list) for one verse's literal."""
    old = html or ''
    changes, review = collections.Counter(), []
    new = old

    # By-hand fixes first: they are written against the stored text.
    for ch, vs, a, b in FIXES:
        if (ch, vs) == (chapter, verse):
            if new.count(a) == 1:
                new = new.replace(a, b)
                changes['by-hand fix'] += 1
            else:
                review.append(f'by-hand fix not applied (text not found once): {a!r}')

    # Dead note markers (the note does not exist).
    if known_notes is not None:
        def drop(m):
            ref = MARKER_ID_RE.search(m.group(0))
            if ref and '&' not in m.group(0).split('footnote=', 1)[1].split('"', 1)[0] and ref.group(1) not in known_notes:
                changes['dead note marker removed'] += 1
                return ''
            return m.group(0)
        new = MARKER_RE.sub(drop, new)

    # את without points (text only, never inside a tag).
    tokens = TOKEN_RE.split(new)
    for i, tok in enumerate(tokens):
        if not tok.startswith('<'):
            fixed, n = ET_RE.subn(lambda m: 'את' if m.group(0) != 'את' else m.group(0), tok)
            pointed = len([m for m in ET_RE.finditer(tok) if m.group(0) != 'את'])
            if pointed:
                tokens[i] = fixed
                changes['את points removed'] += pointed
    new = ''.join(tokens)

    # את-joins.
    new, n = re.subn(r' -את(?=[A-Z])', ' את-', new)
    changes['את- typed backwards'] += n
    new, n = re.subn(rf'(את{CLOSERS})- +(?=[A-Za-z])', r'\1-', new)
    changes['space after את- removed'] += n
    new, n = re.subn(rf'(את{CLOSERS})-({MARKER_RE.pattern})', r'\1\2-', new)
    changes['note marker moved onto את'] += n

    # Space before a note marker (when a space follows it, or the marker ends the text).
    new, n = re.subn(rf'(?<=[^\s>]) +({CLOSERS})({MARKER_RE.pattern})(?=[\s<]|$)', r'\1\2', new)
    changes['space before note marker'] += n
    new, n = re.subn(rf'(?<=</[a-z]>) +({MARKER_RE.pattern})(?=[\s<]|$)', r'\1', new)
    changes['space before note marker'] += n

    # Punctuation spacing, text only.
    tokens = TOKEN_RE.split(new)
    for i, tok in enumerate(tokens):
        if tok.startswith('<'):
            continue
        t = re.sub(r'(?<=[^\s(]) +(?=[,;:?!](?:\s|$))', '', tok)
        if t != tok:
            changes['space before punctuation'] += 1
        t2 = re.sub(r'([,;])(?=[A-Za-z])', r'\1 ', t)
        if t2 != t:
            changes['space after comma'] += 1
        tokens[i] = t2
    new = ''.join(tokens)

    new = _quotes(new, changes, review)
    new = _spaces(new, changes)

    by_hand = any((ch, vs) == (chapter, verse) for ch, vs, _a, _b in FIXES)
    if not by_hand and _words(old) != _words(new):
        review.append('wording guard: change refused')
        return Result(old, collections.Counter(), review)
    return Result(new, +changes, review)
