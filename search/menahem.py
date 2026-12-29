"""Menahem ben Saruq's Mahberet (Cordoba, about 950), the first dictionary of Biblical Hebrew written in Hebrew,
in the etymology library (plan: reports/library-plan-2026-12-15/PLAN.md, tier 2).

Hebrew text: Filipowski's edition (London, 1854), digitized by Sefaria, public domain. The English of Menahem's
own remarks was made for the RBT; his quotations from the Bible stay in Hebrew, link to the verse, and carry
the RBT's rendering of the word he quotes them for. Loaded by `manage.py import_library_menahem <json>`; the JSON
comes from reports/tier2-2026-12-21/menahem/export.py.

Tables (search/library.py SCHEMA_SQL): library.entry, one row per entry (section = the letter's name, raw =
{n, senses: [{near?, items: [...]}]}), and library.entry_strongs, the Strong's numbers of the words he quotes the
verses for (method = 'senses:1,3', the senses they stand in). An item is a remark {e: English, h: Hebrew} or a
quotation {q: Hebrew, b: [words in bold], r: [book, chapter, verse] in the reader's numbering, w: [hebrewdata
refs], s: [Strong's numbers], x: 1 when the words were not found in the verse the edition cites}.

Pages: /library/menahem/ (the letters and every headword) and /library/menahem/<letter>/ (one letter's entries).
"""
import re
from html import escape

from search.db_utils import execute_query

WORK = 'menahem'
TITLE = 'The Mahberet of Menahem ben Saruq'
CREDIT_HTML = ('Menahem ben Saruq, <i>Mahberet</i> (Córdoba, c. 950), ed. H. Filipowski (London and Edinburgh, 1854), '
               'public domain; Hebrew text digitized by <a href="https://www.sefaria.org/Machberet_Menachem">Sefaria</a>. '
               'The English is a first translation made for the RBT with AI (Claude, December 2026); it has not been '
               'checked by a specialist, so the Hebrew stands beside it.')
CACHE_PREFIX = 'library_menahem_v1_'
LETTERS = [('Alef', 'א'), ('Bet', 'ב'), ('Gimel', 'ג'), ('Daled', 'ד'), ('Heh', 'ה'), ('Vav', 'ו'), ('Zayin', 'ז'),
           ('Chet', 'ח'), ('Tet', 'ט'), ('Yod', 'י'), ('Kaf', 'כ'), ('Lamed', 'ל'), ('Mem', 'מ'), ('Nun', 'נ'),
           ('Samekh', 'ס'), ('Ayin', 'ע'), ('Peh', 'פ'), ('Tzadi', 'צ'), ('Kof', 'ק'), ('Resh', 'ר'), ('Shin', 'ש'),
           ('Tav', 'ת')]
HEBREW = dict(LETTERS)
BY_SLUG = {name.lower(): name for name, _ in LETTERS}
DAY = 60 * 60 * 24


def letter_href(name):
    return f'/library/menahem/{name.lower()}/'


def entry_href(name, n):
    return f'{letter_href(name)}#e{n}'


def _raw(value):
    import json
    return json.loads(value) if isinstance(value, str) else value


# ---- English and Hebrew as HTML ------------------------------------------------------------------------------
_HEB = re.compile('[\u0590-\u05FF][\u0590-\u05FF\u200d"\'׳״-]*(?:[ ,][ ]?[\u0590-\u05FF][\u0590-\u05FF"\'׳״-]*)*')
GLOSS = re.compile(r'(?:^|(?<=[.”] ))\[?(?:The meaning is|(?:They|All|It|He) (?:all )?(?:express(?:es)?|means?)|It is like|They are(?: all)?'
                   r'(?: a)?(?: kinds? of)?|It is(?: a)?(?: kind of)?)\s+(.{2,60}?)(?=[.:;,”\]\[]|$)')
