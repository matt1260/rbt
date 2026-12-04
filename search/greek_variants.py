"""
Textual variants in the New Testament interlinear, measured against the Greek text the RBT
translates (new_testament.nt.versetext: Westcott-Hort, with the words NA27/UBS4 add in [ ],
as BibleHub's "Westcott and Hort / [NA27 and UBS4 variants]" prints them).

The interlinear (rbt_greek.strongs_greek) comes from BibleHub's interlinear, whose base is the
Nestle 1904 text. Words Nestle lacks are wrapped in a mark naming the latest edition that has them
(BibleHub, "Interlinear Text Sources: Methodology"):

    {TR} Textus Receptus   ⧼RP⧽ Byzantine Majority   (WH) Westcott-Hort   〈NE〉 Nestle 1904 only
    [NA] Nestle-Aland      ‹SBL› SBL Greek NT        word*  NA and SBL read another word/spelling

So a mark says nothing by itself about the RBT's text: in Acts 2:44 ‹πιστεύοντες ἦσαν› and ‹καὶ›
are SBL readings the RBT text does not have. Each verse is matched word by word against the RBT
text instead; words it lacks are faded, with a note per variant ("πιστεύοντες ἦσαν: the SBL Greek
NT reading; the RBT text has πιστεύσαντες"). Passages Westcott-Hort print in double brackets [[ ]]
(judged not part of the original text: Mark 16:9-20, John 7:53-8:11, Luke 22:43-44 ...) get a
verse note too.

`manage.py build_greek_variant_notes` writes search/data/greek_variant_notes.json from the whole
NT (verse divisions and [[ ]] passages need the neighbouring verses); pages only look it up.
"""
import difflib
import json
import os
import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from html import escape

from django.conf import settings

from search.seo_utils import book_to_slug

TABLE_PATH = os.path.join(settings.BASE_DIR, 'search', 'data', 'greek_variant_notes.json')

EDITION_MARKS = {          # opening mark -> edition named by BibleHub
    '{': 'the Textus Receptus',
    '⧼': 'the Byzantine Majority Text',
    '(': 'Westcott-Hort',
    '〈': 'Nestle 1904',
    '[': 'Nestle-Aland',
    '‹': 'the SBL Greek NT',
}
# STEPBible TAGNT's edition codes, in the order a note lists them, with their names; UBS4 prints
# the same text as NA27. NA28 is named only where NA27 is not there.
TAGNT_EDITIONS = {
    'NA27': 'NA27/UBS4', 'NA28': 'NA28', 'SBL': 'SBL', 'Tyn': 'Tyndale House', 'Treg': 'Tregelles',
    'TR': 'the Textus Receptus', 'Byz': 'the Byzantine text',
}
# Short names for the label over a faded word, most telling first; the note has the full list
TAGNT_SHORT = {'NA27/UBS4': 'NA27', 'NA28': 'NA28', 'SBL': 'SBL', 'the Textus Receptus': 'TR',
               'the Byzantine text': 'Byz', 'Tyndale House': 'THGNT', 'Tregelles': 'Tregelles'}
LABEL_EDITIONS = 3
DOUBLE_BRACKET_NOTE = ('Westcott-Hort print this in double brackets [[ ]]: in their judgment it was '
                       'not part of the original text')
_MARKS = re.compile(r"[‹›\[\]⧼⧽〈〉«»(){}*⇔‿¦ ]")
_PUNCT = re.compile(r"[^\w\s]")
_VOWELS = set('αεηιουω')
_PREFIXES = re.compile(r'^(συ[μγλσ]|συ(?=ζ)|ε[μγ])')

# When less than this share of the RBT verse is found in the interlinear, the two are numbered
# differently (Mat 23:13-14 swap places in some editions) and word-by-word matching would mislead;
# such verses are left unmarked.
MIN_TEXT_COVERAGE = 0.6


def _strip_punct(word):
    """Punctuation and marks off, accents kept ('αὐτῷ,' -> 'αὐτῷ')."""
    return ''.join(c for c in unicodedata.normalize('NFC', _MARKS.sub('', word))
                   if not unicodedata.category(c).startswith('P'))


