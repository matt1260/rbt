"""The Greek lexicon for the New Testament: the dictionaries' entries for each NT word (Strong's G1-G5624).

library.entry holds one row per entry of a work (WORKS below), limited to words the New Testament uses, and
library.entry_strongs links it to 'G4998'-style numbers; the same tables as the Hebrew works (search/library.py), told
apart by the work and the G. Built by reports/greek-lexicon-2026-12-29/ and loaded by `manage.py import_library_greek`.

GET /word/greek/entries/?n=4998 gives everything on one word, for the word panel of an NT verse (static/verse-study.js),
asked for when a word is opened: LSJ's entries on common words are too long to send for a whole verse.
"""
import re

from search.db_utils import execute_query, safe_cache_get, safe_cache_set

# key -> (tab label, full name), in the order the tabs are shown. The cards are short summaries of the other works, every
# line tied to words quoted from an entry (reports/greek-lexicon-2026-12-29/cards_build.py).
WORKS = {
    'cards': ('Card', 'Study card: the entries in brief'),
    'uses': ('Uses', 'Example uses from Greek writers, with English'),
    'moulton-milligan': ('Papyri', 'Moulton and Milligan, The Vocabulary of the Greek Testament, from the papyri'),
    'sophocles': ('Later Greek', 'E. A. Sophocles, Greek Lexicon of the Roman and Byzantine Periods'),
    'boisacq': ('Etymology', 'É. Boisacq, Dictionnaire étymologique de la langue grecque, in English'),
    'leiden': ('Leiden', 'Woordenboek Grieks/Nederlands, the Greek-Dutch dictionary of Leiden, in English'),
    'dge': ('DGE', 'Diccionario Griego-Español, the Greek-Spanish dictionary of Madrid, in English'),
    'lsj': ('LSJ', 'Liddell-Scott-Jones, Greek-English Lexicon'),
    'middle-liddell': ('Liddell', 'Liddell and Scott, Intermediate Greek-English Lexicon'),
    'lxx-hebrew': ('Septuagint', 'The Hebrew words behind it in the Septuagint'),
    'ammonius': ('Ammonius', 'Ammonius, On Similar and Different Words'),
    'suda': ('Suda', 'The Suda, a Greek dictionary of the 10th century'),
}
# The uses are the passages LSJ cites, and sentences of writers near the New Testament's time, pulled from the open texts of
# Perseus and First1KGreek (uses.py, koine.py, uses_build.py in the same folder).
# what the lexicon's front page says of each: '4,925 with Liddell-Scott-Jones'
STATS = (('lsj', 'with Liddell–Scott–Jones'), ('moulton-milligan', 'in the everyday papyri (Moulton and Milligan)'), ('sophocles', 'in later Greek (E. A. Sophocles)'), ('boisacq', 'traced to their roots (É. Boisacq)'), ('leiden', 'in the Leiden dictionary, from the Dutch'), ('dge', 'in Madrid’s DGE (Α to ἔξαυος), from the Spanish'), ('lxx-hebrew', 'with the Hebrew behind them'), ('ammonius', 'told apart by Ammonius'), ('suda', 'in the Suda'))
ORDER = {key: n for n, key in enumerate(WORKS)}
CACHE_PREFIX = 'library_greek_v2_'
CACHE_SECONDS = 60 * 60 * 24
MAX_NUMBERS = 12
RANK = {'same': 0, 'spelling': 1, 'variant': 2, 'form': 3, 'family': 4, 'root': 5, 'root2': 6, 'kin': 7, 'kin2': 8}
KIN = {'root': 'From', 'root2': 'From', 'kin': 'Root explained under', 'kin2': 'Root explained under'}
# the fold that holds an entry in its own language: (language, what it is called)
ORIGINAL = {'boisacq': ('fr', 'The French, as printed'), 'leiden': ('nl', 'The Dutch, as published'), 'dge': ('es', 'The Spanish, as published')}
ALLOWED_TAGS = {'p', 'a', 'i', 'b', 'span', 'sup', 'br', 'abbr'}
ALLOWED_ATTRS = {'a': {'href', 'class', 'title'}, 'span': {'lang', 'dir', 'class', 'data-n'}, 'p': {'class'}, 'b': {'class'},
                 'abbr': {'class', 'title'}}


def clean_html(html):
    import nh3
    return nh3.clean(html or '', tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS, link_rel=None, url_schemes={'https'}).strip()


