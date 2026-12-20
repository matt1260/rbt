"""The library's reading editions: Gesenius-Buhl (1915) page by page, in English with the German.

/library/gesenius-buhl/          the book: how it was made, A–Z, every page, search
/library/gesenius-buhl/<label>/  one printed page (1–1013, or v–xix in the front matter)

Data: library.page and library.entry (search/library.py, manage.py import_library_buhl).
"""
import json
import re

from django.http import Http404
from django.shortcuts import redirect, render

from search import library as lib

BOOK = {
    'title': 'Gesenius–Buhl',
    'full_title': 'Hebräisches und aramäisches Handwörterbuch über das Alte Testament',
    'english_title': 'Hebrew and Aramaic Dictionary of the Old Testament',
    'edition': '17th edition, 1915',
    'authors': 'Wilhelm Gesenius, edited by Frants Buhl',
}
CACHE_SECONDS = 60 * 60 * 24


def _cached(response):
    response['Cache-Control'] = f'public, max-age={CACHE_SECONDS}'
    return response


def _book_jsonld(request):
    return {
        '@type': 'Book', 'name': BOOK['full_title'], 'alternateName': ['Gesenius-Buhl', BOOK['english_title']],
        'author': [{'@type': 'Person', 'name': 'Wilhelm Gesenius'}],
        'editor': {'@type': 'Person', 'name': 'Frants Buhl'}, 'bookEdition': '17',
        'datePublished': '1915', 'inLanguage': 'de', 'publisher': {'@type': 'Organization', 'name': 'F. C. W. Vogel'},
        'url': request.build_absolute_uri('/library/gesenius-buhl/'),
        'sameAs': f'https://archive.org/details/{lib.BUHL_ITEM}',
        'isAccessibleForFree': True, 'copyrightYear': 1915,
        'workTranslation': {'@type': 'Book', 'name': BOOK['english_title'], 'inLanguage': 'en',
                            'url': request.build_absolute_uri('/library/gesenius-buhl/')},
    }


def _plain(text):
    """A headword for titles and descriptions: without Buhl's accent marks and '*', which searchers never type."""
    return re.sub(r'[\u0591-\u05af*]', '', text or '').strip()


def _jsonld(items):
    items = [{k: v for k, v in item.items() if v is not None} for item in items]
    return json.dumps(items, ensure_ascii=False).replace('</', '<\\/')


def buhl_index(request):
    pages = lib.buhl_page_list()
    if not pages:
        raise Http404('Gesenius-Buhl is not loaded')
    go = (request.GET.get('p') or '').strip().lower()[:8]
    if go:
        if any(p['label'] == go for p in pages):
            return redirect(lib.buhl_page_href(go))
    query = (request.GET.get('q') or '').strip()[:60]
    sections = []
    for p in pages:
        if not sections or sections[-1]['key'] != p['section']:
            sections.append({'key': p['section'], 'name': lib.BUHL_SECTIONS.get(p['section'], ''), 'pages': []})
        sections[-1]['pages'].append(p)
    book = _book_jsonld(request)
    context = {
        'book': BOOK, 'sections': sections, 'letters': lib.buhl_letters(), 'page_count': f'{len(pages):,}',
        'stats': {k: f'{v:,}' for k, v in lib.buhl_stats().items()},
        'go_missing': go,
        'query': query, 'results': lib.buhl_search(query) if query else None,
        'meta_title': 'Gesenius-Buhl Hebrew & Aramaic Dictionary in English (1915)',
        'meta_description': ('Gesenius’ Hebräisches und aramäisches Handwörterbuch, 17th edition by Frants Buhl (1915), '
                             'free as searchable text: all 1,013 pages in English beside the German, with the printed '
                             'scan, Strong’s numbers and links to every Bible verse cited.'),
        'og_image': lib.buhl_scan_image(24),
        'jsonld_schemas': _jsonld([{'@context': 'https://schema.org', **book},
                                   {'@context': 'https://schema.org', '@type': 'CollectionPage',
                                    'name': 'Gesenius-Buhl, page by page', 'url': book['url'], 'isPartOf': book,
                                    'inLanguage': ['en', 'de', 'he'], 'isAccessibleForFree': True,
                                    'mainEntity': {'@type': 'Book', 'name': BOOK['full_title'], 'url': book['url']}}]),
    }
    if query or go:
        context['meta_robots'] = 'noindex, follow'
    return _cached(render(request, 'library_buhl_index.html', context))


