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


# ---- Lane's Arabic-English Lexicon (search/lane.py) ------------------------------------------------------
# /library/lane/                  the letters, search
# /library/lane/letter/<letter>/  the roots under one letter
# /library/lane/<root>/           one root: all of Lane's entries for it, and the Hebrew words Buhl compares
LANE = {
    'title': 'Lane’s Arabic-English Lexicon',
    'full_title': 'An Arabic-English Lexicon, derived from the best and the most copious Eastern sources',
    'author': 'Edward William Lane', 'years': '1863–1893',
}


def _lane_book(request):
    return {
        '@type': 'Book', 'name': LANE['full_title'], 'alternateName': ['Lane’s Lexicon', LANE['title']],
        'author': {'@type': 'Person', 'name': 'Edward William Lane'}, 'datePublished': '1863',
        'inLanguage': ['en', 'ar'], 'publisher': {'@type': 'Organization', 'name': 'Williams and Norgate'},
        'url': request.build_absolute_uri('/library/lane/'), 'isAccessibleForFree': True,
        'license': 'https://creativecommons.org/licenses/by-sa/3.0/us/',
    }


def lane_index(request):
    from search import lane
    idx = lane.letters()
    if not idx:
        raise Http404('Lane is not loaded')
    query = (request.GET.get('q') or '').strip()[:60]
    book = _lane_book(request)
    context = {
        'book': LANE, 'letters': idx, 'stats': {k: f'{v:,}' for k, v in lane.stats().items()},
        'query': query, 'results': lane.search(query) if query else None, 'credit': lane.CREDIT_HTML,
        'meta_title': "Lane's Arabic-English Lexicon, root by root, with the Hebrew cognates",
        'meta_description': ('Edward William Lane’s Arabic-English Lexicon (1863–93) as searchable text in Arabic script: '
                             'every root and entry, with the Hebrew words of the Bible that Gesenius-Buhl compares to it.'),
        'jsonld_schemas': _jsonld([{'@context': 'https://schema.org', **book}]),
    }
    if query:
        context['meta_robots'] = 'noindex, follow'
    return _cached(render(request, 'library_lane_index.html', context))


def lane_letter(request, letter):
    from search import lane
    idx = lane.letters()
    group = next((l for l in idx if l['letter'] == letter), None)
    if group is None:
        raise Http404('No such letter')
    book = _lane_book(request)
    context = {
        'book': LANE, 'letters': idx, 'group': group, 'credit': lane.CREDIT_HTML,
        'meta_title': f"Lane's Lexicon: the letter {letter}, {len(group['roots'])} roots",
        'meta_description': (f'The roots of Lane’s Arabic-English Lexicon under {letter}, each with its first meaning: '
                             + '، '.join(r['root'] for r in group['roots'][:12]) + ' …')[:300],
        'jsonld_schemas': _jsonld([{'@context': 'https://schema.org', '@type': 'CollectionPage',
                                    'name': f'Lane’s Lexicon: {letter}', 'isPartOf': book,
                                    'url': request.build_absolute_uri(lane.letter_href(letter))}]),
    }
    return _cached(render(request, 'library_lane_letter.html', context))


def lane_root(request, root):
    from search import lane
    page = lane.root_page(root)
    if page is None:
        raise Http404('No such root')
    if root != lane.root_slug(root):
        return redirect(lane.root_href(page['root']), permanent=True)
    glosses = [e['gloss'] for e in page['entries'] if e['gloss'] and not e['gloss'].startswith('see ')][:4]
    pages = page['pages']
    where = (f"pages {pages[0]}–{pages[1]}" if pages and pages[0] != pages[1] else (f'page {pages[0]}' if pages else ''))
    heb = '، '.join(h['headword'] for h in page['hebrew'][:3])
    book = _lane_book(request)
    url = request.build_absolute_uri(lane.root_href(page['root']))
    context = {
        'book': LANE, 'page': page, 'credit': lane.CREDIT_HTML, 'where': where,
        'meta_title': f"{page['root']}: Lane's Arabic-English Lexicon" + (f" ({glosses[0]})" if glosses else ''),
        'meta_description': (f"Lane’s Arabic-English Lexicon on the root {page['root']}"
                             + (f" ({where})" if where else '') + ': ' + '; '.join(glosses)
                             + (f'. Hebrew cognates in Gesenius-Buhl: {heb}' if heb else '') + '.')[:300],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'DefinedTermSet', 'name': f"Lane’s Lexicon: {page['root']}",
             'url': url, 'inLanguage': ['en', 'ar'], 'isPartOf': book,
             'hasDefinedTerm': [{'@type': 'DefinedTerm', 'name': e['headword'], 'description': e['gloss']}
                                for e in page['entries'][:40] if e['gloss']]},
            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Lane’s Lexicon', 'item': request.build_absolute_uri('/library/lane/')},
                {'@type': 'ListItem', 'position': 2, 'name': page['letter'], 'item': request.build_absolute_uri(page['letter_href'])},
                {'@type': 'ListItem', 'position': 3, 'name': page['root'], 'item': url}]},
        ]),
    }
    return _cached(render(request, 'library_lane_root.html', context))