_SKIP_GLOSS = re.compile('[\u0590-\u05FF]|^(?:of one|of the|in |expressions?|one |like |derived|also|not|as |found|from|Aramaic|close|only|what|this|that|said|the same|they |he |she |I |you |my |his |where |right |were |was )|\\b(?:letters?|root|word|words)\\b')


def english_html(text):
    """A remark: Hebrew words marked as Hebrew, {a translator's note} and [another reading] set apart."""
    out = []
    for part in re.split(r'(\{[^}]*\})', text):
        note = part.startswith('{')
        html = _HEB.sub(lambda m: f'<span lang="he" dir="rtl">{m.group()}</span>', escape(part[1:-1] if note else part, quote=False))
        out.append(f'<span class="mn-note" title="Translator’s note">({html})</span>' if note else html)
    return ''.join(out)


def _bold(quote, bolds):
    html = escape(quote, quote=False)
    for b in dict.fromkeys(bolds or []):
        html = re.sub(rf'(?<![\u05D0-\u05EA>]){re.escape(escape(b, quote=False))}(?![\u05D0-\u05EA<])', lambda m: f'<b>{m.group()}</b>', html)
    return html


def gloss_of(senses, most=3):
    """The short meanings Menahem states, for lists: 'thorns' from 'The meaning is thorns.' One a sense, up to three."""
    out = []
    for sense in senses:
        for it in sense['items']:
            m = next((m for m in GLOSS.finditer(re.sub(r'\{[^}]*\}', '', it.get('e') or ''))
                      if not _SKIP_GLOSS.search(m.group(1))), None)
            if m:
                g = re.sub(r'[“”]', '', m.group(1)).strip()
                if g not in out:
                    out.append(g)
                break
    return '; '.join(out[:most])


def _verse(ref):
    from search.seo_utils import book_to_slug
    if not ref:
        return None, ''
    book, c, v = ref
    slug = book_to_slug(book)
    return (f'/{slug}/{c}/{v}/' if slug else None), f'{book} {c}:{v}'


def renderings(refs):
    """The RBT's rendering of each word: {'Gen.2.6-01': 'mist'}."""
    if not refs:
        return {}
    rows = execute_query('SELECT ref, eng, strongs FROM old_testament.hebrewdata WHERE ref = ANY(%s)', (sorted(refs),), fetch='all')
    out = {}
    for ref, eng, strongs in rows or []:
        text = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', eng or '')).strip()
        # many words with a prefixed ב still carry the placeholder "in the hand" in the word data
        if text and not (text.lower() == 'in the hand' and 'H3027' not in (strongs or '')):
            out[ref] = text
    return out


def build(senses, eng):
    """An entry's senses for the templates: runs of quotations between Menahem's remarks."""
    out = []
    many = sum(1 for s in senses if not s.get('near')) > 1
    n = 0
    for s in senses:
        n += 0 if s.get('near') else 1
        blocks = []
        for it in s['items']:
            if 'q' in it:
                href, label = _verse(it.get('r'))
                if not blocks or blocks[-1]['kind'] != 'quotes':
                    blocks.append({'kind': 'quotes', 'quotes': []})
                nums = it.get('s') or []
                blocks[-1]['quotes'].append({
                    'html': _bold(it['q'], it.get('b')), 'href': href, 'label': label or it.get('raw', ''),
                    'heb_label': not label, 'unmatched': bool(it.get('x')),
                    'rbt': it.get('t') or ' … '.join(eng[w] for w in it.get('w') or [] if eng.get(w)),
                    'strongs': [{'n': x, 'href': f'/lexicon/hebrew/h{x}/'} for x in nums]})
            else:
                href, label = _verse(it.get('r'))
                blocks.append({'kind': 'say', 'html': it.get('html') or (english_html(it['e']) if it.get('e') else ''),
                               'hebrew': it.get('h', ''), 'href': href, 'label': label})
        out.append({'n': None if s.get('near') or not many else n, 'near': bool(s.get('near')), 'blocks': blocks})
    return out


