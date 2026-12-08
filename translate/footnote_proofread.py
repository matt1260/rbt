"""
Proofreading for footnotes: explicit, listed corrections to the visible text only (never the
markup), so every change can be reviewed. Used by `manage.py tidy_genesis_footnotes`.

- spelling: the misspellings found in the Genesis notes (December 2026 review);
- doubled small words ("the the", "a a");
- one spelling for the lexicon names (Gesenius, Fuerst) and Habakkuk;
- Strong's citations as "Strong’s #1234" (there were fifteen variants);
- typographic quotes and apostrophes (“ ” ‘ ’), leaving marks next to Hebrew alone; a lone
  opening quote before a lowercase word ('em, 'achar) is an elision or transliteration mark.

Unlike translate/footnote_cleanup.normalize(), this changes wording: translations of a
proofread note are left as they are (they show as out of date).
"""
import collections
import re

from bs4 import BeautifulSoup, Comment, NavigableString

TYPOS = {
    'absract': 'abstract', 'affliciton': 'affliction', 'beclounds': 'beclouds', 'chiminey': 'chimney',
    'concieved': 'conceived', 'concieving': 'conceiving', 'conjuction': 'conjunction', 'cresent': 'crescent',
    'elipsis': 'ellipsis', 'engimatic': 'enigmatic', 'extroardinarily': 'extraordinarily', 'geneology': 'genealogy',
    'indepent': 'independent', 'indicitive': 'indicative', 'ingenius': 'ingenious', 'meansings': 'meanings',
    'morters': 'mortars', 'mountian': 'mountain', 'murmer': 'murmur', 'murmers': 'murmurs', 'partciple': 'participle',
    'possesive': 'possessive', 'prepostion': 'preposition', 'recieving': 'receiving', 'refering': 'referring',
    'signfies': 'signifies', 'sufficent': 'sufficient', 'treament': 'treatment', 'wildernress': 'wilderness',
    'Gesnius': 'Gesenius', 'Feurst': 'Fuerst', 'Fürst': 'Fuerst', 'Habbakuk': 'Habakkuk',
}
# Corrections that span markup (a letter left outside its italics) or need their context.
MARKUP_FIXES = (
    ('s<em>eal ring</em>', '<em>seal ring</em>'),
    ('r<em>emembered one</em>', '<em>remembered one</em>'),
    ('517.htm">‘em</a>', '517.htm">’em</a>'),
    ('(no, do n’t)', '(no, don’t)'),
)
DOUBLE_RE = re.compile(r'\b(a|an|the|to|of|has|is|and|in|it)(\s+)\1\b')
STRONGS_RE = re.compile(r"Strong(?:s[’']?s?|[’']s)\s*(?:Hebrew\s*)?#?\s?(\d+)|Strongs\s+(?:Hebrew\s*)?#\s?(\d+)")
TYPO_RE = re.compile(r'\b(' + '|'.join(map(re.escape, TYPOS)) + r')\b')
HEB_RE = re.compile('[֐-׿]')
CLOSING_SINGLE_RE = re.compile(r'’(?![A-Za-z])')


def _typography(text, prev):
    """Straight quotes → typographic ones; prev is the character before this text."""
    out = []
    p = prev
    for i, ch in enumerate(text):
        if ch == '"':
            ch = '“' if (p == '' or p.isspace() or p in '([{—–-/‘“') else '”'
        elif ch == "'":
            nxt = text[i + 1] if i + 1 < len(text) else ''
            if HEB_RE.match(p or ' ') or HEB_RE.match(nxt or ' '):
                pass  # beside Hebrew: a geresh-like mark
            elif p and (p.isalnum() or p in '.,!?;:)]”’'):
                ch = '’'
            else:
                ch = '‘'
        out.append(ch)
        p = ch
    s = ''.join(out)
    return re.sub(r'‘(?=[a-z])', lambda m: m.group(0) if CLOSING_SINGLE_RE.search(s[m.end():m.end() + 80]) else '’', s)


def _in_code(node):
    for parent in node.parents:
        if parent.name in ('script', 'style', 'code', 'pre'):
            return True
        if any(c.startswith('katex') for c in (parent.get('class') or [])):
            return True
    return False


def proofread(html):
    """(new_html, Counter of corrections). The HTML is returned unchanged when nothing applies."""
    soup = BeautifulSoup(html or '', 'html.parser')
    changes = collections.Counter()
    prev = ''
    for text in list(soup.find_all(string=True)):
        if isinstance(text, Comment) or _in_code(text):
            continue
        value = str(text)
        new = TYPO_RE.sub(lambda m: (changes.update([f'{m.group(1)} → {TYPOS[m.group(1)]}']), TYPOS[m.group(1)])[1], value)
        new = DOUBLE_RE.sub(lambda m: (changes.update([f'doubled “{m.group(1)}”']), m.group(1))[1], new)

        def strongs(m):
            out = f'Strong’s #{m.group(1) or m.group(2)}'
            if m.group(0) != out:
                changes['Strong’s #N citation form'] += 1
            return out
        new = STRONGS_RE.sub(strongs, new)
        if '"' in new or "'" in new:
            typed = _typography(new, prev)
            if typed != new:
                changes['typographic quotes and apostrophes'] += 1
            new = typed
        if new != value:
            text.replace_with(NavigableString(new))
        if new:
            prev = new[-1]
    out = str(soup) if changes else (html or '')
    for before, after in MARKUP_FIXES:
        if before in out:
            out = out.replace(before, after)
            changes[f'{before} → {after}'] += 1
    return out, changes