# ---- Gesenius' Hebrew Grammar (search/grammar.py) ---------------------------------------------------------
# /library/gkc/            contents
# /library/gkc/<section>/  one section (58, 84a, translators-preface ...)
GKC = {
    'title': 'Gesenius’ Hebrew Grammar',
    'full_title': 'Gesenius’ Hebrew Grammar, as edited and enlarged by the late E. Kautzsch',
    'edition': 'second English edition by A. E. Cowley, 1910',
}


def _gkc_book(request):
    return {
        '@type': 'Book', 'name': GKC['full_title'], 'alternateName': ['GKC', 'Gesenius-Kautzsch-Cowley'],
        'author': [{'@type': 'Person', 'name': 'Wilhelm Gesenius'}, {'@type': 'Person', 'name': 'Emil Kautzsch'}],
        'translator': {'@type': 'Person', 'name': 'Arthur Ernest Cowley'}, 'datePublished': '1910',
        'publisher': {'@type': 'Organization', 'name': 'Clarendon Press'}, 'inLanguage': 'en',
        'url': request.build_absolute_uri('/library/gkc/'), 'isAccessibleForFree': True,
    }


def gkc_index(request):
    from search import grammar
    parts = grammar.contents()
    if not parts:
        raise Http404('The grammar is not loaded')
    numbered = sum(1 for p in parts for s in p['sections'] if s['numbered'])
    cites = sum(s['cites'] for p in parts for s in p['sections'])
    book = _gkc_book(request)
    context = {
        'book': GKC, 'parts': parts, 'stats': {'sections': numbered, 'cites': f'{cites:,}'},
        'credit': grammar.CREDIT_HTML,
        'meta_title': "Gesenius' Hebrew Grammar (Kautzsch-Cowley), every section, linked to the verses",
        'meta_description': (f'Gesenius’ Hebrew Grammar, ed. Kautzsch, tr. Cowley (1910): all {numbered} sections as text, '
                             f'with its {cites:,} Bible references opening the verse in the RBT reader, and each verse '
                             'page listing the sections that discuss it.'),
        'jsonld_schemas': _jsonld([{'@context': 'https://schema.org', **book}]),
    }
    return _cached(render(request, 'library_gkc_index.html', context))


def gkc_section(request, label):
    from search import grammar
    sec = grammar.section(label)
    if sec is None:
        raise Http404('No such section')
    name = f"§{sec['label']}. {sec['title']}" if sec['numbered'] else sec['title']
    plain = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', sec['html'])).strip()
    first = re.sub(r'^\S{1,2}\s', '', plain[:400])
    book = _gkc_book(request)
    url = request.build_absolute_uri(grammar.section_href(label))
    context = {
        'book': GKC, 'sec': sec, 'name': name, 'credit': grammar.CREDIT_HTML,
        'meta_title': f"Gesenius' Hebrew Grammar {name}" if sec['numbered'] else f"Gesenius' Hebrew Grammar: {name}",
        'meta_description': (f"{name}, Gesenius’ Hebrew Grammar (Kautzsch-Cowley 1910)"
                             + (f", pages {sec['pages']}" if sec['pages'] else '') + f": {first}")[:300],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'Chapter', 'name': name, 'url': url, 'isPartOf': book,
             'inLanguage': 'en', 'pagination': sec['pages'] or None, 'isAccessibleForFree': True},
            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Gesenius’ Hebrew Grammar', 'item': request.build_absolute_uri('/library/gkc/')},
                {'@type': 'ListItem', 'position': 2, 'name': name, 'item': url}]},
        ]),
    }
    return _cached(render(request, 'library_gkc_section.html', context))