def _refs(senses):
    return {w for s in senses for it in s['items'] for w in it.get('w') or []}


# ---- pages ---------------------------------------------------------------------------------------------------
def letters():
    """[{name, letter, href, entries: [{n, headword, gloss, href}]}], or [] when the work is not loaded."""
    from search.db_utils import safe_cache_get, safe_cache_set
    hit = safe_cache_get(CACHE_PREFIX + 'letters')
    if hit is not None:
        return hit
    try:
        rows = execute_query("SELECT section, (raw->>'n')::int, headword, gloss FROM library.entry WHERE work = %s "
                             "ORDER BY 2", (WORK,), fetch='all')
    except Exception:
        return []
    by = {}
    for section, n, headword, gloss in rows or []:
        by.setdefault(section, []).append({'n': n, 'headword': headword, 'gloss': gloss or '', 'href': entry_href(section, n)})
    out = [{'name': name, 'letter': heb, 'href': letter_href(name), 'entries': by[name]} for name, heb in LETTERS if name in by]
    safe_cache_set(CACHE_PREFIX + 'letters', out, DAY if out else 60)
    return out


def stats():
    from search.db_utils import safe_cache_get, safe_cache_set
    hit = safe_cache_get(CACHE_PREFIX + 'stats')
    if hit is not None:
        return hit
    row = execute_query("""SELECT count(*), coalesce(sum((raw->>'quotes')::int), 0), coalesce(sum((raw->>'remarks')::int), 0)
                             FROM library.entry WHERE work = %s""", (WORK,), fetch='one') or (0, 0, 0)
    out = {'entries': int(row[0]), 'quotes': int(row[1]), 'remarks': int(row[2])}
    safe_cache_set(CACHE_PREFIX + 'stats', out, DAY if out['entries'] else 60)
    return out


def letter_page(slug):
    """One letter: {name, letter, entries: [{n, headword, gloss, senses}], prev, next}, or None."""
    from search.db_utils import safe_cache_get, safe_cache_set
    name = BY_SLUG.get(slug)
    idx = letters() if name else []
    pos = next((i for i, l in enumerate(idx) if l['name'] == name), None)
    if pos is None:
        return None
    key = f'{CACHE_PREFIX}letter_{slug}'
    entries = safe_cache_get(key)
    if entries is None:
        rows = execute_query("SELECT (raw->>'n')::int, headword, gloss, raw->'senses' FROM library.entry "
                             "WHERE work = %s AND section = %s ORDER BY 1", (WORK, name), fetch='all') or []
        rows = [(n, h, g, _raw(s)) for n, h, g, s in rows]
        eng = renderings(set().union(*(_refs(s) for *_, s in rows)) if rows else set())
        entries = [{'n': n, 'headword': h, 'gloss': g or '', 'senses': build(s, eng)} for n, h, g, s in rows]
        safe_cache_set(key, entries, DAY)
    return {'name': name, 'letter': HEBREW[name], 'href': letter_href(name), 'entries': entries,
            'prev': idx[pos - 1] if pos else None, 'next': idx[pos + 1] if pos + 1 < len(idx) else None}


def find(query):
    """Entries for a typed root (Hebrew, with or without points) or an English meaning."""
    from search.library import consonants
    q = (query or '').strip()
    heb = consonants(q)
    every = [dict(e, letter=l['letter']) for l in letters() for e in l['entries']]
    if heb:
        plain = lambda h: consonants(h).translate(_FINAL)
        k = heb.translate(_FINAL)
        exact = [e for e in every if plain(e['headword']) == k]
        # Menahem's roots are short: a word he files under two letters is found by the root it holds
        return exact or [e for e in every if len(plain(e['headword'])) > 1 and (plain(e['headword']) in k or k in plain(e['headword']))][:40]
    q = q.lower()
    return [e for e in every if len(q) > 1 and q in e['gloss'].lower()][:60]