def buhl_page(request, label):
    if label != label.lower():
        return redirect(lib.buhl_page_href(label.lower()), permanent=True)
    page = lib.buhl_page(label)
    if page is None:
        raise Http404('No such page')
    is_dictionary = page['section'] in ('hebrew', 'aramaic')
    heads = [_plain(c['headword']) for c in page['chunks'] if not c['continued'] and c['section'] in ('hebrew', 'aramaic')]
    first, last = _plain(page['first']), _plain(page['last'])
    has_span = page['section'] in ('hebrew', 'aramaic', 'index')   # front matter headwords are labels, not words
    span = (f"{page['first']} – {page['last']}" if page['first'] and page['last'] and page['first'] != page['last']
            else (page['first'] or page['head'] or '')) if has_span else ''
    plain_span = f'{first} – {last}' if first and last and first != last else (first or _plain(page['head']))
    gloss_bits, seen = [], set()
    for c in page['chunks']:
        if not c['continued'] and c['strongs'] and c['strongs'][0]['g'] and c['entry'] not in seen:
            seen.add(c['entry'])
            gloss_bits.append(f"{_plain(c['headword'])} ({c['strongs'][0]['g']})")
    is_front = not label.isdigit()
    title_page = f'page {label.upper()}' if is_front else f'page {label}'
    short = f'p. {label.upper()}' if is_front else f'p. {label}'
    url = request.build_absolute_uri(lib.buhl_page_href(label))
    book = _book_jsonld(request)
    if is_dictionary and plain_span:
        meta_title = f"Gesenius-Buhl {short}: {plain_span} (in English)"
        lead = f"Gesenius-Buhl (1915), {title_page} of the {page['section_name']}, in English beside Buhl’s German: "
        meta_description = (lead + (', '.join(gloss_bits[:6]) or ', '.join(heads[:8]) or plain_span) +
                            '. With the printed page and links to every verse cited.')
    else:
        meta_title = (f"Gesenius-Buhl {short}: {plain_span} (German–Hebrew index)" if span and page['section'] == 'index'
                      else f"Gesenius-Buhl {short}: {page['section_name']} (in English)")
        meta_description = (f"Gesenius-Buhl, Hebrew and Aramaic dictionary (1915), {title_page}: {page['section_name']}"
                            + (f" ({span})" if span else '') + ", in English beside Buhl’s German, with the printed page.")
    context = {
        'book': BOOK, 'page': page, 'is_dictionary': is_dictionary, 'blocks': lib.buhl_blocks(page['chunks']),
        'span': span, 'title_page': title_page,
        'meta_title': meta_title, 'meta_description': meta_description[:300],
        'og_image': page['scan_image'],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'WebPage', 'name': meta_title.split(' | ')[0], 'url': url,
             'inLanguage': ['en', 'de', 'he'], 'isPartOf': book, 'isAccessibleForFree': True,
             'primaryImageOfPage': {'@type': 'ImageObject', 'contentUrl': page['scan_image'],
                                    'caption': f'Gesenius-Buhl (1915), printed {title_page}'} if page['scan_image'] else None,
             'about': [{'@type': 'DefinedTerm', 'name': h, 'inDefinedTermSet': book['url']} for h in heads[:30]]},
            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Gesenius-Buhl',
                 'item': request.build_absolute_uri('/library/gesenius-buhl/')},
                {'@type': 'ListItem', 'position': 2, 'name': title_page.capitalize(), 'item': url}]},
        ]),
    }
    return _cached(render(request, 'library_buhl_page.html', context))