# ---- The non-biblical Dead Sea Scrolls (search/qumran.py) ---------------------------------------------------
# /library/scrolls/           every scroll, by cave
# /library/scrolls/<scroll>/  one scroll's text, column by column or fragment by fragment
def scrolls_index(request):
    from search import qumran
    groups = qumran.scrolls()
    if not groups:
        raise Http404('The scrolls are not loaded')
    stats = qumran.stats()
    featured = {s: None for s in ('1QS', 'CD', '1QHa', '1QM', '11Q19', '1QpHab', '1Q20', '11Q13', '4Q174', '4Q521', '4Q169', '3Q15')}
    for g in groups:
        for s in g['scrolls']:
            if s['scroll'] in featured:
                featured[s['scroll']] = s
    context = {
        'groups': groups, 'stats': {'scrolls': f"{stats['scrolls']:,}", 'words': f"{stats['words']:,}"},
        'featured': [s for s in featured.values() if s], 'credit': qumran.CREDIT_HTML,
        'meta_title': 'The Dead Sea Scrolls in Hebrew and Aramaic: the Community Rule, Damascus Document, Temple Scroll and more',
        'meta_description': (f"The non-biblical Dead Sea Scrolls as text: {stats['scrolls']:,} manuscripts, "
                             f"{stats['words']:,} words, most of them linked to the Hebrew lexicon. The Community Rule (1QS), "
                             'the Damascus Document, the Thanksgiving Hymns, the War Scroll, the Temple Scroll.'),
        'jsonld_schemas': _jsonld([{
            '@context': 'https://schema.org', '@type': 'Collection', 'name': 'The Dead Sea Scrolls (non-biblical)',
            'url': request.build_absolute_uri('/library/scrolls/'), 'inLanguage': ['he', 'arc'],
            'creator': {'@type': 'Person', 'name': 'Martin G. Abegg Jr.'}, 'isAccessibleForFree': True,
            'license': 'https://creativecommons.org/licenses/by-nc/4.0/'}]),
    }
    return _cached(render(request, 'library_scrolls_index.html', context))


def scroll_text(request, slug, page_no=None):
    from search import qumran
    if page_no == '1':
        return redirect(qumran.scroll_href(slug), permanent=True)
    page = qumran.scroll_page(slug, int(page_no or 1))
    if page is None:
        raise Http404('No such scroll')
    name = page['name'] or page['scroll']
    plain = re.sub(r' ([a-z]{1,2})$', r' \1', name)
    url = request.build_absolute_uri(page['page_href'])
    of = f" (page {page['page']} of {page['pages']})" if page['pages'] > 1 else ''
    first = next((ln for p in page['parts'] for ln in p['lines']), None)
    opening = re.sub(r'<[^>]+>', '', first['html'])[:90] if first else ''
    size = (f"{page['columns']} column{'s' if page['columns'] != 1 else ''}" if page['columns'] else '') or \
           f"{page['fragments']} fragment{'s' if page['fragments'] != 1 else ''}"
    context = {
        'page': page, 'credit': qumran.CREDIT_HTML, 'size': size,
        'meta_title': (f"{page['scroll']} {plain}: the text, word by word{of} | Dead Sea Scrolls"
                       if page['name'] else f"{page['scroll']}: the text, word by word{of} | Dead Sea Scrolls"),
        'glosses_json': json.dumps(page['glosses'], ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/'),
        'meta_description': (f"{page['scroll']}{' (' + plain + ')' if page['name'] else ''}, a Dead Sea Scroll from "
                             f"{page['site']}: {page['words']:,} words in {size}, as Martin Abegg transcribed them, "
                             f"with links to the Hebrew lexicon{of}. " + ('It begins: ' if page['page'] == 1 else '')
                             + opening)[:300],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'CreativeWork', 'name': f"{page['scroll']} {plain}".strip(),
             'url': url, 'inLanguage': 'arc' if page['aramaic'] else 'he', 'isAccessibleForFree': True,
             'isPartOf': {'@type': 'Collection', 'name': 'The Dead Sea Scrolls',
                          'url': request.build_absolute_uri('/library/scrolls/')},
             **({'sameAs': page['iaa']} if page.get('iaa') else {})},
            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Dead Sea Scrolls', 'item': request.build_absolute_uri('/library/scrolls/')},
                {'@type': 'ListItem', 'position': 2, 'name': page['scroll'], 'item': url}]},
        ]),
    }
    return _cached(render(request, 'library_scroll_text.html', context))


