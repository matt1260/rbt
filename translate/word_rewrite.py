"""
AI rewrite of every occurrence of one Strong's number, staff only
(/translate/word-occurrences/ai/?strongs=N, driven by templates/word_rewrite.html).

A bare number is Greek (NT verses, new_testament.nt.rbt); 'H4872' is Hebrew (OT verse texts and
the word glosses, see word_rewrite_ot.py). Both run through the same steps:

1. The editor describes the change ("render Νικόδημος as Conqueror of the People …").
2. start_run(): the verses are sent to a model in batches, in background threads (a run
   outlasts gunicorn's 60 s request limit). For each verse the model returns exact
   find/replace edits on the stored HTML, never a rewritten verse, plus the text that
   renders the Greek word before and after. A last call proposes a new interlinear gloss for
   each Greek form.
3. Every proposal is checked here (apply_edits/check_markup): the text to replace must occur
   once in the verse, outside any tag; links, footnote markers, images and headings' tags stay
   exactly as they were; added spans may only carry a colour or a class; tags stay balanced.
   Softer problems become flags for a person to look at (low confidence, a large change, the
   required wording missing).
4. The editor approves, rejects or edits each verse and the glosses (decide()).
5. apply(): writes approved verses only where the stored text is still the text the proposal
   was made from, logs each to TranslationUpdates, deletes the verses' other-language
   translations (or only clears the cache, if chosen), updates glosses in strongs_greek and
   InterlinearConfig, and keeps what it overwrote for undo().

State lives in the cache, not in new tables (migrations don't reliably run on prod): one
run per Strong's number, a key per batch, a key per verse decision and the apply history.
"""
import difflib
import hashlib
import html as html_lib
import json
import logging
import random
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Event

from django.core.cache import cache
from django.db import close_old_connections, connection, connections, transaction

from search.db_utils import execute_query
from search.word_occurrences import forget_glosses
from translate import word_rewrite_ot as ot

logger = logging.getLogger(__name__)

TTL = 30 * 24 * 60 * 60
BATCH_SIZE = 15
PARALLEL_BATCHES = 4
SAMPLE_SIZE = 10
MAX_VERSES = 1500
MAX_INSTRUCTION_CHARS = 4000
MAX_GLOSS_CHARS = 60
LARGE_CHANGE_WORDS = 12
HISTORY_LIMIT = 10
# A run's work happens on a thread inside one gunicorn worker. Workers are recycled every ~1000
# requests (Procfile --max-requests) and on every deploy, which kills the thread silently. The
# thread writes a heartbeat every HEARTBEAT_SECONDS, also while waiting on a long model call; a
# 'running' run whose heartbeat is older than ORPHAN_SECONDS lost its worker, and the next state
# poll takes it over (resume_run). After MAX_RESUMES takeovers it is marked failed instead.
HEARTBEAT_SECONDS = 20
ORPHAN_SECONDS = 90
MAX_RESUMES = 5

# The default cache is a DatabaseCache capped by row count; when full, Django deletes the
# alphabetically first quarter of its keys. A run's review can take days, so these keys start
# with 'zz_' to sort after the verse renders and lexicon entries that fill the table.
RUN_KEY = 'zz_word_rewrite:{strongs}:run'
BATCH_KEY = 'zz_word_rewrite:{run}:batch:{index}'
GLOSS_KEY = 'zz_word_rewrite:{run}:glosses'
CANCEL_KEY = 'zz_word_rewrite:{run}:cancel'
LEASE_KEY = 'zz_word_rewrite:{run}:lease'
DECISION_KEY = 'zz_word_rewrite:{run}:decision:{verse_id}'
HISTORY_KEY = 'zz_word_rewrite:{strongs}:history'