def number_of(raw):
    """'4998' for 'G4998', 'g04998' or 4998; '' for anything that is not an NT number."""
    m = re.fullmatch(r'\s*[Gg]?0*(\d{1,4})\s*', str(raw))
    return m.group(1) if m and 0 < int(m.group(1)) <= 5624 else ''


def _note(work, headword, method):
    if method == 'form' and work in ('lsj', 'middle-liddell', 'leiden', 'dge'):
        return f'Filed under {headword}'
    if work == 'boisacq' and method != 'same':               # most words stand under the one they are made from
        return f'{KIN.get(method, "Explained under")} {re.split("[ ,]", headword)[0]}'
    return ''


def _rbt_line(number):
    """The card's last line: how the RBT interlinear renders the word, counted from the text itself."""
    from django.utils.html import escape
    from search.verse_study import renderings
    found = renderings([number], 'greek').get(number) or {}
    rows = ', '.join(f'{escape(gloss)} <span class="gl-c">{n}×</span>' for gloss, n in (found.get('rows') or [])[:5])
    return (f'<p class="gl-k gl-k-rbt"><b class="gl-kl">RBT interlinear</b> <span class="gl-kt">{rows}</span></p>') if rows else ''


def _load(number):
    rows = execute_query(
        """SELECT e.work, e.headword, e.gloss, e.body_html, e.original_html, e.page, e.source_link, es.method, e.source_id
             FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id
            WHERE es.strongs = %s AND e.work = ANY(%s)""", (f'G{number}', list(WORKS)), fetch='all') or []
    rows = sorted(rows, key=lambda r: (ORDER[r[0]], RANK.get(r[7], 9), r[8]))
    credits = dict(execute_query('SELECT key, credit_html FROM library.work WHERE key = ANY(%s)',
                                 (sorted({r[0] for r in rows}),), fetch='all') or []) if rows else {}
    works, rbt = [], _rbt_line(number) if any(r[0] == 'cards' for r in rows) else ''
    for work, head, gloss, body, original, page, link, method, _sid in rows:
        if not works or works[-1]['key'] != work:
            works.append({'key': work, 'label': WORKS[work][0], 'title': WORKS[work][1], 'credit': credits.get(work) or '',
                          'entries': []})
        works[-1]['entries'].append({'headword': head, 'gloss': gloss or '', 'html': (body or '') + (rbt if work == 'cards' else ''), 'original': original or '',
                                     'original_lang': ORIGINAL.get(work, ('grc', ''))[0], 'original_title': ORIGINAL.get(work, ('', 'The original'))[1],
                                     'page': page or '', 'link': link or '', 'note': _note(work, head, method)})
    return works


def entries(raw):
    """[{key, label, title, credit, entries: [{headword, gloss, html, original, original_lang, original_title, page, link, note}]}] for one Strong's
    number, in tab order; [] before the import or for a word no work has."""
    number = number_of(raw)
    if not number:
        return []
    key = CACHE_PREFIX + number
    found = safe_cache_get(key)
    if found is None:
        try:
            found = _load(number)
        except Exception:                      # the library schema is not there yet
            return []
        safe_cache_set(key, found, CACHE_SECONDS if found else 60 * 60)
    return found


def for_words(numbers):
    """{'4998': entries} for up to MAX_NUMBERS Strong's numbers."""
    keys = list(dict.fromkeys(k for k in map(number_of, numbers) if k))[:MAX_NUMBERS]
    return {k: v for k, v in ((k, entries(k)) for k in keys) if v}


def stats():
    """[{key: 'lsj', words: '4,925', text}] for the works that have been imported; text is '' for the cards and the uses."""
    key = CACHE_PREFIX + 'stats_by_key'
    found = safe_cache_get(key)
    if found is None:
        try:
            counts = dict(execute_query("""SELECT e.work, count(DISTINCT es.strongs) FROM library.entry_strongs es JOIN library.entry e
                                             ON e.id = es.entry_id WHERE e.work = ANY(%s) GROUP BY 1""", (list(WORKS),), fetch='all') or [])
        except Exception:                      # the library schema is not there yet
            return []
        found = [{'key': k, 'words': f'{counts[k]:,}', 'text': text} for k, text in (('cards', ''), ('uses', ''), *STATS) if counts.get(k)]
        safe_cache_set(key, found, CACHE_SECONDS if found else 60 * 60)
    return found
