"""
The Old Testament side of the AI word rewrite (translate/word_rewrite.py): which texts contain a
Hebrew Strong's number, how they are written back, and the interlinear glosses.

A Hebrew number is written 'H4872' (or 'H1121a' for a lettered entry); NT numbers are bare digits,
so the two never share a run, a decision or a history in the cache.

Texts (see ot_editor.py, which edits the same columns one verse at a time):
- Genesis has two: the RBT Hebrew literal (genesis.html) and the paraphrase (genesis.rbt_reader).
- Every other book has a paraphrase on the verse's first word row (hebrewdata.html, '-01'),
  mirrored to old_testament.ot.html. Its word-for-word reading is built from the word glosses,
  so for most verses the glosses are the only English the word has.
A text to edit is identified as '<verse ref>:<field>', e.g. 'Exo.3.14:paraphrase'.

Glosses belong to a word form: the same consonants (with any attached prefixes and suffixes) and
the same morphology, among the rows that carry this Strong's number. A gloss change writes those
rows only, so a homograph with another Strong's number keeps its own gloss, and rows marked
unique (uniq = 1, defined one by one in the editor) are left alone.
"""
import re
from collections import Counter

from django.db import connection, transaction

from search.db_utils import execute_query
from search.word_occurrences import forget_hebrew_glosses

EDIT_URL = '/translate/ot/?ref={ref}'
# Cantillation marks, meteg, paseq and sof pasuq: dropped when a form is shown.
ACCENTS_RE = re.compile('[֑-ֽ֯׀׃׆]')
NUMBER_RE = re.compile(r'^\s*[Hh]\s*0*(\d{1,4})([a-zA-Z]?)\s*$')
PART_RE = re.compile(r'^(H\d+[a-z]?)=([^=]*)=(.*)$')


def normalize(value):
    """'H4872', 'h04872', 'H1121a' → 'H4872' / 'H1121a'; anything else → None."""
    match = NUMBER_RE.match(str(value or ''))
    if not match or match.group(1).strip('0') == '':
        return None
    return f'H{int(match.group(1))}{match.group(2).lower()}'


def is_ot(number):
    return str(number or '').startswith('H')


def pattern(number):
    """Postgres/Python regex for the number inside hebrewdata.strongs
    ('H9001=ו=seq/H0559=אָמַר=to say'). 'H1121' also matches the lettered H1121a and H1121b."""
    digits, letter = re.match(r'H(\d+)([a-z]?)', number).groups()
    return rf'(^|/)H0*{digits}{letter or "[a-z]?"}='


def display(pointed):
    return ACCENTS_RE.sub('', pointed or '').strip()


def entry(number, strongs_text):
    """(Hebrew lemma, meaning) of the number's part of a strongs field."""
    target = re.compile(pattern(number).replace('(^|/)', '^'))
    for part in (strongs_text or '').split('/'):
        if target.search(part):
            match = PART_RE.match(part)
            if match:
                return match.group(2), match.group(3).split('_§')[0].strip()
    return '', ''


def _book_name(code):
    from translate.ot_editor import _book_name as name
    return name(code)


def _verse_parts(vref):
    code, chapter, verse = vref.split('.')
    return code, int(chapter), int(verse)


# ---------------------------------------------------------------------------
# Loading

def word_rows(number):
    """Every word row carrying the number, in canonical order: (id, ref, eng, strongs, pointed,
    consonants, morph, morphology, uniq)."""
    return execute_query(
        """
        SELECT id, ref, eng, strongs, combined_heb_niqqud, combined_heb, morph, morphology, uniq
        FROM old_testament.hebrewdata WHERE strongs ~ %s ORDER BY id
        """,
        (pattern(number),), fetch='all',
    ) or []


def verse_refs(rows):
    return list(dict.fromkeys(row[1].split('-')[0] for row in rows))