# Tags a model may add or remove; every other tag in a verse must stay exactly as it was.
FREE_TAGS = {'span', 'em', 'strong', 'i', 'b', 'br'}
VOID_TAGS = {'br', 'img', 'hr', 'input', 'meta', 'link', 'source', 'wbr', 'area', 'col', 'embed', 'track'}
TAG_RE = re.compile(r'<(/?)([a-zA-Z][a-zA-Z0-9]*)([^<>]*?)(/?)>')
ATTR_RE = re.compile(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*(?:=\s*("[^"]*"|\'[^\']*\'|[^\s"\'>]+))?')
SAFE_STYLE = re.compile(r'^\s*color\s*:\s*(#[0-9a-fA-F]{3,8}|[a-zA-Z]+)\s*;?\s*$')
SAFE_CLASS = re.compile(r'^[-a-zA-Z0-9_ ]{1,60}$')


class RewriteError(ValueError):
    """A request the editor can fix (shown to them as is)."""


def strongs_pattern(number):
    return rf'(^|[^0-9]){re.escape(number)}([^0-9]|$)'


def normalize_number(value):
    """'5485' / 'G5485' → '5485' (Greek); 'H4872' → 'H4872' (Hebrew); else None."""
    if re.match(r'^\s*[Hh]', str(value or '')):
        return ot.normalize(value)
    match = re.search(r'\d+', str(value or ''))
    if not match:
        return None
    return match.group(0).lstrip('0') or '0'


def _newlines(text):
    return re.sub(r'\r\n?', '\n', text or '')


def visible_text(html):
    return ' '.join(html_lib.unescape(re.sub(r'<[^>]+>', ' ', html or '')).split())


def text_hash(html):
    return hashlib.sha256(_newlines(html).encode('utf-8')).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Source data

def _book_name(code):
    from translate.translator import convert_book_name
    return convert_book_name(code) or code


def interlinear_mapping():
    from search.models import InterlinearConfig
    config = InterlinearConfig.objects.order_by('-updated_at').first()
    mapping = config.mapping if config else {}
    if isinstance(mapping, str):
        try:
            mapping = json.loads(mapping)
        except ValueError:
            mapping = {}
    return mapping if isinstance(mapping, dict) else {}


def load_occurrences(number):
    """Every NT verse containing the Strong's number, in canonical order, with its Greek words.
    For a Hebrew number: every stored OT verse text containing it (word_rewrite_ot)."""
    if ot.is_ot(number):
        return ot.load_occurrences(number, _newlines, MAX_VERSES, RewriteError)
    pattern = strongs_pattern(number)
    rows = execute_query(
        """
        SELECT n.verseID, n.book, n.chapter, n.startVerse, n.rbt
        FROM new_testament.nt n
        WHERE EXISTS (
            SELECT 1 FROM rbt_greek.strongs_greek g
            WHERE g.verse LIKE n.book || '.' || n.chapter || '.' || n.startVerse || '-%%'
            AND g.strongs::text ~ %s
        )
        ORDER BY n.nt_id
        LIMIT %s
        """,
        (pattern, MAX_VERSES + 1), fetch='all',
    ) or []
    if len(rows) > MAX_VERSES:
        raise RewriteError(f"Strong's {number} is in more than {MAX_VERSES} verses; that is too many for one run.")
    verses = []
    prefixes = []
    for verse_id, book, chapter, verse, rbt in rows:
        prefix = f'{book}.{chapter}.{verse}-'
        prefixes.append(prefix)
        verses.append({
            'id': verse_id, 'book_code': book, 'book': _book_name(book), 'chapter': chapter, 'verse': verse,
            'ref': f'{_book_name(book)} {chapter}:{verse}', 'html': _newlines(rbt), 'prefix': prefix, 'words': [],
        })
    if not verses:
        return verses
    by_prefix = {v['prefix']: v for v in verses}
    word_rows = execute_query(
        """
        SELECT id, verse, strongs, lemma, english, morph
        FROM rbt_greek.strongs_greek
        WHERE verse LIKE ANY(%s)
        ORDER BY id
        """,
        ([p + '%' for p in prefixes],), fetch='all',
    ) or []
    mapping = interlinear_mapping()
    from translate.translator import resolve_interlinear_gloss
    target = re.compile(pattern)
    for row_id, verse_key, strongs, lemma, english, morph in word_rows:
        verse = by_prefix.get(verse_key.rsplit('-', 1)[0] + '-')
        if verse is None:
            continue
        verse['words'].append({
            'id': row_id, 'strongs': strongs, 'lemma': lemma or '', 'morph': morph or '',
            'gloss': resolve_interlinear_gloss(mapping, strongs, lemma, english, verse_key) or '',
            'target': bool(target.search(str(strongs or ''))),
        })
    return verses


def forms_of(verses):
    """The Greek forms of the word: [{strongs, lemma, morphs, count, gloss, glosses, refs}]."""
    forms = {}
    for verse in verses:
        for word in verse['words']:
            if not word['target']:
                continue
            key = (str(word['strongs']), word['lemma'])
            form = forms.setdefault(key, {
                'key': key[1], 'strongs': key[0], 'lemma': key[1], 'morphs': [], 'count': 0, 'glosses': [], 'refs': [],
            })
            form['count'] += 1
            if word['morph'] and word['morph'] not in form['morphs']:
                form['morphs'].append(word['morph'])
            if word['gloss'] not in form['glosses']:
                form['glosses'].append(word['gloss'])
            if len(form['refs']) < 3 and verse['ref'] not in form['refs']:
                form['refs'].append(verse['ref'])
    result = sorted(forms.values(), key=lambda f: -f['count'])
    for form in result:
        form['gloss'] = form['glosses'][0] if form['glosses'] else ''
    return result


def forms_for(number, verses=None):
    """The word's forms with their glosses; each has a 'key' the dashboard and apply() use."""
    if ot.is_ot(number):
        return ot.forms(number)
    return forms_of(load_occurrences(number) if verses is None else verses)


def greek_line(verse):
    """'Ἦν(he was) δὲ(and) … ⟦Νικόδημος(Nicodemus) N-NMS⟧ …' with the target word marked
    (an OT text brings its own Hebrew line)."""
    if verse.get('line') is not None:
        return verse['line']
    parts = []
    for word in verse['words']:
        text = f"{word['lemma']}({word['gloss']})"
        parts.append(f"⟦{text} {word['morph']}⟧" if word['target'] else text)
    return ' '.join(parts)


def overview(number):
    verses = load_occurrences(number)
    result = {
        'strongs': number,
        'testament': 'ot' if ot.is_ot(number) else 'nt',
        'label': number if ot.is_ot(number) else f'G{number}',
        'verse_count': len(verses),
        'chars': sum(len(v['html']) + len(greek_line(v)) for v in verses),
        'verses': [{'id': v['id'], 'ref': v['ref'], 'book': v['book'], 'chapter': v['chapter'], 'verse': v['verse']} for v in verses],
    }
    if ot.is_ot(number):
        rows = ot.word_rows(number)
        result['forms'] = ot.forms(number, rows)
        # Most OT verses have no stored text: their English is the glosses alone.
        result['word_verse_count'] = ot.verse_count(rows)
        result['entry'] = list(ot.entry(number, rows[0][3])) if rows else ['', '']
    else:
        result['forms'] = forms_of(verses)
    return result


# ---------------------------------------------------------------------------
# Checking edits

def _tags(html):
    """[(is_close, name, attrs, self_closing, start, end)] for every tag in the HTML."""
    return [(m.group(1) == '/', m.group(2).lower(), m.group(3).strip(), bool(m.group(4)), m.start(), m.end())
            for m in TAG_RE.finditer(html)]


def _inside_tag(html, index):
    return html.rfind('<', 0, index) > html.rfind('>', 0, index)


def _attrs(text):
    return [(m.group(1).lower(), (m.group(2) or '').strip('"\'')) for m in ATTR_RE.finditer(text)]


def _balance(tags):
    """(tags left open, first nesting error or None)."""
    stack = []
    for close, name, _attrs, self_closing, *_ in tags:
        if name in VOID_TAGS or self_closing:
            continue
        if not close:
            stack.append(name)
        elif stack and stack[-1] == name:
            stack.pop()
        elif name in stack:
            return stack, f'Tags are out of order around </{name}>.'
        else:
            return stack, f'There is a </{name}> with no opening tag.'
    return stack, None


def check_markup(original, new):
    """Problems that block a change: protected tags altered, unsafe added markup, unbalanced tags."""
    errors = []
    old_tags, new_tags = _tags(original), _tags(new)
    protected = lambda tags: [(close, name, attrs) for close, name, attrs, _s, _a, _b in tags if name not in FREE_TAGS]
    if protected(old_tags) != protected(new_tags):
        errors.append('Links, footnote markers, images or headings changed (only text and color spans may change).')
    old_free = {(name, attrs) for close, name, attrs, *_ in old_tags if not close and name in FREE_TAGS}
    for close, name, attrs, *_ in new_tags:
        if close or name not in FREE_TAGS or (name, attrs) in old_free:
            continue
        for attr, value in _attrs(attrs):
            if attr == 'style' and SAFE_STYLE.match(value):
                continue
            if attr == 'class' and SAFE_CLASS.match(value):
                continue
            errors.append(f'Added <{name}> has an attribute that isn\'t a color or class: {attr}.')
            break
    old_stack, old_error = _balance(old_tags)
    new_stack, new_error = _balance(new_tags)
    # Some stored verses already have unbalanced tags; only blame the change for new problems.
    if new_error and new_error != old_error:
        errors.append(new_error)
    elif not new_error and len(new_stack) > len(old_stack):
        errors.append(f'<{new_stack[-1]}> is never closed.')
    return errors


def _locate(html, find):
    """(start, end) of the one place `find` is in the HTML; whitespace may differ. Raises on 0 or many."""
    spots = []
    start = html.find(find)
    while start != -1:
        spots.append((start, start + len(find)))
        start = html.find(find, start + 1)
    if not spots:
        pattern = r'\s+'.join(re.escape(part) for part in find.split())
        spots = [(m.start(), m.end()) for m in re.finditer(pattern, html)] if pattern else []
    if not spots:
        raise RewriteError(f'The text to replace isn\'t in the verse: “{find[:80]}”.')
    if len(spots) > 1:
        raise RewriteError(f'“{find[:60]}” is in the verse {len(spots)} times; the edit is ambiguous.')
    return spots[0]


def apply_edits(html, edits):
    """(new_html, errors). The edits run in order; any error leaves the verse unchanged."""
    current = html
    try:
        for edit in edits:
            find, replace = edit.get('find'), edit.get('replace')
            if not isinstance(find, str) or not isinstance(replace, str) or not find:
                raise RewriteError('An edit is missing its text.')
            start, end = _locate(current, find)
            if _inside_tag(current, start) or _inside_tag(current, end):
                raise RewriteError(f'An edit reaches inside a tag: “{find[:60]}”.')
            current = current[:start] + replace + current[end:]
    except RewriteError as exc:
        return html, [str(exc)]
    return current, check_markup(html, current)


def changed_words(old_html, new_html):
    old, new = visible_text(old_html).split(), visible_text(new_html).split()
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    return sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in matcher.get_opcodes() if op != 'equal')