# ---- Menahem ben Saruq's Mahberet (search/menahem.py) -------------------------------------------------------
# /library/menahem/           the letters and every headword
# /library/menahem/<letter>/  one letter's entries, in English beside the Hebrew
MENAHEM = {'title': 'Menahem’s Mahberet', 'full_title': 'Mahberet Menahem', 'edition': 'Filipowski’s edition, London 1854'}


def _menahem_book(request):
    return {
        '@type': 'Book', 'name': MENAHEM['full_title'], 'alternateName': ['Machberet Menachem', 'מחברת מנחם'],
        'author': {'@type': 'Person', 'name': 'Menahem ben Saruq', 'alternateName': ['Menahem ibn Saruq', 'מנחם בן סרוק']},
        'editor': {'@type': 'Person', 'name': 'Herschell Filipowski'}, 'datePublished': '1854', 'inLanguage': 'he',
        'url': request.build_absolute_uri('/library/menahem/'), 'isAccessibleForFree': True,
        'sameAs': 'https://www.sefaria.org/Machberet_Menachem',
        'workTranslation': {'@type': 'Book', 'name': 'The Mahberet of Menahem ben Saruq, in English', 'inLanguage': 'en',
                            'url': request.build_absolute_uri('/library/menahem/')},
    }


def menahem_index(request):
    from search import introductions, menahem
    idx = menahem.letters()
    if not idx:
        raise Http404('Menahem is not loaded')
    query = (request.GET.get('q') or '').strip()[:60]
    stats = {k: f'{v:,}' for k, v in menahem.stats().items()}
    context = {
        'book': MENAHEM, 'letters': idx, 'stats': stats, 'credit': menahem.CREDIT_HTML,
        'introduction': introductions.href('menahem') if introductions.page('menahem') else None, 'query': query, 'results': menahem.find(query) if query else None,
        'meta_title': 'Menahem ben Saruq’s Mahberet in English: the first Hebrew dictionary of the Bible',
        'meta_description': (f'The Mahberet of Menahem ben Saruq (Córdoba, c. 950), the first dictionary of Biblical Hebrew '
                             f'written in Hebrew: all {stats["entries"]} entries in English beside the Hebrew, with '
                             f'{stats["quotes"]} quotations linked to the verses.'),
        'jsonld_schemas': _jsonld([{'@context': 'https://schema.org', **_menahem_book(request)}]),
    }
    if query:
        context['meta_robots'] = 'noindex, follow'
    return _cached(render(request, 'library_menahem_index.html', context))


def menahem_letter(request, letter):
    from search import menahem
    page = menahem.letter_page(letter)
    if page is None:
        raise Http404('No such letter')
    url = request.build_absolute_uri(page['href'])
    book = _menahem_book(request)
    some = ', '.join(e['headword'] + (f" ({e['gloss'].split(';')[0]})" if e['gloss'] else '') for e in page['entries'] if e['gloss'])[:170]
    context = {
        'book': MENAHEM, 'page': page, 'letters': menahem.letters(), 'credit': menahem.CREDIT_HTML,
        'meta_title': f"Menahem’s Mahberet in English: the letter {page['name']} ({page['letter']}), {len(page['entries'])} roots",
        'meta_description': (f"Menahem ben Saruq’s dictionary of Biblical Hebrew (c. 950) on the {len(page['entries'])} roots "
                             f"under {page['name']}, in English beside the Hebrew: {some}")[:300],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'DefinedTermSet', 'name': f"Mahberet Menahem: {page['name']}",
             'url': url, 'inLanguage': ['en', 'he'], 'isPartOf': book, 'isAccessibleForFree': True},
            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': MENAHEM['title'], 'item': request.build_absolute_uri('/library/menahem/')},
                {'@type': 'ListItem', 'position': 2, 'name': page['name'], 'item': url}]},
        ]),
    }
    return _cached(render(request, 'library_menahem_letter.html', context))


