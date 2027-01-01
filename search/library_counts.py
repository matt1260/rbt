"""How much each study resource holds, for the "Study Resources" tiles on www.realbible.tech
(react-frontpage/src/main/Sanctum.jsx, RESOURCES: the keys here are the keys there).

GET /api/library/counts/ -> {"status": "ok", "counts": {"buhl": 10238, ...}}. A resource whose tables are missing is
left out, and the front page then keeps its built-in figure.
"""
from django.http import JsonResponse

from search.db_utils import execute_query, safe_cache_get, safe_cache_set

CACHE_KEY = 'library_counts_v2'
CACHE_SECONDS = 60 * 60 * 6

QUERIES = {
    # words of the Hebrew and Greek text with their parsing
    'interlinear': 'SELECT (SELECT count(*) FROM old_testament.hebrewdata) + (SELECT count(*) FROM rbt_greek.strongs_greek)',
    'interlinear_nt': 'SELECT count(*) FROM rbt_greek.strongs_greek',   # /interlinear/
    'versions': ('SELECT (SELECT count(*) FROM smith_translation.verses) + (SELECT count(*) FROM englxxup) '
                 '+ (SELECT count(*) FROM litv)'),
    'bdb': 'SELECT count(*) FROM old_testament.bdb_lexicon',
    'gesenius': 'SELECT count(*) FROM old_testament.gesenius_lexicon',
    # the biblical manuscripts (verse pages) and the other scrolls (/library/scrolls/)
    'scrolls': 'SELECT (SELECT count(*) FROM library.dss_scroll) + (SELECT count(*) FROM library.dss_text_scroll)',
}
WORKS = {'klein': 'klein', 'jastrow': 'jastrow', 'lane': 'lane', 'radak': 'radak', 'menahem': 'menahem',
         'greek': 'cards'}  # the Greek lexicon: one study card for each New Testament word


def _homonyms():
    from search.library import homonym_sets
    return len(homonym_sets()['sets'])


def _signs():
    from search.signs import get_index
    return len(get_index()['signs'])


def _grammar():
    from search import grammar
    return sum(1 for part in grammar.contents() for s in part['sections'] if s['numbered'])


def _each():
    """(key, function that counts it)."""
    from search import commentators, fuerst, library, parkhurst
    for key, sql in QUERIES.items():
        yield key, lambda sql=sql: execute_query(sql, fetch='one')[0]
    for key, work in WORKS.items():
        yield key, lambda work=work: execute_query('SELECT count(*) FROM library.entry WHERE work = %s', (work,), fetch='one')[0]
    yield 'buhl', lambda: library.buhl_stats()['entries']
    yield 'fuerst', lambda: fuerst.stats()['entries']
    yield 'parkhurst', lambda: parkhurst.stats()['entries']
    yield 'commentators', lambda: commentators.stats()['notes']
    yield 'grammar', _grammar
    yield 'homonyms', _homonyms
    yield 'signs', _signs


def counts():
    data = safe_cache_get(CACHE_KEY)
    if data is None:
        data, missing = {}, False
        for key, count in _each():
            try:
                number = int(count() or 0)
            except Exception:
                number = 0
            if number:
                data[key] = number
            else:
                missing = True
        safe_cache_set(CACHE_KEY, data, 300 if missing else CACHE_SECONDS)
    return data


def library_counts(request):
    response = JsonResponse({'status': 'ok', 'counts': counts()})
    response['Access-Control-Allow-Origin'] = '*'
    response['Cache-Control'] = 'public, max-age=3600'
    return response