def review_proposal(verse, raw, must_contain=''):
    """One verse's proposal as the dashboard shows it, checked."""
    raw = raw if isinstance(raw, dict) else {}
    edits = [e for e in (raw.get('edits') or []) if isinstance(e, dict)]
    confidence = str(raw.get('confidence') or '').lower()
    proposal = {
        'id': verse['id'], 'ref': verse['ref'], 'original': verse['html'], 'source_hash': text_hash(verse['html']),
        'greek': greek_line(verse), 'edits': edits, 'edit_url': verse.get('edit_url'),
        'current': str(raw.get('current') or '')[:200], 'new': str(raw.get('new') or '')[:200],
        'confidence': confidence if confidence in ('high', 'medium', 'low') else 'medium',
        'note': str(raw.get('note') or '')[:500], 'errors': [], 'flags': [],
    }
    if not raw:
        proposal['errors'].append('The model returned nothing for this verse.')
    new_html, errors = apply_edits(verse['html'], edits)
    proposal['errors'].extend(errors)
    proposal['proposed'] = new_html if not errors and new_html != verse['html'] else None
    proposal['status'] = 'error' if proposal['errors'] else ('change' if proposal['proposed'] else 'same')
    final = proposal['proposed'] or verse['html']
    if proposal['confidence'] != 'high':
        proposal['flags'].append(f"The model's confidence is {proposal['confidence']}.")
    if must_contain and must_contain.lower() not in visible_text(final).lower():
        proposal['flags'].append(f'Doesn\'t contain “{must_contain}”.')
    if proposal['proposed'] and changed_words(verse['html'], proposal['proposed']) > LARGE_CHANGE_WORDS:
        proposal['flags'].append('Large change: more words changed than a word swap needs.')
    if not proposal['current'] and proposal['status'] == 'same':
        proposal['flags'].append('The model found no wording for this word in the verse.')
    return proposal