def _key(word):
    """Unaccented letters only, final sigma and movable nu folded: 'ἐστὶν' -> 'εστι'."""
    word = unicodedata.normalize('NFD', _MARKS.sub('', word or ''))
    word = ''.join(c for c in word if not unicodedata.combining(c))
    word = _PUNCT.sub('', word).lower().replace('ς', 'σ')
    return word[:-1] if len(word) > 3 and word.endswith('ν') else word


def _spelling(key):
    """Fold the spellings editions differ on: ει/ι, αι/ε, doubled letters, assimilated prefixes
    (Δαυείδ / Δαυίδ, κεραία / κερέα, Ἰωάννης / Ἰωάνης, συμβαλεῖν / συνβαλεῖν, ἑαυτῷ / αὑτῷ)."""
    key = _PREFIXES.sub(lambda m: 'συν' if m.group(0).startswith('συ') else 'εν', key)
    if key.startswith('εαυτ'):
        key = key[1:]
    key = key.replace('ει', 'ι').replace('αι', 'ε')
    return re.sub(r'(.)\1', r'\1', key)


def _letters(word):
    """Unaccented letters, final ν kept: 'Ἑσρὼμ' -> 'εσρωμ'."""
    word = unicodedata.normalize('NFD', _MARKS.sub('', word or ''))
    return _PUNCT.sub('', ''.join(c for c in word if not unicodedata.combining(c))).lower()


def _same_name(x, y):
    """One name ending in μ in one edition and ν in the other (Ἑσρώμ / Ἑσρών), from the words
    as printed: the keys drop a final ν, which would also pair Μαριάμ with Μαρία."""
    x, y = _letters(x), _letters(y)
    return len(x) >= 4 and len(x) == len(y) and x[:-1] == y[:-1] and {x[-1], y[-1]} == {'μ', 'ν'}


def _same_word(a, b):
    """The same word spelt differently, not another form: συζητεῖν / συνζητεῖν, οὕτως / οὕτω,
    ἀπ' / ἀπό, τέσσαρα / τέσσερα are; πιστεύοντες / πιστεύσαντες, ἤκουον / ἤκουσεν are not."""
    if a == b:
        return True
    a, b = _spelling(a), _spelling(b)
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    if len(long_) - len(short) == 1 and long_.startswith(short) and len(short) >= 2 and (
            long_[-1] in _VOWELS or (long_[-1] == 'σ' and len(short) >= 3)):
        return True                                  # elision (ἀπ' / ἀπό), movable σ (οὕτω / οὕτως)
    if len(a) == len(b) and len(a) >= 5:
        diff = [(x, y) for x, y in zip(a, b) if x != y]
        if len(diff) == 1 and diff[0][0] in _VOWELS and diff[0][1] in _VOWELS:
            return True                              # one vowel (τέσσαρα / τέσσερα)
    return False


def _editions(words):
    """Edition named by the marks on a run of words ('the SBL Greek NT'), else None."""
    for word in words:
        for opening, edition in EDITION_MARKS.items():
            if opening in word:
                return edition
        if '*' in word:
            return 'Nestle-Aland and SBL'
    return None


def tagnt_reading(ours, tagnt_words, start=0, total=None):
    """
    The editions that read a run of interlinear words the RBT text lacks, named from STEPBible's
    TAGNT ('NA27/UBS4, SBL, Tyndale House, Tregelles, the Textus Receptus and the Byzantine text'
    for Ἀμιναδάβ in Luke 3:33, which only Westcott-Hort lack), or None when TAGNT does not have
    every word outside Westcott-Hort (a Nestle 1904 reading no other edition shares).
    tagnt_words: the verse's TAGNT words (parse_tagnt), with 'editions'; start / total: where the
    run stands in the verse's interlinear words, so that of two such words (the two ἐν of
    1Th 1:5) each is taken for the TAGNT word in its own place.
    """
    total = total or len(ours)
    common = None
    for k, word in enumerate(ours):
        key = _spelling(_key(word))
        if not key:
            continue
        found = [(n, w) for n, w in enumerate(tagnt_words)
                 if not w['wh'] and _spelling(_key(w['greek'])) == key]
        if not found:
            return None
        here = (start + k) / total
        _n, best = min(found, key=lambda f: abs(f[0] / len(tagnt_words) - here))
        common = set(best['editions']) if common is None else common & best['editions']
    if common is None:
        return None
    codes = [c for c in TAGNT_EDITIONS if c in common and not (c == 'NA28' and 'NA27' in common)]
    if not codes:
        return None
    names = [TAGNT_EDITIONS[c] for c in codes]
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]