# ---- the introductions of Menahem and Radak (search/introductions.py) ----------------------------------------
# /library/menahem/introduction/ and /library/radak/introduction/, in English beside the Hebrew
def library_introduction(request, work):
    from search import introductions
    page = introductions.page(work)
    if page is None:
        raise Http404('This introduction is not loaded')
    url = request.build_absolute_uri(page['href'])
    book = {'menahem': _menahem_book, 'radak': _radak_book}[work](request)
    context = {
        'page': page, 'credit': page['credit'], 'meta_title': page['meta_title'], 'meta_description': page['meta_description'],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'Chapter', 'name': page['title'], 'url': url, 'inLanguage': ['en', 'he'],
             'isPartOf': book, 'isAccessibleForFree': True},
            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': page['book'], 'item': book['url']},
                {'@type': 'ListItem', 'position': 2, 'name': 'Introduction', 'item': url}]},
        ]),
    }
    return _cached(render(request, 'library_introduction.html', context))


# ---- Rashi, Ibn Ezra and Radak on words (search/commentators.py) ---------------------------------------------
# /library/commentators/                    the chapters done so far
# /library/commentators/<book>/<chapter>/   one chapter's notes, in English beside the Hebrew
def commentators_index(request):
    from search import commentators as com
    done = com.chapters()
    if not done:
        raise Http404('The commentators are not loaded')
    stats = com.stats()
    total = f"{stats.get('notes', 0):,}"
    url = request.build_absolute_uri('/library/commentators/')
    context = {
        'stats': stats, 'total': total, 'credit': com.CREDIT_HTML,
        'books': [{'book': b, 'chapters': [{'chapter': c, 'count': n, 'href': com.chapter_href(b, c)} for c, n in cs.items()]}
                  for b, cs in done.items()],
        'meta_title': 'Rashi, Ibn Ezra and Radak on the words of the Hebrew Bible, in English',
        'meta_description': (f'What Rashi, Ibn Ezra and Radak say about the words of the Hebrew Bible: meaning, root, grammar and '
                             f'Old French glosses. {total} notes in English beside the Hebrew, linked to every verse.'),
        'jsonld_schemas': _jsonld([{'@context': 'https://schema.org', '@type': 'CollectionPage',
                                    'name': 'Rashi, Ibn Ezra and Radak on the words of the Hebrew Bible', 'url': url,
                                    'inLanguage': ['en', 'he'], 'isAccessibleForFree': True}]),
    }
    return _cached(render(request, 'library_commentators_index.html', context))


def commentators_chapter(request, book, chapter):
    from search import commentators as com
    from search.seo_utils import slug_to_book
    name = slug_to_book(book)
    page = com.chapter_page(name, chapter) if name else None
    if page is None:
        raise Http404('No notes on this chapter')
    url = request.build_absolute_uri(page['href'])
    if request.path != page['href']:
        from django.shortcuts import redirect
        return redirect(page['href'], permanent=True)
    label = f"{page['book']} {page['chapter']}"
    words = list(dict.fromkeys(n['headword'] for v in page['verses'] for n in v['notes']))[:12]
    context = {
        'page': page, 'credit': com.CREDIT_HTML,
        'meta_title': f"{page['who']} on the Hebrew words of {label}, in English",
        'meta_description': (f"{page['count']} notes by {page['who']} on the words of {label}, in English beside the "
                             f"Hebrew: meaning, root and grammar of {', '.join(words)}.")[:300],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'Article', 'headline': f"{page['who']} on the words of {label}",
             'url': url, 'inLanguage': ['en', 'he'], 'isAccessibleForFree': True,
             'about': [{'@type': 'Person', 'name': n} for n in page['people']]},
            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Rashi, Ibn Ezra and Radak',
                 'item': request.build_absolute_uri('/library/commentators/')},
                {'@type': 'ListItem', 'position': 2, 'name': label, 'item': url}]},
        ]),
    }
    return _cached(render(request, 'library_commentators_chapter.html', context))


# ---- Radak's Sefer HaShorashim (search/radak.py) ------------------------------------------------------------
# /library/radak/         every root translated so far
# /library/radak/<root>/  one root, in English beside the Hebrew
def _radak_book(request):
    return {
        '@type': 'Book', 'name': 'Sefer HaShorashim', 'alternateName': ['Book of Roots', 'ספר השרשים'],
        'author': {'@type': 'Person', 'name': 'David Kimhi', 'alternateName': ['Radak', 'David Kimchi', 'רד"ק']},
        'inLanguage': 'he', 'url': request.build_absolute_uri('/library/radak/'), 'isAccessibleForFree': True,
        'sameAs': 'https://www.sefaria.org/Sefer_HaShorashim',
        'workTranslation': {'@type': 'Book', 'name': 'The Book of Roots of David Kimhi, in English', 'inLanguage': 'en',
                            'url': request.build_absolute_uri('/library/radak/')},
    }