def _texts(vrefs):
    """{vref: [(field, html)]}: the stored texts of these verses that have any."""
    texts = {}
    gen = [v for v in vrefs if v.startswith('Gen.')]
    other = [v for v in vrefs if not v.startswith('Gen.')]
    if gen:
        from search.models import Genesis
        wanted = {_verse_parts(v)[1:]: v for v in gen}
        for row in Genesis.objects.filter(chapter__in={c for c, _v in wanted}).values('chapter', 'verse', 'html', 'rbt_reader'):
            vref = wanted.get((row['chapter'], row['verse']))
            if vref:
                texts[vref] = [(field, html) for field, html in (('literal', row['html']), ('paraphrase', row['rbt_reader']))
                               if (html or '').strip()]
    if other:
        first = dict(execute_query(
            'SELECT ref, html FROM old_testament.hebrewdata WHERE ref = ANY(%s)', ([v + '-01' for v in other],), fetch='all',
        ) or [])
        missing = [v for v in other if first.get(v + '-01') is None]
        mirror = dict(execute_query(
            'SELECT ref, html FROM old_testament.ot WHERE ref = ANY(%s)', (missing,), fetch='all',
        ) or []) if missing else {}
        for vref in other:
            html = first.get(vref + '-01')
            if html is None:
                html = mirror.get(vref)
            if (html or '').strip():
                texts[vref] = [('paraphrase', html)]
    return texts


def load_occurrences(number, newlines, max_texts, error):
    """Every stored text of a verse containing the number, in canonical order, with the verse's
    Hebrew words. Genesis verses give two texts."""
    rows = word_rows(number)
    vrefs = verse_refs(rows)
    texts = _texts(vrefs)
    if sum(len(t) for t in texts.values()) > max_texts:
        raise error(f"Strong's {number} is in more than {max_texts} verse texts; that is too many for one run.")
    words = _verse_words([v for v in vrefs if v in texts], number)
    entry_lemma, meaning = entry(number, rows[0][3]) if rows else ('', '')
    items = []
    for vref in vrefs:
        if vref not in texts:
            continue
        code, chapter, verse = _verse_parts(vref)
        book = _book_name(code)
        for field, html in texts[vref]:
            label = f'{book} {chapter}:{verse}'
            if code == 'Gen':
                label += ' · ' + ('literal' if field == 'literal' else 'paraphrase')
            item = {
                'id': f'{vref}:{field}', 'vref': vref, 'field': field, 'book_code': code, 'book': book,
                'chapter': chapter, 'verse': verse, 'ref': label, 'html': newlines(html),
                'edit_url': EDIT_URL.format(ref=vref), 'words': words.get(vref, []),
                'kind': 'RBT Hebrew literal (word for word)' if field == 'literal' else 'paraphrase',
                'entry': (entry_lemma, meaning),
            }
            item['line'] = hebrew_line(item)
            items.append(item)
    return items


def _verse_words(vrefs, number):
    if not vrefs:
        return {}
    target = re.compile(pattern(number))
    words = {}
    for start in range(0, len(vrefs), 500):
        chunk = vrefs[start:start + 500]
        for row_id, ref, eng, strongs, pointed, morph in execute_query(
            """
            SELECT id, ref, eng, strongs, combined_heb_niqqud, morph FROM old_testament.hebrewdata
            WHERE split_part(ref, '-', 1) = ANY(%s) ORDER BY ref
            """,
            (chunk,), fetch='all',
        ) or []:
            words.setdefault(ref.split('-')[0], []).append({
                'id': row_id, 'strongs': strongs or '', 'lemma': display(pointed), 'morph': morph or '',
                'gloss': eng or '', 'target': bool(target.search(strongs or '')),
            })
    return words