def _folded(keys):
    return [_spelling(k) for k in keys]


def compare_with_rbt_text(words, rbt_text, prev_text='', next_text=''):
    """
    words: a verse's interlinear words as stored (with marks); rbt_text: the verse's Greek in the
    text the RBT translates; prev_text / next_text: the verses either side (a word the editions
    put in the next verse, Rom 7:9-10, is not a variant).
    Returns (absent, notes): absent[i] is the note for word i when the RBT text lacks it, else
    None; notes lists one line per variant in verse order.
    """
    absent, notes, _supplied = compare_verse(words, rbt_text, prev_text, next_text)
    return absent, notes


def compare_verse(words, rbt_text, prev_text='', next_text='', prev_words=(), next_words=(),
                  tagnt_words=None):
    """
    compare_with_rbt_text, plus the RBT-text (Westcott-Hort) words the interlinear column needs:
    supplied is [(i, rbt_words, note index)], rbt_words standing before interlinear word i (or
    after the last word when i == len(words)). For a changed reading (μίγμα where the RBT text
    has ἕλιγμα) i is the first replaced word, which stays beside it, faded; for words the
    interlinear lacks the note is new. prev_words / next_words: the neighbouring verses'
    interlinear words, so words the editions put in another verse are not supplied twice.
    tagnt_words: the verse's STEPBible TAGNT words, to name the editions a reading comes from
    (tagnt_reading); without them, or where TAGNT cannot place it, the interlinear's mark names it.
    """
    absent = [None] * len(words)
    notes = []
    supplied = []
    if not words:
        return absent, notes, supplied
    text_words = [w for w in (rbt_text or '').split() if _key(w)]
    if not text_words:
        # The whole verse is missing (Acts 8:37): only say so when the interlinear marks it as
        # another edition's reading, so a gap in the column is not taken for a variant.
        edition = _editions(words)
        if edition and edition != 'Westcott-Hort':
            note = f'This verse is not in the RBT Greek text; it comes from {edition}'
            return [note] * len(words), [note], supplied
        return absent, notes, supplied

    a = [_key(w) for w in words]
    b = [_key(w) for w in text_words]
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sum(block.size for block in matcher.get_matching_blocks()) < MIN_TEXT_COVERAGE * len(b):
        return absent, notes, supplied
    opcodes = [op for op in matcher.get_opcodes() if op[0] != 'equal']
    # Words of the RBT text left unmatched anywhere in the verse: an interlinear word found among
    # them only stands elsewhere (word order, Rom 8:14 "υἱοί εἰσιν ⇔ Θεοῦ"); and the same the
    # other way round for RBT-text words the interlinear seems to lack.
    unmatched = Counter(_spelling(k) for _t, _i1, _i2, j1, j2 in opcodes for k in b[j1:j2])
    unmatched_ours = Counter(_spelling(k) for _t, i1, i2, _j1, _j2 in opcodes for k in a[i1:i2] if k)
    prev_keys = _folded(_key(w) for w in (prev_text or '').split() if _key(w))
    next_keys = _folded(_key(w) for w in (next_text or '').split() if _key(w))
    prev_ours = _folded(_key(w) for w in prev_words if _key(w))
    next_ours = _folded(_key(w) for w in next_words if _key(w))

    for tag, i1, i2, j1, j2 in opcodes:
        theirs = [_strip_punct(w) for w in text_words[j1:j2]]
        theirs = [w for w in theirs if w.strip()]
        if tag == 'insert':                          # RBT-text words the interlinear lacks
            span = _folded(b[j1:j2])
            if not theirs or all(unmatched_ours[k] for k in span):
                continue                             # word order only
            if j2 == len(b) and next_ours[:len(span)] == span:
                continue                             # verse division: the next verse has them
            if j1 == 0 and prev_ours[-len(span):] == span:
                continue                             # verse division: the previous verse has them
            notes.append(f'{" ".join(theirs)}: in the RBT text; missing from the interlinear\'s text')
            supplied.append((i1, theirs, len(notes) - 1))
            continue
        ours = words[i1:i2]
        span = _folded(k for k in a[i1:i2] if k)     # marks alone ('⇔') carry no word
        if not span:
            continue
        if tag == 'replace' and (
                (len(ours) == len(theirs) and all(
                    _same_word(x, y) or _same_name(u, v)
                    for x, y, u, v in zip(a[i1:i2], b[j1:j2], ours, text_words[j1:j2])))
                or _spelling(''.join(a[i1:i2])) == _spelling(''.join(b[j1:j2]))):
            continue                                 # spelling or word division (ὅ τι / ὅτι)
        if tag == 'delete':
            if all(unmatched[k] for k in span):
                continue                             # word order only
            if i2 == len(words) and next_keys[:len(span)] == span:
                continue                             # verse division: starts the next verse
            if i1 == 0 and span and prev_keys[-len(span):] == span:
                continue                             # verse division: ends the previous verse
        shown = ' '.join(w for w in (_strip_punct(w) for w in ours) if w.strip())
        reading = tagnt_reading(ours, tagnt_words, i1, len(words)) if tagnt_words else None
        edition = _editions(ours)
        if reading:
            source = f'the reading of {reading}'
        else:
            source = f'{edition} reading' if edition else 'Nestle 1904 reading'
        if theirs:
            note = f'{shown}: {source}; the RBT text has {" ".join(theirs)}'
        else:
            note = f'{shown}: {source}; not in the RBT text'
        notes.append(note)
        if theirs:
            supplied.append((i1, theirs, len(notes) - 1))
        for i in range(i1, i2):
            if a[i]:
                absent[i] = note
    return absent, notes, supplied