# ---------------------------------------------------------------------------
# Prompts

VERSE_SYSTEM = """You edit the RBT (Real Bible Translation), a deliberately literal English translation of the
New Testament, stored as HTML. The editor wants every occurrence of one Greek word changed as their
instruction says. You get the verses that contain the word. For each one: its id, its Greek words with
their interlinear glosses and the target word marked ⟦…⟧ with its morphology, and its current HTML.

For each verse, find the English that renders the marked Greek word (also in an <h5> heading or an
image caption inside the verse, if the instruction covers those) and make only the change the
instruction asks for. Keep every other word, punctuation mark, tag, attribute, colour span, footnote
link, image and heading exactly as it is. Don't correct or improve anything else. The RBT's unusual
wording is deliberate; never replace it with traditional Bible wording.

Answer with JSON only, no commentary:
{"verses": [{"id": "<verse id>",
  "current": "<the visible text that renders the word now, as it reads; \\"\\" if the verse doesn't render it>",
  "edits": [{"find": "<an exact substring of the verse HTML, copied character for character, including any tags and entities, long enough to occur only once in the verse>",
             "replace": "<the HTML that replaces it>"}],
  "new": "<the visible text that renders the word after your edits>",
  "confidence": "high" | "medium" | "low",
  "note": "<one short sentence when confidence isn't high or you made a judgment call, else \\"\\">"}]}

Rules for edits:
- "find" never starts or ends inside a tag, and never changes a tag's attributes (href, src, class of links).
- You may add or remove <span style="color: …;"> or <span class="…"> wrappers, <em> and <strong> if the instruction asks.
- No change needed: "edits": [] (the verse may already read as the instruction wants).
- Several edits are fine when the word is rendered in several places.
- Return every verse id you were given, in the same order."""

GLOSS_SYSTEM = """The RBT interlinear shows a short English gloss under each Greek word; a gloss belongs to
one inflected form and is shown for that form everywhere. The editor has changed how one Greek word is
translated in the RBT text. Propose the gloss each form should now have: consistent with the new
rendering and the editor's instruction, true to the form's morphology (tense, voice, mood, person,
number, case), and in the style of the current glosses: short, slashes for alternatives only where the
current glosses use them, and capitals where the current gloss or the new rendering in the text has
them (names and titles keep their capitals). If a current gloss already fits, return it unchanged.

Answer with JSON only:
{"glosses": [{"lemma": "<the Greek form exactly as given>", "gloss": "<new gloss>", "note": "<short reason when it changed, else \\"\\">"}]}"""


def verse_prompt(number, instruction, must_contain, verses):
    blocks = [
        f"Strong's G{number}.",
        f'Editor\'s instruction:\n{instruction.strip()}',
    ]
    if must_contain:
        blocks.append(f'After your edits, each verse that renders the word should contain: “{must_contain}”.')
    for verse in verses:
        blocks.append(
            f"--- id: {verse['id']} ({verse['ref']})\nGreek: {greek_line(verse)}\nHTML:\n{verse['html']}"
        )
    return '\n\n'.join(blocks)


def gloss_prompt(number, instruction, gloss_instruction, forms, examples):
    lines = [f"Strong's G{number}.", f'How the editor changed the RBT text:\n{instruction.strip()}']
    if gloss_instruction:
        lines.append(f'Editor\'s guidance for the glosses:\n{gloss_instruction.strip()}')
    if examples:
        lines.append('How the word now reads in some verses:\n' + '\n'.join(f'- {ref}: {text}' for ref, text in examples))
    lines.append('Forms:\n' + '\n'.join(
        f"- {f['lemma']} | morphology: {', '.join(f['morphs']) or '?'} | {f['count']}× | current gloss: {' / '.join(f['glosses']) or '(none)'}"
        for f in forms
    ))
    return '\n\n'.join(lines)


def _json_from(raw):
    from search.paraphrase import _strip_fences
    text = _strip_fences(raw or '')
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end < start:
        raise ValueError('The model returned no JSON.')
    return json.loads(text[start:end + 1])


def parse_verse_answer(raw, verses):
    data = _json_from(raw)
    by_id = {}
    for item in data.get('verses') or []:
        if isinstance(item, dict) and isinstance(item.get('id'), str):
            by_id.setdefault(item['id'].strip(), item)
    return by_id


def _clean_gloss(value):
    return ' '.join(visible_text(str(value or '')).split())


def parse_gloss_answer(raw, forms, number=None):
    data = _json_from(raw)
    if ot.is_ot(number):
        return ot.parse_gloss_answer(data, forms, _clean_gloss, MAX_GLOSS_CHARS)
    known = {f['lemma']: f for f in forms}
    result = {}
    for item in data.get('glosses') or []:
        if not isinstance(item, dict) or item.get('lemma') not in known:
            continue
        gloss = _clean_gloss(item.get('gloss'))
        if gloss and len(gloss) <= MAX_GLOSS_CHARS:
            result[item['lemma']] = {'gloss': gloss, 'note': str(item.get('note') or '')[:300]}
    return result


# ---------------------------------------------------------------------------
# Runs

