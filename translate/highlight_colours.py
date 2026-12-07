"""
One spelling for the NT's two highlight colours: color: blue and color: #ff00aa.

The reader's blue/magenta toggles (static/chapter-viewer.js) find highlighted words by their
inline colour. Some verses were pasted with other spellings of the same colours (#0000ff,
rgb(0, 0, 255), rgb(255, 0, 170)), with near-identical pinks (#ff1493, #ff00ff, #ff32cc) or
as <font color> tags, so the toggles missed them (e.g. "Desirable", Romans 16:23).

normalize_html() rewrites only those colour declarations and font tags; every other byte of
the verse stays as it was. Exact equivalents are rewritten anywhere in the verse; the
near-pinks and font tags only in the verse text itself, not inside an image note
(.tooltip), whose commentary has its own colours. Other colours (black, the commentary
pinks and blues, red Greek) are left alone and only reported.

plan() / apply() / restore() run it over new_testament.nt and the verses' translations, for
the normalize_highlights management command.
"""
import json
import re

from django.db import connection, transaction

BLUE = 'blue'
MAGENTA = '#ff00aa'
EXACT = {
    '#0000ff': BLUE, '#00f': BLUE, 'rgb(0,0,255)': BLUE, 'blue': BLUE,
    '#ff00aa': MAGENTA, 'rgb(255,0,170)': MAGENTA,
}
NEAR_MAGENTA = {'#ff1493', '#ff00ff', '#ff32cc', '#f0f', 'rgb(255,20,147)', 'rgb(255,0,255)', 'magenta', 'fuchsia'}

TAG_RE = re.compile(r'<(/?)([a-zA-Z][a-zA-Z0-9]*)\b([^<>]*)>')
STYLE_RE = re.compile(r'''(\sstyle\s*=\s*)(["'])(.*?)\2''', re.I | re.S)
COLOUR_DECL_RE = re.compile(r'(?<![-\w])(color\s*:\s*)([^;"\']+?)(\s*(?:;|$))', re.I)
FONT_COLOUR_RE = re.compile(r'''^\s*color\s*=\s*(["']?)([^"'\s>]+)\1\s*$''', re.I)


def _key(value):
    return re.sub(r'\s+', '', value).lower()


def _target(value, in_note):
    key = _key(value)
    if key in EXACT:
        return EXACT[key]
    if key in NEAR_MAGENTA and not in_note:
        return MAGENTA
    return None


def normalize_html(html):
    """Return (new_html, changes): changes is a list of (from, to) colour strings."""
    if not html or ('color' not in html.lower()):
        return html, []
    out, changes = [], []
    pos = 0
    divs = []          # open <div>s: True when it is an image note
    fonts = []         # open <font>s: True when rewritten to <span>
    for m in TAG_RE.finditer(html):
        closing, name, attrs = m.group(1), m.group(2).lower(), m.group(3)
        in_note = any(divs)
        replacement = None
        if name == 'div':
            if closing:
                if divs:
                    divs.pop()
            elif not attrs.rstrip().endswith('/'):
                cls = re.search(r'''class\s*=\s*["']([^"']*)''', attrs, re.I)
                divs.append(bool(cls and 'tooltip' in cls.group(1).split()))
        elif name == 'font':
            if closing:
                if fonts and fonts.pop():
                    replacement = '</span>'
            else:
                fm = FONT_COLOUR_RE.match(attrs)
                target = _target(fm.group(2), in_note) if fm else None
                if target and not in_note:
                    replacement = f'<span style="color: {target};">'
                    changes.append((f'<font color="{fm.group(2)}">', target))
                fonts.append(bool(replacement))
        if replacement is None and not closing and name in ('span', 'font', 'a', 'b', 'strong', 'em', 'i', 'u') and 'color' in attrs.lower():
            sm = STYLE_RE.search(attrs)
            if sm:
                style = sm.group(3)

                def fix(d):
                    target = _target(d.group(2), in_note)
                    if not target or d.group(2) == target:
                        return d.group(0)
                    changes.append((d.group(2).strip(), target))
                    return d.group(1) + target + d.group(3)

                new_style = COLOUR_DECL_RE.sub(fix, style)
                if new_style != style:
                    new_attrs = attrs[:sm.start(3)] + new_style + attrs[sm.end(3):]
                    replacement = f'<{name}{new_attrs}>'
        if replacement is not None:
            out.append(html[pos:m.start()])
            out.append(replacement)
            pos = m.end()
    if not changes:
        return html, []
    out.append(html[pos:])
    return ''.join(out), changes


