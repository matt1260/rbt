"""The Septuagint joins the two lexicons: which Greek words of the New Testament translate a Hebrew word, and the reverse.

The pairs are the library's own 'lxx-hebrew' entries (the Septuagint tab of a Greek word), read the other way round. They
change only with an import, so the whole table is built once, cached, and kept in the process: a word page costs no query.

  greek_for('H5315')  -> [{'number': '5590', 'slug': 'g5590', 'lemma': 'ψυχή', 'xlit': 'psychē', 'gloss': ..., 'count': 663}, ...]
  hebrew_for('5590')  -> [{'number': 'H5315', 'slug': 'h5315', 'lemma': ..., 'gloss': 'soul', 'count': 663}, ...]
"""
import json
import re
import time

from search import greek_lexicon
from search.db_utils import execute_query, safe_cache_get, safe_cache_set

CACHE_KEY = greek_lexicon.CACHE_PREFIX + 'bridge'      # an import clears every key with this prefix
CACHE_SECONDS = 60 * 60 * 24
KEEP_SECONDS = 60 * 10
_kept = {'until': 0, 'table': None}


def _build():
    """{'greek': {H number: [[G number, times], ...]}, 'hebrew': {G number: [[H number, lemma, gloss, times], ...]}, 'words': {G number: [...]}}"""
    from .greek import greek_words
    rows = execute_query("SELECT es.strongs, e.raw FROM library.entry e JOIN library.entry_strongs es ON es.entry_id = e.id "
                         "WHERE e.work = 'lxx-hebrew' ORDER BY e.id", fetch='all') or []
    known = {w['number']: w for w in greek_words()}
    greek, hebrew, words = {}, {}, {}
    for strongs, raw in rows:
        number, raw = strongs[1:], json.loads(raw) if isinstance(raw, str) else raw
        word = known.get(number)
        if not word or number in hebrew:
            continue
        hebrew[number] = [[h, lemma, gloss, int(n)] for h, lemma, gloss, n in (raw or {}).get('hebrew') or []]
        words[number] = [word['lemma'], word['xlit'], word['gloss'], word['liddell']]
        for h, _lemma, _gloss, n in hebrew[number]:
            greek.setdefault(h, []).append([number, n])
    for found in greek.values():
        found.sort(key=lambda pair: (-pair[1], int(pair[0])))
    return {'greek': greek, 'hebrew': hebrew, 'words': words}


def table():
    if _kept['table'] and time.time() < _kept['until']:
        return _kept['table']
    found = safe_cache_get(CACHE_KEY)
    if not found:
        try:
            found = _build()
        except Exception:                      # the library schema is not there yet
            found = None
        if not found or not found['greek']:
            return {'greek': {}, 'hebrew': {}, 'words': {}}
        safe_cache_set(CACHE_KEY, found, CACHE_SECONDS)
    _kept.update(table=found, until=time.time() + KEEP_SECONDS)
    return found


def _digits(number):
    m = re.search(r'\d+', str(number or ''))
    return str(int(m.group())) if m else ''


def greek_for(number):
    t = table()
    out = []
    for g, n in t['greek'].get(f'H{_digits(number)}', []):
        lemma, xlit, gloss, liddell = t['words'][g]
        out.append({'number': g, 'slug': f'g{g}', 'lemma': lemma, 'xlit': xlit, 'gloss': gloss, 'liddell': liddell, 'count': n})
    return out


def hebrew_for(number):
    return [{'number': h, 'slug': h.lower(), 'lemma': lemma, 'gloss': gloss, 'count': n}
            for h, lemma, gloss, n in table()['hebrew'].get(_digits(number), [])]


def counts():
    """(Hebrew words with a Greek word, Greek words with a Hebrew word), as text; ('', '') before the import."""
    t = table()
    return (f"{len(t['greek']):,}", f"{len(t['hebrew']):,}") if t['greek'] else ('', '')