def radak_index(request):
    from search import introductions, radak
    idx = radak.letters()
    if not idx:
        raise Http404('Radak is not loaded')
    query = (request.GET.get('q') or '').strip()[:60]
    results = radak.find(query) if query else None
    if results and len(results) == 1:
        return redirect(results[0]['href'])
    stats = {k: f'{v:,}' for k, v in radak.stats().items()}
    context = {
        'letters': idx, 'stats': stats, 'credit': radak.CREDIT_HTML, 'query': query, 'results': results,
        'introduction': introductions.href('radak') if introductions.page('radak') else None,
        'meta_title': 'Radak’s Sefer HaShorashim in English: David Kimhi’s Book of Roots',
        'meta_description': (f'The Sefer HaShorashim (Book of Roots) of David Kimhi, Radak, in English beside the Hebrew: '
                             f'{stats["entries"]} roots of Biblical Hebrew, with {stats["quotes"]} quotations linked to the verses.'),
        'jsonld_schemas': _jsonld([{'@context': 'https://schema.org', **_radak_book(request)}]),
    }
    if query:
        context['meta_robots'] = 'noindex, follow'
    return _cached(render(request, 'library_radak_index.html', context))


def radak_entry(request, root):
    from search import radak
    slug = re.sub(r'[^\u05D0-\u05EA0-9-]', '', root)[:20]
    page = radak.entry_page(slug) if slug else None
    if page is None:
        raise Http404('No such root')
    if slug != root:
        return redirect(page['href'], permanent=True)
    url = request.build_absolute_uri(page['href'])
    book = _radak_book(request)
    context = {
        'page': page, 'credit': radak.CREDIT_HTML,
        'meta_title': f"{page['headword']} in Radak’s Book of Roots" + (f": {page['gloss'].split(';')[0]}" if page['gloss'] else '') + ' | RBT',
        'meta_description': f"David Kimhi (Radak) on the Hebrew root {page['headword']}, in English: {page['plain']}"[:300],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'DefinedTerm', 'name': page['headword'], 'url': url,
             'description': page['gloss'] or None, 'inDefinedTermSet': {'@type': 'DefinedTermSet', 'name': 'Sefer HaShorashim',
                                                                       'url': book['url']}},
            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Radak’s Book of Roots', 'item': book['url']},
                {'@type': 'ListItem', 'position': 2, 'name': page['headword'], 'item': url}]},
        ]),
    }
    return _cached(render(request, 'library_radak_entry.html', context))


# ---- Fürst's Hebrew & Chaldee Lexicon (search/fuerst.py) ------------------------------------------------------
# /library/fuerst/         the book: letters, every page, search
# /library/fuerst/<page>/  one printed page beside its scan
def _fuerst_book(request):
    return {
        '@type': 'Book', 'name': 'A Hebrew & Chaldee Lexicon to the Old Testament',
        'author': {'@type': 'Person', 'name': 'Julius Fürst'}, 'translator': {'@type': 'Person', 'name': 'Samuel Davidson'},
        'datePublished': '1867', 'inLanguage': ['en', 'he', 'arc'], 'isAccessibleForFree': True,
        'url': request.build_absolute_uri('/library/fuerst/'),
    }


def fuerst_index(request):
    from search import fuerst
    pages = fuerst.pages()
    if not pages:
        raise Http404('Fürst is not loaded')
    query = (request.GET.get('q') or '').strip()[:60]
    go = query if query.isdigit() else (request.GET.get('p') or '').strip()[:6]
    if go and any(p['label'] == go for p in pages):
        return redirect(fuerst.page_href(go))
    letters = fuerst.letters()
    at = {label: c for c, label, _ in reversed(letters)}
    sections = []
    for p in pages:
        if p['label'] in at or not sections or p['appendix'] != sections[-1]['appendix']:
            sections.append({'letter': at.get(p['label'], ''), 'pages': [], 'appendix': p['appendix']})
        sections[-1]['pages'].append(p)
    context = {
        'sections': sections, 'letters': letters, 'page_count': f'{len(pages):,}', 'first': pages[0]['label'], 'last': pages[-1]['label'],
        'stats': {k: f'{v:,}' for k, v in fuerst.stats().items()}, 'credit': fuerst.CREDIT_HTML,
        'query': query, 'go_missing': go, 'results': fuerst.find(query) if query and not go else None,
        'meta_title': 'Fürst’s Hebrew & Chaldee Lexicon (1867), searchable, page by page',
        'meta_description': ('Julius Fürst’s Hebrew and Chaldee Lexicon to the Old Testament, in Samuel Davidson’s English (1867), as '
                             'searchable text for the first time: every page beside its scan, linked to Strong’s numbers and to '
                             'every verse cited.'),
        'og_image': fuerst.scan_url(pages[0]['label']),
        'jsonld_schemas': _jsonld([{'@context': 'https://schema.org', **_fuerst_book(request)}]),
    }
    if query or go:
        context['meta_robots'] = 'noindex, follow'
    return _cached(render(request, 'library_fuerst_index.html', context))