def other_colours(html):
    """Colours that are neither highlight colour (reported, never changed)."""
    found = []
    for m in COLOUR_DECL_RE.finditer(html or ''):
        key = _key(m.group(2))
        if key not in EXACT and key not in NEAR_MAGENTA:
            found.append(m.group(2).strip())
    return found


# ---- Over the database -----------------------------------------------------------------

def _book(code):
    from search.views.translation_views import convert_book_name
    return convert_book_name(code) or code


def plan(books=None):
    """Every NT verse whose stored HTML would change: dicts with ids, old/new HTML, changes."""
    from search.translation_utils import source_fingerprint
    from search.models import VerseTranslation
    with connection.cursor() as cursor:
        cursor.execute('SELECT verseID, book, chapter, startVerse, rbt FROM new_testament.nt ORDER BY verseID')
        rows = cursor.fetchall()
    items = []
    for verse_id, code, chapter, verse, rbt in rows:
        if books and code not in books:
            continue
        new, changes = normalize_html(rbt)
        if not changes:
            continue
        book = _book(code)
        old_hash = source_fingerprint(rbt)
        translations = []
        for t in VerseTranslation.objects.filter(book=book, chapter=int(chapter), verse=int(verse), footnote_id__isnull=True):
            t_new, t_changes = normalize_html(t.verse_text)
            translations.append({
                'id': t.id, 'lang': t.language_code, 'old': t.verse_text, 'new': t_new, 'changes': t_changes,
                'old_hash': t.source_hash, 'restamp': t.source_hash == old_hash,
            })
        items.append({
            'verse_id': verse_id, 'book': book, 'chapter': int(chapter), 'verse': int(verse),
            'old': rbt, 'new': new, 'changes': changes, 'old_hash': old_hash,
            'new_hash': source_fingerprint(new), 'translations': translations,
        })
    return items


def apply(items):
    """Write the plan. Verses changed since planning are skipped and returned as conflicts.
    Translations that matched the old English are re-stamped to the new one, so they are not
    made again; the reader cache is cleared for each verse. Nothing goes to the public updates
    log: the wording doesn't change."""
    from search.models import VerseTranslation
    from translate.views import _clear_reader_cache
    written, conflicts = [], []
    with transaction.atomic():
        with connection.cursor() as cursor:
            for item in items:
                cursor.execute(
                    'UPDATE new_testament.nt SET rbt = %s WHERE verseID = %s AND rbt = %s',
                    [item['new'], item['verse_id'], item['old']],
                )
                if cursor.rowcount != 1:
                    conflicts.append(item['verse_id'])
                    continue
                written.append(item)
                for t in item['translations']:
                    fields = {}
                    if t['changes']:
                        fields['verse_text'] = t['new']
                    if t['restamp']:
                        fields['source_hash'] = item['new_hash']
                    if fields:
                        VerseTranslation.objects.filter(id=t['id'], verse_text=t['old']).update(**fields)
    for item in written:
        _clear_reader_cache(item['book'], item['chapter'], item['verse'])
    return written, conflicts


def backup(items):
    return json.dumps([{
        'verse_id': i['verse_id'], 'book': i['book'], 'chapter': i['chapter'], 'verse': i['verse'], 'rbt': i['old'],
        'translations': [{'id': t['id'], 'verse_text': t['old'], 'source_hash': t['old_hash']} for t in i['translations']],
    } for i in items], ensure_ascii=False)


def restore(data):
    from search.models import VerseTranslation
    from translate.views import _clear_reader_cache
    rows = json.loads(data)
    with transaction.atomic():
        with connection.cursor() as cursor:
            for r in rows:
                cursor.execute('UPDATE new_testament.nt SET rbt = %s WHERE verseID = %s', [r['rbt'], r['verse_id']])
                for t in r['translations']:
                    VerseTranslation.objects.filter(id=t['id']).update(verse_text=t['verse_text'], source_hash=t['source_hash'])
    for r in rows:
        _clear_reader_cache(r['book'], r['chapter'], r['verse'])
    return len(rows)