_FINAL = str.maketrans('ךםןףץ', 'כמנפצ')


# ---- the lexicon word page -----------------------------------------------------------------------------------
def lexicon_menahem(strong_number, max_quotes=6):
    """Where Menahem files a word, for the lexicon word page, or None:
    {'entries': [{headword, href, letter, senses: [...], more, beside: [{n, href, lemma}]}], 'credit'}.

    Only the senses the word stands in are shown, with his remarks and the first quotations; `beside` are the
    other words he puts in the same sense."""
    from search.db_utils import safe_cache_get, safe_cache_set
    m = re.search(r'\d+', str(strong_number or ''))
    if not m:
        return None
    num = int(m.group())
    key = f'{CACHE_PREFIX}word_{num}'
    hit = safe_cache_get(key)
    if hit is not None:
        return hit or None
    try:
        rows = execute_query("""SELECT e.section, (e.raw->>'n')::int, e.headword, e.gloss, e.raw->'senses', es.method
                                  FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id
                                 WHERE es.strongs = %s AND e.work = %s""", (f'H{num}', WORK), fetch='all') or []
    except Exception:
        return None
    entries = []
    for section, n, headword, gloss, senses, method in rows:
        senses = _raw(senses)
        want = [int(x) for x in re.findall(r'\d+', method or '')]
        uses = sum(1 for s in senses for it in s['items'] if num in (it.get('s') or []))
        entries.append((uses, section, n, headword, senses, want))
    # a word quoted once under another root is an aside there; its own root leads
    entries.sort(key=lambda e: (-e[0], e[2]))
    if entries:
        top = entries[0][0]
        entries = [e for e in entries if e[0] >= max(1, top * 0.2)][:3]
    out, beside_nums = [], set()
    for uses, section, n, headword, senses, want in entries:
        shown, more, beside = [], 0, []
        for i in want:
            if not 0 < i <= len(senses):
                continue
            items, kept = [], 0
            own = [it for it in senses[i - 1]['items'] if 'q' in it and num in (it.get('s') or [])]
            keep = {id(it) for it in own[:max_quotes]}
            for it in senses[i - 1]['items']:
                if 'q' not in it:
                    items.append(it)
                elif id(it) in keep or (kept < 2 and len(own) < 2) or (items and (items[-1].get('e') or '').endswith(':')):
                    # also the quotation a remark points at ("And like it:")
                    items.append(it); kept += id(it) not in keep
                else:
                    more += 1
                beside += [x for x in it.get('s') or [] if x != num and x not in beside]
            shown.append({'i': i, 'items': items})
        eng = renderings(_refs(shown))
        built = build([{'items': s['items']} for s in shown], eng)
        for s, b in zip(shown, built):
            b['n'] = s['i'] if len(senses) > 1 else None
        beside_nums |= set(beside[:12])
        out.append({'headword': headword, 'letter': HEBREW[section], 'href': entry_href(section, n), 'of': len(senses),
                    'senses': built, 'more': more, 'beside': beside[:12]})
    if out:
        lemmas = _lemmas(beside_nums)
        for e in out:
            e['beside'] = [{'n': x, 'href': f'/lexicon/hebrew/h{x}/', 'lemma': lemmas[x]} for x in e['beside'] if lemmas.get(x)]
    result = {'entries': out, 'credit': CREDIT_HTML} if out else {}
    safe_cache_set(key, result, DAY if result else 60 * 60)
    return result or None


def _lemmas(numbers):
    if not numbers:
        return {}
    from lexicon.views import _all_dictionary_words
    try:
        return {int(re.sub(r'\D', '', w['strong_number'])): w['lemma'] for w in _all_dictionary_words()
                if int(re.sub(r'\D', '', w['strong_number']) or 0) in numbers}
    except Exception:
        return {}