def _bracketed_form(word):
    """Punctuation off but the single brackets kept: '[παρ]ἀκολουθήσει', 'αὐτὸ],' -> 'αὐτὸ]'."""
    word = unicodedata.normalize('NFC', word.replace('[[', '').replace(']]', ''))
    return ''.join(c for c in word if c in '[]' or not unicodedata.category(c).startswith('P'))


NA27_NOTE = ('{words}: not in Westcott-Hort; NA27 and UBS4 have it from the earliest witnesses, '
             'and the RBT keeps it (in [ ] in the RBT\'s Greek)')


def bracket_spans(rbt_text):
    """
    The stretches of the verse inside single brackets [ ], as lists of indices into the verse's
    words (the words compare_verse matches: rbt_text.split() less those with no letters).
    [[ ]] passages are not included. '[παρ]ἀκολουθήσει' is a stretch of one word.
    """
    text_words = [w for w in (rbt_text or '').split() if _key(w)]
    spans, current = [], None
    for j, word in enumerate(text_words):
        word = word.replace('[[', '').replace(']]', '')
        if '[' in word:
            current = []
        if current is not None:
            current.append(j)
        if ']' in word and current is not None:
            spans.append(current)
            current = None
    return spans


def na27_additions(rbt_text, tagnt_words):
    """
    The bracket stretches of the verse that are words NA27/UBS4 add to Westcott-Hort (Mat 27:16
    [Ἰησοῦν]), as against Westcott-Hort's own brackets for words they doubted (1Co 7:5 [ἂν]).
    tagnt_words: the verse's words in STEPBible's TAGNT (parse_tagnt), each with 'wh' (Westcott-
    Hort has it). A stretch is an addition when its words occur in the verse more often than
    Westcott-Hort has them. Returns [(indices, the words as printed: '[Ἰησοῦν]')].
    """
    text_words = [w for w in (rbt_text or '').split() if _key(w)]
    keys = [_spelling(_key(w)) for w in text_words]
    in_wh = Counter(_spelling(_key(w['greek'])) for w in tagnt_words if w['wh'])
    surplus = Counter(keys)
    surplus.subtract(in_wh)
    found = []
    for span in bracket_spans(rbt_text):
        span_keys = [keys[j] for j in span]
        if all(surplus[k] > 0 for k in span_keys):
            for k in span_keys:
                surplus[k] -= 1
            found.append((span, ' '.join(_bracketed_form(text_words[j]) for j in span)))
    return found