def hebrew_line(item):
    """'וַיֹּאמֶר(and he is saying) … ⟦אֶהְיֶה(I am) H1961 הָיָה “to be” · HVqi1cs⟧ …'"""
    lemma, meaning = item['entry']
    parts = []
    for word in item['words']:
        text = f"{word['lemma']}({word['gloss']})"
        if word['target']:
            text = f"⟦{text} {lemma} “{meaning}” · {word['morph']}⟧"
        parts.append(text)
    return ' '.join(parts)


def forms(number, rows=None):
    """The word's forms: same consonants and morphology. [{key, lemma (pointed), consonants,
    morphs, count, glosses, gloss, refs, unique}]."""
    found = {}
    for row_id, ref, eng, _strongs, pointed, consonants, morph, morphology, uniq in rows if rows is not None else word_rows(number):
        key = f'{consonants or ""}|{morph or ""}'
        form = found.setdefault(key, {
            'key': key, 'consonants': consonants or '', 'pointings': Counter(), 'morphs': [morph] if morph else [],
            'morphology': morphology or '', 'count': 0, 'glosses': [], 'refs': [], 'unique': 0,
        })
        if str(uniq) == '1':
            form['unique'] += 1  # defined one by one in the editor; a form gloss leaves it alone
            continue
        form['count'] += 1
        form['pointings'][display(pointed)] += 1
        if (eng or '') not in form['glosses']:
            form['glosses'].append(eng or '')
        vref = ref.split('-')[0]
        if len(form['refs']) < 3:
            code, chapter, verse = _verse_parts(vref)
            label = f'{_book_name(code)} {chapter}:{verse}'
            if label not in form['refs']:
                form['refs'].append(label)
    result = []
    for form in found.values():
        if not form['count']:
            continue
        form['lemma'] = form.pop('pointings').most_common(1)[0][0] or form['consonants']
        form['gloss'] = form['glosses'][0] if form['glosses'] else ''
        result.append(form)
    return sorted(result, key=lambda f: -f['count'])


def verse_count(rows):
    return len(verse_refs(rows))


# ---------------------------------------------------------------------------
# Prompts

VERSE_SYSTEM = """You edit the RBT (Real Bible Translation), a deliberately literal English translation of the
Hebrew Bible (Old Testament), stored as HTML. The editor wants every occurrence of one Hebrew word changed
as their instruction says. You get the verse texts that contain the word. For each one: its id, which
text it is (the RBT Hebrew literal, which follows the Hebrew word for word, or the paraphrase, a more
readable rendering of the same verse), its Hebrew words with their interlinear glosses and the target
word marked ⟦…⟧ with its Strong's entry and morphology, and its current HTML. A Hebrew word can carry
attached prefixes (and, the, to, in, from) and suffixes (his, my, them); its English may include them.

For each text, find the English that renders the marked Hebrew word (also in an <h5> heading or an
image caption inside the verse, if the instruction covers those) and make only the change the
instruction asks for. Keep every other word, punctuation mark, tag, attribute, colour span, footnote
link, image and heading exactly as it is. Don't correct or improve anything else. The RBT's unusual
wording is deliberate; never replace it with traditional Bible wording.

Answer with JSON only, no commentary:
{"verses": [{"id": "<text id>",
  "current": "<the visible text that renders the word now, as it reads; \\"\\" if the text doesn't render it>",
  "edits": [{"find": "<an exact substring of the HTML, copied character for character, including any tags and entities, long enough to occur only once in it>",
             "replace": "<the HTML that replaces it>"}],
  "new": "<the visible text that renders the word after your edits>",
  "confidence": "high" | "medium" | "low",
  "note": "<one short sentence when confidence isn't high or you made a judgment call, else \\"\\">"}]}

Rules for edits:
- "find" never starts or ends inside a tag, and never changes a tag's attributes (href, src, class of links).
- You may add or remove <span style="color: …;"> or <span class="…"> wrappers, <em> and <strong> if the instruction asks.
- No change needed: "edits": [] (the text may already read as the instruction wants).
- Several edits are fine when the word is rendered in several places.
- Return every id you were given, in the same order."""