def fuerst_page(request, label):
    from search import fuerst
    if label != str(int(label)):
        return redirect(fuerst.page_href(int(label)), permanent=True)
    page = fuerst.page(label)
    if page is None:
        raise Http404('No such page')
    starts = [c for c in page['chunks'] if c.get('headword') and not c['continued']]
    first, last = _plain(page['first']), _plain(page['last'])
    span = f'{first} – {last}' if first and last and first != last else first or _plain(page['chunks'][0]['headword'] if page['chunks'] else '')
    bits = [f"{_plain(c['headword'])} ({c['strongs'][0]['g']})" for c in starts if c['strongs'] and c['strongs'][0]['g']]
    url = request.build_absolute_uri(fuerst.page_href(label))
    title = f'Fürst’s Hebrew Lexicon p. {label}: {span}'
    if page['appendix']:
        title = f'Fürst’s Hebrew Lexicon p. {label}: hard verb forms, {span}'
        bits = ['hard Hebrew and Aramaic verb forms explained, ' + ', '.join(_plain(c['headword']) for c in starts[:12])]
    context = {
        'page': page, 'span': span, 'credit': fuerst.CREDIT_HTML, 'meta_title': title,
        'meta_description': (f'Fürst’s Hebrew & Chaldee Lexicon (1867), page {label}: ' + (', '.join(bits[:7]) or span) +
                             '. The full text beside the printed page, with every verse linked.')[:300],
        'og_image': page['scan'],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'WebPage', 'name': title, 'url': url, 'isPartOf': _fuerst_book(request),
             'isAccessibleForFree': True, 'inLanguage': ['en', 'he', 'arc'],
             'primaryImageOfPage': {'@type': 'ImageObject', 'contentUrl': page['scan'], 'caption': f'Fürst (1867), printed page {label}'},
             'about': [{'@type': 'DefinedTerm', 'name': _plain(c['headword']), 'inDefinedTermSet': request.build_absolute_uri('/library/fuerst/')}
                       for c in starts[:30]]},
            {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Fürst’s Lexicon', 'item': request.build_absolute_uri('/library/fuerst/')},
                {'@type': 'ListItem', 'position': 2, 'name': f'Page {label}', 'item': url}]}]),
    }
    return _cached(render(request, 'library_fuerst_page.html', context))


# ---- Parkhurst's Hebrew and English Lexicon, without Points (search/parkhurst.py) ---------------------------------------
# /library/parkhurst/               the book: letters, every page, search
# /library/parkhurst/introduction/  who he was, how he worked, what is left out
# /library/parkhurst/<page>/        one printed page beside its scan
def _parkhurst_book(request):
    return {
        '@type': 'Book', 'name': 'An Hebrew and English Lexicon, without Points', 'bookEdition': '8th edition',
        'author': {'@type': 'Person', 'name': 'John Parkhurst', 'birthDate': '1728', 'deathDate': '1797'},
        'datePublished': '1823', 'inLanguage': ['en', 'he', 'arc'], 'isAccessibleForFree': True,
        'url': request.build_absolute_uri('/library/parkhurst/'),
    }


def _parkhurst_crumbs(request, name, url):
    return {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'Parkhurst’s Lexicon', 'item': request.build_absolute_uri('/library/parkhurst/')},
        {'@type': 'ListItem', 'position': 2, 'name': name, 'item': url}]}


