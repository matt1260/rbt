"""
How chapter readers join verses: each verse ends with a line break, so the next verse number
starts a new line.

The one exception is a verse that ends with a poetry line (<span class="poetry-indent">, shown as
a block in base.html): the block already ends the line, and a <br> after it would leave a blank
line. This used to be decided by "does the verse end with </span>", which also caught colour
spans and the inline editor's rbt-run wrappers, so editing a verse could make the next verse
run on after it (John 1:9-10).
"""
import re

SPAN_TAG_RE = re.compile(r'<(/?)span\b[^>]*>', re.IGNORECASE)
BLOCK_SPAN_RE = re.compile(r'class\s*=\s*["\'][^"\']*\bpoetry|display\s*:\s*block', re.IGNORECASE)


def ends_with_block_span(html):
    """True when the verse's last tag closes a span displayed as a block (a poetry line)."""
    text = (html or '').rstrip()
    if not text.lower().endswith('</span>'):
        return False
    depth = 0
    for match in reversed(list(SPAN_TAG_RE.finditer(text))):
        if match.group(1):
            depth += 1
            continue
        depth -= 1
        if depth == 0:  # the opening tag of the verse's final </span>
            return bool(BLOCK_SPAN_RE.search(match.group(0)))
    return False


def verse_close(html):
    """What goes after a verse in a chapter: '<br>', or '' after a poetry line."""
    return '' if ends_with_block_span(html) else '<br>'