GLOSS_SYSTEM = """The RBT interlinear shows a short English gloss under each Hebrew word. A gloss belongs to one
word form (its consonants with any attached prefixes and suffixes, and its morphology) and is shown for
that form everywhere; in most Old Testament books the word-for-word reading is made of these glosses.
The editor has changed how one Hebrew word is translated. Propose the gloss each form should now have:
consistent with the new rendering and the editor's instruction, true to the form (stem, conjugation,
person, gender, number, state, and the meaning of its prefixes and suffixes, e.g. "and", "the", "to",
"his"), and in the style of the current glosses: short, slashes for alternatives only where the current
glosses use them, and capitals where the current gloss or the new rendering has them (names and titles
keep their capitals). If a current gloss already fits, return it unchanged.

Answer with JSON only:
{"glosses": [{"form": "<the form id exactly as given, e.g. F3>", "gloss": "<new gloss>", "note": "<short reason when it changed, else \\"\\">"}]}"""


def verse_prompt(number, instruction, must_contain, items):
    lemma, meaning = items[0]['entry'] if items else ('', '')
    blocks = [f"Strong's {number} ({lemma}, “{meaning}”).", f"Editor's instruction:\n{instruction.strip()}"]
    if must_contain:
        blocks.append(f'After your edits, each text that renders the word should contain: “{must_contain}”.')
    for item in items:
        blocks.append(f"--- id: {item['id']} ({item['ref']}; {item['kind']})\nHebrew: {item['line']}\nHTML:\n{item['html']}")
    return '\n\n'.join(blocks)


def gloss_prompt(number, instruction, gloss_instruction, form_list, examples):
    rows = word_rows(number)
    lemma, meaning = entry(number, rows[0][3]) if rows else ('', '')
    lines = [f"Strong's {number} ({lemma}, “{meaning}”).", f'How the editor changed the RBT text:\n{instruction.strip()}']
    if gloss_instruction:
        lines.append(f"Editor's guidance for the glosses:\n{gloss_instruction.strip()}")
    if examples:
        lines.append('How the word now reads in some verses:\n' + '\n'.join(f'- {ref}: {text}' for ref, text in examples))
    lines.append('Forms:\n' + '\n'.join(
        f"- F{i + 1} | {f['lemma']} | morphology: {', '.join(f['morphs']) or '?'} ({f['morphology'] or '?'}) | "
        f"{f['count']}× | current gloss: {' / '.join(g for g in f['glosses'] if g) or '(none)'}"
        for i, f in enumerate(form_list)
    ))
    return '\n\n'.join(lines)


def parse_gloss_answer(data, form_list, clean, max_chars):
    """{form key: {gloss, note}} from the model's JSON (forms are numbered F1… in the prompt)."""
    result = {}
    for item in data.get('glosses') or []:
        if not isinstance(item, dict):
            continue
        match = re.match(r'^\s*F(\d+)\s*$', str(item.get('form') or ''))
        if not match or not 1 <= int(match.group(1)) <= len(form_list):
            continue
        gloss = clean(item.get('gloss'))
        if gloss and len(gloss) <= max_chars:
            result[form_list[int(match.group(1)) - 1]['key']] = {'gloss': gloss, 'note': str(item.get('note') or '')[:300]}
    return result


# ---------------------------------------------------------------------------
# Writing

def _genesis_column(field):
    from translate.ot_editor import GENESIS_COLUMNS
    return GENESIS_COLUMNS[field]