def _batches(verses, size=BATCH_SIZE):
    """Consecutive batches that keep a chapter together where it fits, so "first mention in
    a chapter" instructions can be followed."""
    batches, current, current_chapter = [], [], None
    for verse in verses:
        chapter = (verse['book_code'], verse['chapter'])
        if current and (len(current) >= size or (chapter != current_chapter and len(current) >= size // 2)):
            batches.append(current)
            current = []
        current.append(verse)
        current_chapter = chapter
    if current:
        batches.append(current)
    return batches


def _sample(verses, count=SAMPLE_SIZE):
    if len(verses) <= count:
        return verses
    rng = random.Random(len(verses))
    picked = set(rng.sample(range(len(verses)), count))
    return [v for i, v in enumerate(verses) if i in picked]


def get_run(number):
    return cache.get(RUN_KEY.format(strongs=number))


def _orphaned(run):
    return (run and run.get('status') == 'running'
            and time.time() - run.get('heartbeat', run['started']) > ORPHAN_SECONDS)


def resume_run(number):
    """Take over a run whose worker died: finish its unfinished batches and glosses here."""
    run = get_run(number)
    if not _orphaned(run):
        return run
    if run.get('resumes', 0) >= MAX_RESUMES:
        run.update(status='failed', finished=time.time(),
                   error='Interrupted too many times (server restarts). What came back can still be reviewed and applied.')
        _save_run(run)
        return run
    # Only one worker may take it over; the lease lapses on its own if that worker dies too.
    if not cache.add(LEASE_KEY.format(run=run['id']), uuid.uuid4().hex, ORPHAN_SECONDS):
        return run
    with _run_lock:
        run = _current_run(number, run['id'])
        if not _orphaned(run):
            return run
        run['resumes'] = run.get('resumes', 0) + 1
        run['heartbeat'] = time.time()
        _save_run(run)
    logger.warning("Resuming word rewrite run %s for Strong's %s (takeover %s)", run['id'], number, run['resumes'])
    threading.Thread(target=_run, args=(number, run['id'], None), name=f"word-rewrite-{run['id']}-resume",
                     daemon=True).start()
    return get_run(number)


def _save_run(run):
    cache.set(RUN_KEY.format(strongs=run['strongs']), run, TTL)


def start_run(number, provider, model_name, instruction, must_contain='', gloss_instruction='', scope='all',
              username='', glosses=True):
    from search.paraphrase import is_allowed_model
    instruction = (instruction or '').strip()
    if not instruction:
        raise RewriteError('Describe the change first.')
    if len(instruction) > MAX_INSTRUCTION_CHARS or len(gloss_instruction or '') > MAX_INSTRUCTION_CHARS:
        raise RewriteError('The instruction is too long.')
    if not is_allowed_model(provider, model_name):
        raise RewriteError('Choose one of the listed models.')
    current = get_run(number)
    if current and current.get('status') == 'running' and not _orphaned(current):
        raise RewriteError('A run for this word is already in progress.')
    verses = load_occurrences(number)
    forms = forms_for(number, verses)
    # Most OT verses have no text of their own (their English is the glosses), so an OT run
    # may be glosses only.
    if not verses and not (ot.is_ot(number) and glosses and forms):
        raise RewriteError(f"No verses contain Strong's {number}." if not ot.is_ot(number) else
                           f"No stored OT text contains {number}; tick the glosses to change how it reads.")
    chosen = _sample(verses) if scope == 'sample' else verses
    batches = _batches(chosen)
    run_id = uuid.uuid4().hex[:12]
    run = {
        'id': run_id, 'strongs': number, 'status': 'running', 'provider': provider, 'model': model_name,
        'instruction': instruction, 'must_contain': (must_contain or '').strip()[:200],
        'gloss_instruction': (gloss_instruction or '').strip(), 'scope': scope, 'glosses': bool(glosses),
        'verse_ids': [v['id'] for v in chosen], 'batch_count': len(batches), 'total_verses': len(verses),
        'started': time.time(), 'heartbeat': time.time(), 'finished': None, 'created_by': username,
        'usage': {'input_tokens': 0, 'output_tokens': 0}, 'error': None,
    }
    for index, batch in enumerate(batches):
        cache.set(BATCH_KEY.format(run=run_id, index=index), {'status': 'pending', 'verses': batch}, TTL)
    _save_run(run)
    threading.Thread(target=_run, args=(number, run_id, forms), name=f'word-rewrite-{run_id}', daemon=True).start()
    return run


def cancel_run(number):
    run = get_run(number)
    if run and run.get('status') == 'running':
        cache.set(CANCEL_KEY.format(run=run['id']), True, TTL)
    return run


def _current_run(number, run_id):
    run = cache.get(RUN_KEY.format(strongs=number))
    return run if run and run.get('id') == run_id else None


def _add_usage(number, run_id, usage):
    run = _current_run(number, run_id)
    if not run:
        return
    for key in ('input_tokens', 'output_tokens'):
        run['usage'][key] += int((usage or {}).get(key) or 0)
    run['heartbeat'] = time.time()
    _save_run(run)


_run_lock = threading.Lock()  # guards read-modify-write of the run record in this process


def _run_batch(number, run_id, index, provider, model_name, instruction, must_contain):
    key = BATCH_KEY.format(run=run_id, index=index)
    try:
        batch = cache.get(key)
        if not batch:
            return
        if cache.get(CANCEL_KEY.format(run=run_id)):
            cache.set(key, {**batch, 'status': 'cancelled'}, TTL)
            return
        from search.paraphrase import PROVIDERS
        cache.set(key, {**batch, 'status': 'running', 'started': time.time()}, TTL)
        verses = batch['verses']
        if ot.is_ot(number):
            system, prompt = ot.VERSE_SYSTEM, ot.verse_prompt(number, instruction, must_contain, verses)
        else:
            system, prompt = VERSE_SYSTEM, verse_prompt(number, instruction, must_contain, verses)
        raw, usage = PROVIDERS[provider](model_name, system, prompt)
        answers = parse_verse_answer(raw, verses)
        proposals = [review_proposal(v, answers.get(v['id']), must_contain) for v in verses]
        cache.set(key, {'status': 'done', 'verses': verses, 'proposals': proposals, 'finished': time.time()}, TTL)
        with _run_lock:
            _add_usage(number, run_id, usage)
    except Exception as exc:
        logger.exception('Word rewrite batch %s/%s failed', run_id, index)
        batch = cache.get(key) or {}
        cache.set(key, {**batch, 'status': 'failed', 'error': f'{type(exc).__name__}: {exc}'[:500]}, TTL)
    finally:
        connections.close_all()


def _heartbeat(number, run_id, stop):
    """Keep the run's heartbeat (and the takeover lease) fresh while this worker works on it."""
    try:
        while not stop.wait(HEARTBEAT_SECONDS):
            with _run_lock:
                run = _current_run(number, run_id)
                if not run or run.get('status') != 'running':
                    return
                run['heartbeat'] = time.time()
                _save_run(run)
            cache.set(LEASE_KEY.format(run=run_id), 'alive', ORPHAN_SECONDS)
    except Exception:
        logger.exception('Word rewrite heartbeat %s failed', run_id)
    finally:
        connections.close_all()


def _finish(number, run_id, **fields):
    with _run_lock:
        run = _current_run(number, run_id)
        if run:
            run.update(finished=time.time(), heartbeat=time.time(), **fields)
            _save_run(run)


def _run(number, run_id, forms):
    """Propose every batch not yet done, then the glosses. Also used to resume (forms=None)."""
    close_old_connections()
    stop = Event()
    try:
        run = _current_run(number, run_id)
        if not run:
            return
        threading.Thread(target=_heartbeat, args=(number, run_id, stop), name=f'word-rewrite-{run_id}-heartbeat',
                         daemon=True).start()
        args = (run['provider'], run['model'], run['instruction'], run['must_contain'])
        # A fresh run has every batch pending; a resumed one skips what already came back
        # ('running' here means the dead worker was in the middle of it).
        todo = [i for i, b in enumerate(batches_of(run)) if b.get('status') in ('pending', 'running')]
        with ThreadPoolExecutor(PARALLEL_BATCHES) as pool:
            for future in [pool.submit(_run_batch, number, run_id, i, *args) for i in todo]:
                future.result()
        cancelled = bool(cache.get(CANCEL_KEY.format(run=run_id)))
        gloss_state = (cache.get(GLOSS_KEY.format(run=run_id)) or {}).get('status')
        if run['glosses'] and gloss_state not in ('done', 'failed'):
            if forms is None:
                forms = forms_for(number)
            # No verse came back (the model or its quota is down): a gloss request would fail too.
            # A glosses-only run (an OT word with no stored text) has no verses to wait for.
            if forms and not cancelled and (proposals_of(run) or not run['verse_ids']):
                _run_glosses(number, run_id, forms)
            else:
                reason = 'Stopped before the glosses.' if cancelled else 'Skipped: no verse proposals came back.'
                cache.set(GLOSS_KEY.format(run=run_id), {'status': 'failed', 'error': reason}, TTL)
        _finish(number, run_id, status='cancelled' if cancelled else 'done')
    except Exception as exc:
        logger.exception('Word rewrite run %s failed', run_id)
        _finish(number, run_id, status='failed', error=f'{type(exc).__name__}: {exc}'[:500])
    finally:
        stop.set()
        cache.delete(LEASE_KEY.format(run=run_id))
        connections.close_all()


def _run_glosses(number, run_id, forms):
    from search.paraphrase import PROVIDERS
    key = GLOSS_KEY.format(run=run_id)
    run = _current_run(number, run_id)
    cache.set(key, {'status': 'running'}, TTL)
    try:
        examples = []
        for proposal in proposals_of(run):
            if proposal.get('new') and len(examples) < 12:
                examples.append((proposal['ref'], proposal['new']))
        if ot.is_ot(number):
            system = ot.GLOSS_SYSTEM
            prompt = ot.gloss_prompt(number, run['instruction'], run['gloss_instruction'], forms, examples)
        else:
            system = GLOSS_SYSTEM
            prompt = gloss_prompt(number, run['instruction'], run['gloss_instruction'], forms, examples)
        raw, usage = PROVIDERS[run['provider']](run['model'], system, prompt)
        cache.set(key, {'status': 'done', 'glosses': parse_gloss_answer(raw, forms, number)}, TTL)
        with _run_lock:
            _add_usage(number, run_id, usage)
    except Exception as exc:
        logger.exception('Word rewrite glosses %s failed', run_id)
        cache.set(key, {'status': 'failed', 'error': f'{type(exc).__name__}: {exc}'[:500]}, TTL)


def batches_of(run):
    if not run:
        return []
    keys = [BATCH_KEY.format(run=run['id'], index=i) for i in range(run['batch_count'])]
    found = cache.get_many(keys)
    return [found.get(key) or {'status': 'missing', 'verses': []} for key in keys]


def proposals_of(run, batches=None):
    proposals = []
    for batch in batches if batches is not None else batches_of(run):
        if batch.get('status') == 'done':
            proposals.extend(batch.get('proposals') or [])
    return proposals


def decisions_of(run):
    if not run:
        return {}
    keys = {DECISION_KEY.format(run=run['id'], verse_id=vid): vid for vid in run['verse_ids']}
    return {keys[key]: value for key, value in cache.get_many(list(keys)).items()}


def decide(number, run_id, verse_id, action, html=None):
    """approve / reject / edit (html = the editor's own version) / reset a verse's proposal."""
    run = get_run(number)
    if not run or run['id'] != run_id or verse_id not in run['verse_ids']:
        raise RewriteError('This run is no longer current; reload the page.')
    key = DECISION_KEY.format(run=run_id, verse_id=verse_id)
    if action == 'reset':
        cache.delete(key)
        return None
    if action not in ('approve', 'reject', 'edit'):
        raise RewriteError('Unknown action.')
    decision = {'action': action, 'at': time.time()}
    if action == 'edit':
        proposal = next((p for p in proposals_of(run) if p['id'] == verse_id), None)
        if proposal is None or not isinstance(html, str):
            raise RewriteError('There is no proposal for this verse yet.')
        html = _newlines(html)
        decision.update(html=html, errors=check_markup(proposal['original'], html))
    cache.set(key, decision, TTL)
    return decision


# ---------------------------------------------------------------------------
# Applying

def _final_html(proposal, decision):
    if not decision or decision.get('action') == 'reject':
        return None
    if decision.get('action') == 'edit':
        return decision['html'] if not decision.get('errors') else None
    return proposal.get('proposed')


def _clear_verse(verse_id, translations):
    from search.models import TranslationUpdates
    from translate.views import _clear_reader_cache, _invalidate_reader_cache, _safe_save_update
    row = execute_query(
        'SELECT book, chapter, startVerse, rbt FROM new_testament.nt WHERE verseID = %s', (verse_id,), fetch='one',
    )
    if not row:
        return None
    book_code, chapter, verse, text = row
    book = _book_name(book_code)
    (_invalidate_reader_cache if translations == 'delete' else _clear_reader_cache)(book, chapter, verse)
    _safe_save_update(TranslationUpdates(
        date=datetime.now(), version='New Testament', reference=f'{book} {chapter}:{verse}',
        update_text=re.sub(r'<a\s+.*?>(.*?)</a>', r'\1', text or ''),
    ))
    return f'{book} {chapter}:{verse}'


def _after_write(number, verse_id, html, translations):
    if ot.is_ot(number):
        return ot.after_write(verse_id, html, translations)
    return _clear_verse(verse_id, translations)


def _write_verses(pairs, number=''):
    """[(verse_id, expected_current, new)] → (written ids, conflict ids). Only rows whose stored
    text (newlines normalised) is still `expected_current` are written."""
    if ot.is_ot(number):
        return ot.write_texts(pairs)
    written, conflicts = [], []
    with transaction.atomic(), connection.cursor() as cursor:
        for verse_id, expected, new in pairs:
            cursor.execute(
                """
                UPDATE new_testament.nt SET rbt = %s
                WHERE verseID = %s AND regexp_replace(rbt, E'\\r\\n?', E'\\n', 'g') = %s
                """,
                (new, verse_id, expected),
            )
            (written if cursor.rowcount else conflicts).append(verse_id)
    return written, conflicts


def _set_glosses(changes, username):
    """changes: [{strongs, lemma, gloss}] → undo records. One InterlinearConfig save for all."""
    from search.models import InterlinearConfig
    from translate.translator import occurrence_keys
    if not changes:
        return []
    records = []
    with transaction.atomic():
        config = InterlinearConfig.objects.select_for_update().order_by('-updated_at').first()
        mapping = dict(config.mapping) if config and isinstance(config.mapping, dict) else {}
        own = occurrence_keys(mapping)      # words glossed by themselves keep their gloss
        with connection.cursor() as cursor:
            for change in changes:
                cursor.execute(
                    'SELECT id, english FROM rbt_greek.strongs_greek '
                    'WHERE strongs = %s AND lemma = %s AND verse <> ALL(%s)',
                    (change['strongs'], change['lemma'], own),
                )
                rows = cursor.fetchall()
                if not rows:
                    continue
                records.append({
                    'strongs': change['strongs'], 'lemma': change['lemma'], 'after': change['gloss'],
                    'mapping_before': mapping.get(change['lemma']), 'had_mapping': change['lemma'] in mapping,
                    'rows': [[row_id, english] for row_id, english in rows],
                })
                cursor.execute(
                    'UPDATE rbt_greek.strongs_greek SET english = %s '
                    'WHERE strongs = %s AND lemma = %s AND verse <> ALL(%s)',
                    (change['gloss'], change['strongs'], change['lemma'], own),
                )
                mapping[change['lemma']] = change['gloss']
        if config:
            config.mapping = mapping
            config.updated_by = username or 'word-rewrite'
            config.save()
        else:
            InterlinearConfig.objects.create(mapping=mapping, updated_by=username or 'word-rewrite')
    from translate.views import clear_rendered_pages
    clear_rendered_pages()
    forget_glosses([change['strongs'] for change in changes])
    return records


def apply(number, run_id, verse_ids, glosses, translations, username):
    """Write the approved verses and the chosen glosses. glosses: [{lemma, gloss}]."""
    if translations not in ('delete', 'keep'):
        raise RewriteError('Choose what happens to the other languages.')
    run = get_run(number)
    if not run or run['id'] != run_id:
        raise RewriteError('This run is no longer current; reload the page.')
    if run['status'] == 'running':
        raise RewriteError('Wait for the run to finish.')
    proposals = {p['id']: p for p in proposals_of(run)}
    decisions = decisions_of(run)
    pairs, skipped = [], []
    for verse_id in dict.fromkeys(verse_ids or []):
        proposal = proposals.get(verse_id)
        decision = decisions.get(verse_id)
        new = _final_html(proposal, decision) if proposal and decision and decision['action'] != 'reject' else None
        if new is None or new == proposal['original']:
            skipped.append(verse_id)
            continue
        pairs.append((verse_id, proposal['original'], new))
    forms = {f['key']: f for f in forms_for(number)} if glosses else {}
    gloss_changes = []
    for item in glosses or []:
        item = item if isinstance(item, dict) else {}
        form = forms.get(item.get('key') or item.get('lemma'))
        gloss = _clean_gloss(item.get('gloss'))
        if form and gloss and len(gloss) <= MAX_GLOSS_CHARS and form['glosses'] != [gloss]:
            gloss_changes.append({'strongs': form.get('strongs'), 'lemma': form['lemma'], 'key': form['key'], 'gloss': gloss})
    if not pairs and not gloss_changes:
        raise RewriteError('Nothing approved to apply.')

    written, conflicts = _write_verses(pairs, number) if pairs else ([], [])
    by_id = {verse_id: (old, new) for verse_id, old, new in pairs}
    verses = []
    for verse_id in written:
        ref = _after_write(number, verse_id, by_id[verse_id][1], translations)
        verses.append({'verse_id': verse_id, 'ref': ref or verse_id, 'before': by_id[verse_id][0], 'after': by_id[verse_id][1]})
    gloss_records = ot.set_glosses(number, gloss_changes) if ot.is_ot(number) else _set_glosses(gloss_changes, username)

    record = {
        'id': uuid.uuid4().hex[:10], 'run': run_id, 'at': time.time(), 'by': username, 'translations': translations,
        'instruction': run['instruction'][:300], 'verses': verses, 'glosses': gloss_records,
        'conflicts': [{'verse_id': c, 'ref': proposals[c]['ref']} for c in conflicts], 'undone': False,
    }
    history = cache.get(HISTORY_KEY.format(strongs=number)) or []
    cache.set(HISTORY_KEY.format(strongs=number), ([record] + history)[:HISTORY_LIMIT], TTL)
    return record


def history(number):
    return cache.get(HISTORY_KEY.format(strongs=number)) or []


def undo(number, record_id, username):
    """Put back what an apply overwrote, where nobody has changed it since."""
    entries = history(number)
    record = next((r for r in entries if r['id'] == record_id), None)
    if record is None:
        raise RewriteError('That change is no longer in the history.')
    if record.get('undone'):
        raise RewriteError('That change was already undone.')
    written, conflicts = _write_verses([(v['verse_id'], v['after'], v['before']) for v in record['verses']], number)
    befores = {v['verse_id']: v['before'] for v in record['verses']}
    for verse_id in written:
        _after_write(number, verse_id, befores[verse_id], record['translations'])
    gloss_kept = []
    if record['glosses'] and ot.is_ot(number):
        gloss_kept = ot.undo_glosses(record['glosses'])
    elif record['glosses']:
        from search.models import InterlinearConfig
        with transaction.atomic():
            config = InterlinearConfig.objects.select_for_update().order_by('-updated_at').first()
            mapping = dict(config.mapping) if config and isinstance(config.mapping, dict) else {}
            with connection.cursor() as cursor:
                for gloss in record['glosses']:
                    if mapping.get(gloss['lemma']) != gloss['after']:
                        gloss_kept.append(gloss['lemma'])
                        continue
                    for row_id, english in gloss['rows']:
                        cursor.execute(
                            'UPDATE rbt_greek.strongs_greek SET english = %s WHERE id = %s AND english = %s',
                            (english, row_id, gloss['after']),
                        )
                    if gloss['had_mapping']:
                        mapping[gloss['lemma']] = gloss['mapping_before']
                    else:
                        mapping.pop(gloss['lemma'], None)
            if config:
                config.mapping = mapping
                config.updated_by = username or 'word-rewrite'
                config.save()
        from translate.views import clear_rendered_pages
        clear_rendered_pages()
        forget_glosses([gloss['strongs'] for gloss in record['glosses']])
    record['undone'] = True
    record['undo'] = {'at': time.time(), 'by': username, 'restored': len(written), 'conflicts': conflicts, 'glosses_kept': gloss_kept}
    cache.set(HISTORY_KEY.format(strongs=number), entries, TTL)
    return record


# ---------------------------------------------------------------------------
# The dashboard's view of a run

def state(number):
    run = resume_run(number)
    if not run:
        return {'run': None}
    batches = batches_of(run)
    proposals = proposals_of(run, batches)
    decisions = decisions_of(run)
    glosses = cache.get(GLOSS_KEY.format(run=run['id'])) or {'status': 'pending' if run['glosses'] else 'off'}
    progress = {
        'batches': len(batches),
        'done': sum(1 for b in batches if b.get('status') == 'done'),
        'failed': [{'index': i, 'error': b.get('error'), 'refs': [v['ref'] for v in b.get('verses') or []]}
                   for i, b in enumerate(batches) if b.get('status') == 'failed'],
        'running': sum(1 for b in batches if b.get('status') == 'running'),
    }
    public_run = {k: v for k, v in run.items() if k != 'verse_ids'}
    public_run['verse_count'] = len(run['verse_ids'])
    return {'run': public_run, 'progress': progress, 'proposals': proposals, 'decisions': decisions, 'glosses': glosses}
