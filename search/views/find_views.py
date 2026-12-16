"""
The reader's search page (/search/) and its JSON API (/api/find/), over search/search_index.py.

The page renders the first set of results on the server when the index is ready, so a search
opened from a link or the toolbar shows its results with the page; typing then asks
/api/find/ as you go.
"""

import logging

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from search import search_index

logger = logging.getLogger(__name__)

TABS = ('verses', 'notes', 'languages')
TESTAMENTS = ('all', 'ot', 'nt', 'apoc')
PAGE = 30

# old /search/results/?scope= values -> the page's tab and testament
_SCOPES = {
    'ot': ('verses', 'ot'), 'nt': ('verses', 'nt'), 'storehouse': ('verses', 'apoc'),
    'footnotes': ('notes', 'all'), 'translations': ('languages', 'all'),
    'hebrew': ('verses', 'ot'), 'greek': ('verses', 'nt'),
}


def _int(value, default, low, high):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def _params(get):
    q = (get.get('q') or '').strip()[:200]
    tab = get.get('tab') or ''
    t = get.get('t') or ''
    scope = (get.get('scope') or '').lower()
    if scope in _SCOPES and not tab:
        tab, t = _SCOPES[scope]
    if get.get('translations_only') == '1':
        tab = 'languages'
    tab = tab if tab in TABS else 'verses'
    t = t if t in TESTAMENTS else 'all'
    book = get.get('book') or None
    if book not in search_index.BOOK_BY_SLUG:
        book = None
    return q, tab, t, book


@require_GET
def find_api(request):
    """GET ?q=&tab=verses|notes&t=all|ot|nt|apoc&book=<slug>&offset=&limit= -> JSON."""
    q, tab, t, book = _params(request.GET)
    offset = _int(request.GET.get('offset'), 0, 0, 100000)
    limit = _int(request.GET.get('limit'), PAGE, 1, 60)
    if tab == 'languages':
        tab = 'verses'
    try:
        index = search_index.get_index(wait=8.0)
        if index is None:
            response = JsonResponse({'q': q, 'warming': True, 'go': search_index.parse_reference(q)})
            response['Retry-After'] = '2'
            response['Cache-Control'] = 'no-store'
            return response
        data = search_index.search(index, q, tab=tab, t=t, book=book, offset=offset, limit=limit)
    except Exception:
        logger.exception('find_api failed for %r', q)
        return JsonResponse({'q': q, 'error': 'Search is not working right now. Please try again.'},
                            status=500)
    response = JsonResponse(data, json_dumps_params={'ensure_ascii': False})
    response['Cache-Control'] = 'public, max-age=300'
    return response


def search_page(request, error=None, q=None):
    """The search page; with ?q= (or q, from the reader's toolbar) it arrives with its first results."""
    q_get, tab, t, book = _params(request.GET)
    q = (q or '').strip()[:200] or q_get
    initial = None
    if q and tab != 'languages':
        try:
            index = search_index.get_index(wait=0.0)
            if index is not None:
                initial = search_index.search(index, q, tab=tab, t=t, book=book, limit=PAGE)
        except Exception:
            logger.exception('search_page: initial results failed for %r', q)
    books = [{'slug': b['slug'], 'name': b['name'], 'title': b['title'], 't': b['t'],
              'chapters': len(b['v']), 'url': search_index.verse_url(i, b['first'])}
             for i, b in enumerate(search_index.BOOKS)]
    context = {
        'q': q, 'tab': tab, 't': t, 'book': book or '',
        'error': error,
        'initial': initial,
        'books_ot': [b for b in books if b['t'] == 'ot'],
        'books_nt': [b for b in books if b['t'] == 'nt'],
        'books_apoc': [b for b in books if b['t'] == 'apoc'],
        'books_json': books,
        'meta_title': (f'“{q}” — Search the Real Bible Translation' if q
                       else 'Search the Real Bible Translation'),
        'meta_description': ('Search every verse of the Real Bible Translation: the literal, the '
                             'paraphrase, the Hebrew and the Greek, the footnotes, and the words '
                             'behind them.'),
    }
    return render(request, 'search_input.html', context)