def write_texts(triples):
    """[(text id, expected current, new)] → (written ids, conflict ids). A text is written only
    where what is stored (newlines normalised) is still `expected`."""
    from search.models import Genesis
    normal = "regexp_replace({col}, E'\\\\r\\\\n?', E'\\\\n', 'g') = %s"
    written, conflicts = [], []
    with transaction.atomic(), connection.cursor() as cursor:
        for text_id, expected, new in triples:
            vref, field = text_id.rsplit(':', 1)
            code, chapter, verse = _verse_parts(vref)
            if code == 'Gen':
                column = _genesis_column(field)
                cursor.execute(
                    f'UPDATE {Genesis._meta.db_table} SET {column} = %s WHERE chapter = %s AND verse = %s AND '
                    + normal.format(col=column),
                    (new, chapter, verse, expected),
                )
                ok = cursor.rowcount > 0
            else:
                # The paraphrase is read from the '-01' row, or from ot.html when that row has
                # none (as ot_editor._stored_text does); both are written, as the editor does.
                cursor.execute(
                    'UPDATE old_testament.hebrewdata SET html = %s WHERE ref = %s AND ' + normal.format(col='html'),
                    (new, vref + '-01', expected),
                )
                ok = cursor.rowcount > 0
                if not ok:
                    cursor.execute(
                        'UPDATE old_testament.ot SET html = %s WHERE ref = %s AND ' + normal.format(col='html')
                        + ' AND NOT EXISTS (SELECT 1 FROM old_testament.hebrewdata WHERE ref = %s AND html IS NOT NULL)',
                        (new, vref, expected, vref + '-01'),
                    )
                    ok = cursor.rowcount > 0
                if ok:
                    cursor.execute('UPDATE old_testament.hebrewdata SET html = %s WHERE ref = %s', (new, vref + '-01'))
                    cursor.execute('UPDATE old_testament.ot SET html = %s WHERE ref = %s', (new, vref))
            (written if ok else conflicts).append(text_id)
    return written, conflicts


def after_write(text_id, html, translations):
    """Clear the verse's reader cache (and, for a paraphrase, its translations if asked) and log it."""
    from translate.ot_editor import TEXT_LABELS, TEXT_LOG_VERSIONS, _log, _reference_label
    from translate.views import _clear_reader_cache, _invalidate_reader_cache
    vref, field = text_id.rsplit(':', 1)
    code, chapter, verse = _verse_parts(vref)
    # Translations are made from the paraphrase; the Genesis literal never had any.
    clear = _invalidate_reader_cache if field == 'paraphrase' and translations == 'delete' else _clear_reader_cache
    clear(_book_name(code), chapter, verse)
    _log(TEXT_LOG_VERSIONS.get((code, field), 'Paraphrase'), vref,
         f'Updated {TEXT_LABELS[field]} for {_reference_label(vref)}: {html}')
    label = f'{_book_name(code)} {chapter}:{verse}'
    return label + (f' · {field}' if code == 'Gen' else '')


def rebuild_literals(vrefs):
    """ot.literal is each verse's glosses in word order (ot_editor._rebuild_literal, for many)."""
    vrefs = list(dict.fromkeys(vrefs))
    for start in range(0, len(vrefs), 500):
        chunk = vrefs[start:start + 500]
        rows = execute_query(
            "SELECT ref, eng FROM old_testament.hebrewdata WHERE split_part(ref, '-', 1) = ANY(%s) ORDER BY ref",
            (chunk,), fetch='all',
        ) or []
        glosses = {}
        for ref, eng in rows:
            glosses.setdefault(ref.split('-')[0], []).append(eng)
        refs = list(glosses)
        literals = [' '.join(filter(None, glosses[r])).replace('אֵת- ', 'אֵת-') for r in refs]
        execute_query(
            'UPDATE old_testament.ot o SET literal = v.lit FROM unnest(%s::text[], %s::text[]) AS v(ref, lit) WHERE o.ref = v.ref',
            (refs, literals), fetch=None,
        )


def _forget(records):
    for consonants in {record['key'].split('|', 1)[0] for record in records}:
        forget_hebrew_glosses('combined_heb', consonants)