def parkhurst_index(request):
    from search import parkhurst
    pages = parkhurst.pages()
    if not pages:
        raise Http404('Parkhurst is not loaded')
    query = (request.GET.get('q') or '').strip()[:60]
    go = query if query.isdigit() else (request.GET.get('p') or '').strip()[:6]
    if go and any(p['label'] == go for p in pages):
        return redirect(parkhurst.page_href(go))
    letters = parkhurst.letters()
    at = {label: c for c, label, _ in reversed(letters)}
    sections = []
    for p in pages:
        if p['label'] in at or not sections:
            sections.append({'letter': at.get(p['label'], ''), 'pages': []})
        sections[-1]['pages'].append(p)
    context = {
        'sections': sections, 'letters': letters, 'page_count': f'{len(pages):,}', 'first': pages[0]['label'], 'last': pages[-1]['label'],
        'stats': {k: f'{v:,}' for k, v in parkhurst.stats().items()}, 'credit': parkhurst.CREDIT_HTML, 'label': parkhurst.LABEL,
        'query': query, 'go_missing': go, 'results': parkhurst.find(query) if query and not go else None,
        'meta_title': 'Parkhurst’s Hebrew and English Lexicon without Points (1823), searchable',
        'meta_description': ('John Parkhurst’s Hebrew and English Lexicon, without Points (8th edition, 1823) as searchable text: '
                             'every page beside its scan, linked to Strong’s numbers, to every verse cited and to the later lexicons.'),
        'og_image': parkhurst.scan_url(1),
        'jsonld_schemas': _jsonld([{'@context': 'https://schema.org', **_parkhurst_book(request)}]),
    }
    if query or go:
        context['meta_robots'] = 'noindex, follow'
    return _cached(render(request, 'library_parkhurst_index.html', context))


def parkhurst_introduction(request):
    from search import parkhurst
    if not parkhurst.pages():
        raise Http404('Parkhurst is not loaded')
    url = request.build_absolute_uri('/library/parkhurst/introduction/')
    title = 'Reading Parkhurst: a Hebrew lexicon without the vowel points'
    return _cached(render(request, 'library_parkhurst_introduction.html', {
        'credit': parkhurst.CREDIT_HTML, 'meta_title': title, 'og_image': parkhurst.scan_url(1),
        'meta_description': ('Who John Parkhurst was, how he drew each Hebrew root from its consonants alone, why he rejected the vowel '
                             'points, where his Hutchinsonian ideas mislead him, and what this edition leaves out.'),
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'Article', 'headline': title, 'url': url, 'about': _parkhurst_book(request),
             'publisher': {'@type': 'Organization', 'name': 'Real Bible Translation Project'}, 'isAccessibleForFree': True, 'inLanguage': 'en'},
            _parkhurst_crumbs(request, 'Introduction', url)]),
    }))


def parkhurst_page(request, label):
    from search import parkhurst
    if label != str(int(label)):
        return redirect(parkhurst.page_href(int(label)), permanent=True)
    page = parkhurst.page(label)
    if page is None:
        raise Http404('No such page')
    starts = [c for c in page['chunks'] if c.get('headword') and not c['continued']]
    first, last = page['first'], page['last']
    span = f'{first} – {last}' if first and last and first != last else first
    bits = [f"{c['headword']} ({c['strongs'][0]['g']})" for c in starts if c.get('strongs') and c['strongs'][0]['g']]
    url = request.build_absolute_uri(parkhurst.page_href(label))
    title = f'Parkhurst’s Hebrew Lexicon p. {label}: {span}'
    context = {
        'page': page, 'span': span, 'credit': parkhurst.CREDIT_HTML, 'label': parkhurst.LABEL, 'meta_title': title,
        'meta_description': (f'Parkhurst’s Hebrew and English Lexicon, without Points (1823), page {label}: ' + (', '.join(bits[:7]) or span) +
                             '. The text beside the printed page, with every verse linked.')[:300],
        'og_image': page['scan'],
        'jsonld_schemas': _jsonld([
            {'@context': 'https://schema.org', '@type': 'WebPage', 'name': title, 'url': url, 'isPartOf': _parkhurst_book(request),
             'isAccessibleForFree': True, 'inLanguage': ['en', 'he', 'arc'],
             'primaryImageOfPage': {'@type': 'ImageObject', 'contentUrl': page['scan'], 'caption': f'Parkhurst (1823), printed page {label}'},
             'about': [{'@type': 'DefinedTerm', 'name': c['headword'], 'inDefinedTermSet': request.build_absolute_uri('/library/parkhurst/')}
                       for c in starts[:30]]},
            _parkhurst_crumbs(request, f'Page {label}', url)]),
    }
    return _cached(render(request, 'library_parkhurst_page.html', context))