def matched_words(words, rbt_text):
    """{interlinear word index: RBT-text word index} for the words the two have in common
    (matched as compare_verse matches them; a spelling difference still counts as the same word)."""
    text_words = [w for w in (rbt_text or '').split() if _key(w)]
    a = [_key(w) for w in words]
    b = [_key(w) for w in text_words]
    pairs = {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == 'equal' or (tag == 'replace' and i2 - i1 == j2 - j1 and all(
                _same_word(a[i], b[j]) or _same_name(words[i], text_words[j])
                for i, j in zip(range(i1, i2), range(j1, j2)))):
            pairs.update(zip(range(i1, i2), range(j1, j2)))
    return pairs


def double_bracket_verses(verses):
    """
    verses: [(verse_ref, rbt_text)] in reading order. {ref: note} for the verses whose text lies,
    wholly or in part, inside Westcott-Hort's [[ ]]; a part is quoted (Luke 24:6).
    """
    marked = {}
    inside = False
    for ref, text in verses:
        text = text or ''
        parts = []                                   # bracketed stretches of this verse
        start = 0 if inside else None
        for m in re.finditer(r'\[\[|\]\]', text):
            if m.group(0) == '[[':
                inside, start = True, m.end()
            else:
                if start is not None:
                    parts.append(text[start:m.start()])
                inside, start = False, None
        if inside and start is not None:
            parts.append(text[start:])
        if not parts:
            continue
        whole = ' '.join(parts).split() == re.sub(r'\[\[|\]\]', ' ', text).split()
        if whole:
            marked[ref] = DOUBLE_BRACKET_NOTE
        else:
            quoted = ' … '.join(' '.join(_strip_punct(w) for w in p.split() if _strip_punct(w))
                                for p in parts)
            marked[ref] = DOUBLE_BRACKET_NOTE.replace('print this', f'print “{quoted}”')
    return marked


@lru_cache(maxsize=1)
def _table():
    try:
        with open(TABLE_PATH, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def supplied_word_keys():
    """(strongs, lemma) of every RBT-text word the table puts into the interlinear column."""
    return {(str(w['strongs']), w['lemma'])
            for entry in _table().values() for group in entry.get('supplied') or []
            for w in group['words']}


def verse_variants(verse_ref):
    """{'notes': [...], 'words': {'04': note index}} for 'Act.2.44', or None."""
    return _table().get(verse_ref)


# Short names for the label over a faded word
SHORT_EDITIONS = {
    'the Textus Receptus': 'Textus Receptus',
    'the Byzantine Majority Text': 'Byzantine',
    'Nestle 1904': 'Nestle 1904',
    'Nestle-Aland': 'Nestle-Aland',
    'the SBL Greek NT': 'SBL',
    'Nestle-Aland and SBL': 'NA · SBL',
    'Westcott-Hort': 'Westcott-Hort',
}


def edition_label(note):
    """'μίγμα: Nestle 1904 reading; the RBT text has ἕλιγμα' -> 'Nestle 1904';
    'Ἀμιναδὰβ: the reading of NA27/UBS4, SBL, …, the Textus Receptus and the Byzantine text; …'
    -> 'NA27 · SBL · TR +3'"""
    m = re.search(r': the reading of (.+?);', note or '')
    if m:
        names = re.split(r', | and ', m.group(1))
        short = sorted((TAGNT_SHORT.get(n, n) for n in names),
                       key=lambda n: list(TAGNT_SHORT.values()).index(n)
                       if n in TAGNT_SHORT.values() else 99)
        more = len(short) - LABEL_EDITIONS
        return ' · '.join(short[:LABEL_EDITIONS]) + (f' +{more}' if more > 0 else '')
    m = re.search(r': (.+?) reading;', note or '') or re.search(r'it comes from (.+)$', note or '')
    return SHORT_EDITIONS.get(m.group(1), m.group(1)) if m else ''


def splice_rbt_words(words, entry):
    """
    words: a verse's interlinear words in order, dicts with 'seq' ('13'); entry: its
    verse_variants() entry. Returns the column as the RBT text reads it: every word gets
    kind 'text' (in both), 'variant' (not in the RBT text: shown faded, beside the word that
    replaced it) or 'rbt' (an RBT-text word the interlinear lacks, a dict of entry['supplied']
    with 'supplied' True); group is the note index joining a reading to the words it replaces,
    variant the note, edition the short name of the variant's edition. na27 is True for a word
    NA27/UBS4 add to Westcott-Hort that the RBT keeps (in [ ] in its Greek), note then saying so.
    """
    entry = entry or {}
    notes = entry.get('notes') or []
    faded = entry.get('words') or {}
    added = entry.get('na27') or {}                  # seq -> note index: NA27/UBS4 words
    supplied = defaultdict(list)                     # seq ('' = after the last word) -> groups
    for group in entry.get('supplied') or []:
        supplied[group.get('before', '')].append(group)

    def rbt_words(at):
        for group in supplied.get(at, []):
            note = notes[group['note']] if group['note'] < len(notes) else None
            for word in group['words']:
                na27 = word.get('na27')
                if na27 is not None and na27 < len(notes):
                    note = notes[na27]
                yield dict(word, kind='rbt', supplied=True, group=group['note'],
                           variant=None, note=note, edition='', na27=na27 is not None)

    column = []
    for word in words:
        column.extend(rbt_words(word['seq']))
        if word['seq'] in faded:
            note = notes[faded[word['seq']]]
            column.append(dict(word, kind='variant', group=faded[word['seq']], variant=note,
                               note=note, edition=edition_label(note), na27=False))
        elif word['seq'] in added:
            column.append(dict(word, kind='text', group=None, variant=None,
                               note=notes[added[word['seq']]], edition='', na27=True))
        else:
            column.append(dict(word, kind='text', group=None, variant=None, note=None, edition='',
                               na27=False))
    column.extend(rbt_words(''))
    return column


def compare_texts_url(book, chapter, verse):
    """BibleHub's page listing the verse in every Greek edition."""
    slug = (book_to_slug(book) or str(book).lower().replace(' ', '-')).replace('-', '_')
    return f'https://biblehub.com/texts/{slug}/{int(chapter)}-{int(verse)}.htm'


def variants_note_html(entry, book, chapter, verse):
    """The note under the interlinear for a verse with variants or a [[ ]] passage."""
    if not entry or not entry.get('notes'):
        return ''
    items = ''.join(f'<li>{escape(n)}</li>' for n in entry['notes'])
    if entry.get('words') or entry.get('supplied'):
        intro = ('The RBT translates the Westcott-Hort Greek text, keeping the words of the earliest '
                 'witnesses that NA27 and UBS4 add to it (in [ ] in the RBT\'s Greek). The interlinear '
                 'comes from the Nestle 1904 text with readings from other editions; where they '
                 'differ, the RBT text\'s word stands in the line and the other reading is kept '
                 'beside it, faded and labelled with the editions that read it. A faded word on its '
                 'own is not in the RBT\'s Greek text at all.')
    else:
        intro = 'About the Greek text of this verse:'
    credit = ''
    if any(w.get('source') == 'tagnt'
           for group in entry.get('supplied') or [] for w in group['words']):
        credit = ('<p class="nt-variant-credit">Parsing of Westcott-Hort words the interlinear '
                  'lacks: <a href="https://github.com/STEPBible/STEPBible-Data" target="_blank" '
                  'rel="noopener">STEPBible TAGNT</a> (CC BY 4.0).</p>')
    return (
        '<div class="nt-variant-note">'
        f'<p>{intro}</p><ul>{items}</ul>'
        f'<a href="{compare_texts_url(book, chapter, verse)}" target="_blank" rel="noopener">'
        'Compare the Greek editions of this verse</a>'
        f'{credit}'
        '</div>\n'
    )


GREEK_TEXT_LEGEND = {
    'na27': ('<span class="gk-na27">[ ]</span> Not in Westcott-Hort: NA27 and UBS4 add it from the '
             'earliest witnesses, and the RBT keeps it.'),
    'wh': ('<span class="gk-wh">[ ]</span> Westcott and Hort\'s own brackets: they printed it, but '
           'were not sure it belongs to the text.'),
    'whh': ('<span class="gk-whh">[[ ]]</span> Westcott and Hort\'s double brackets: in their judgment '
            'it was not part of the original text.'),
    'whh_inside': ('<span class="gk-whh">[[ ]]</span> This verse lies inside a passage Westcott and Hort '
                   'print in double brackets: in their judgment it was not part of the original text.'),
}
_TITLES = {
    'na27': 'Not in Westcott-Hort; NA27 and UBS4 add it from the earliest witnesses, and the RBT keeps it',
    'wh': 'Westcott and Hort print this in brackets: they were not sure it belongs to the text',
    'whh': 'Westcott and Hort print this in double brackets: in their judgment not part of the original text',
}


def _na27_keys(entry):
    """Counter of the bracketed words the verse's notes name as NA27/UBS4 additions."""
    keys = Counter()
    for note in (entry or {}).get('notes') or []:
        words, _, rest = note.partition(': ')
        if rest.startswith('not in Westcott-Hort; NA27'):
            keys.update(_key(m) for m in re.findall(r'\[([^\[\]]+)\]', words))
    return keys


def greek_text_html(text, entry):
    """
    The verse's Greek text (Westcott-Hort with the NA27/UBS4 words the RBT keeps) as HTML, each
    bracketed stretch marked as what it is, and the legend for the kinds present:
    ('…<span class="gk-na27" title="…">[Ἰησοῦν]</span> Βαραββᾶν', ['na27']).
      [ ]  NA27/UBS4 addition (named in the verse's notes)   -> gk-na27
      [ ]  Westcott-Hort's own brackets (words they doubted) -> gk-wh
      [[ ]] Westcott-Hort's double brackets                  -> gk-whh
    A verse inside a [[ ]] passage that opens in an earlier verse (Mark 16:12) is marked whole.
    """
    text = text or ''
    na27 = _na27_keys(entry)
    notes = (entry or {}).get('notes') or []
    tokens = re.split(r'(\[\[|\]\]|\[|\])', text)
    first_double = next((t for t in tokens if t in ('[[', ']]')), None)
    in_double = first_double == ']]' or (first_double is None and DOUBLE_BRACKET_NOTE in notes)
    kinds, out, single = [], [], None
    if in_double:
        out.append(f'<span class="gk-whh" title="{_TITLES["whh"]}">')
        kinds.append('whh' if first_double else 'whh_inside')

    def close_single(closing):
        nonlocal single
        inner = ''.join(single)
        kind = 'wh'
        if na27[_key(inner)] > 0:
            na27[_key(inner)] -= 1
            kind = 'na27'
        if kind not in kinds:
            kinds.append(kind)
        out.append(f'<span class="gk-{kind}" title="{_TITLES[kind]}">[{escape(inner)}{closing}</span>')
        single = None

    for token in tokens:
        if token == '[[' and not in_double:
            in_double = True
            out.append(f'<span class="gk-whh" title="{_TITLES["whh"]}">[[')
            if 'whh' not in kinds:
                kinds.append('whh')
        elif token == ']]' and in_double:
            in_double = False
            out.append(']]</span>')
        elif token == '[' and single is None:
            single = []
        elif token == ']' and single is not None:
            close_single(']')
        elif single is not None:
            single.append(token)
        else:
            out.append(escape(token))
    if single is not None:                       # a bracket the next verse closes
        close_single('')
    if in_double:
        out.append('</span>')
    return ''.join(out), kinds