def set_glosses(number, changes):
    """changes: [{key, gloss}] → undo records [{key, lemma, after, rows: [[id, eng]], refs}]."""
    from translate.ot_editor import _log
    if not changes:
        return []
    known = {f['key']: f for f in forms(number)}
    records, touched = [], []
    with transaction.atomic(), connection.cursor() as cursor:
        for change in changes:
            form = known.get(change['key'])
            if not form:
                continue
            consonants, morph = change['key'].split('|', 1)
            cursor.execute(
                """
                SELECT id, eng, ref FROM old_testament.hebrewdata
                WHERE combined_heb = %s AND morph = %s AND strongs ~ %s AND uniq = 0
                """,
                (consonants, morph, pattern(number)),
            )
            rows = cursor.fetchall()
            if not rows:
                continue
            cursor.execute('UPDATE old_testament.hebrewdata SET eng = %s WHERE id = ANY(%s)',
                           (change['gloss'], [r[0] for r in rows]))
            refs = list(dict.fromkeys(r[2].split('-')[0] for r in rows))
            touched.extend(refs)
            records.append({'key': change['key'], 'lemma': form['lemma'], 'after': change['gloss'],
                            'rows': [[r[0], r[1]] for r in rows], 'refs': refs})
    rebuild_literals(touched)
    for record in records:
        _log('Hebrew Literal', record['refs'][0],
             f"Updated RBT translation for Hebrew {record['lemma']} ({number}) to \"{record['after']}\" "
             f"({len(record['rows'])} words, AI word rewrite)")
    from translate.views import clear_rendered_pages
    clear_rendered_pages()
    _forget(records)
    return records


def undo_glosses(records):
    """Put back the glosses a record overwrote, where nobody has changed them since. → keys kept."""
    kept, touched = [], []
    with transaction.atomic(), connection.cursor() as cursor:
        for record in records:
            restored = 0
            for row_id, english in record['rows']:
                cursor.execute('UPDATE old_testament.hebrewdata SET eng = %s WHERE id = %s AND eng = %s',
                               (english, row_id, record['after']))
                restored += cursor.rowcount
            if restored < len(record['rows']):
                kept.append(record['key'])
            touched.extend(record['refs'])
    if touched:
        rebuild_literals(touched)
        from translate.views import clear_rendered_pages
        clear_rendered_pages()
        _forget(records)
    return kept


# ---------------------------------------------------------------------------
# Finding a number (the /find_and_replace_ot entry page)

def lookup(query, limit=30):
    """Strong's entries for a Hebrew word (any pointing) or an English meaning:
    [{number, lemma, meaning, verses}], most used first."""
    query = (query or '').strip()
    if not query:
        return []
    hebrew = re.sub('[֑-ׇ]', '', query)
    if re.search('[א-ת]', hebrew):
        where, args = 'combined_heb = %s OR strongs ~ %s', [hebrew.replace(' ', ''), '=' + re.escape(query) + '=']
        part_filter = None
    else:
        where, args = 'strongs ILIKE %s', ['%' + query + '%']
        part_filter = query.lower()
    rows = execute_query(
        f"""
        SELECT m[1], m[2], m[3], count(DISTINCT split_part(h.ref, '-', 1))
        FROM old_testament.hebrewdata h,
             regexp_matches(h.strongs, '(?:^|/)(H[0-9]+[a-z]?)=([^=/]*)=([^/]*)', 'g') AS m
        WHERE ({where}) AND m[1] !~ '^H9'
        GROUP BY 1, 2, 3 ORDER BY 4 DESC LIMIT 200
        """,
        tuple(args), fetch='all',
    ) or []
    found = {}
    for number, lemma, meaning, verses in rows:
        meaning = meaning.split('_§')[0].strip()
        if part_filter and part_filter not in meaning.lower() and part_filter not in lemma.lower():
            continue
        key = normalize(number)
        if not key:
            continue
        item = found.setdefault(key, {'number': key, 'lemma': lemma, 'meaning': meaning, 'verses': 0})
        item['verses'] += verses
    return sorted(found.values(), key=lambda i: -i['verses'])[:limit]
