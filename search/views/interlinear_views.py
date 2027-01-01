"""The New Testament interlinear by chapter: /interlinear/, /interlinear/titus/, /interlinear/titus/2/ (search/interlinear.py)."""
import json

from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_safe

from search import interlinear
from search.rbt_titles import rbt_books

GROUPS = (('The Gospels and Acts', 'Matthew', 'Acts'), ('Paul’s letters', 'Romans', 'Philemon'),
          ('Hebrews to Revelation', 'Hebrews', 'Revelation'))


def _url(book, number):
    return reverse('interlinear_chapter', kwargs={'slug': interlinear.BOOKS[book][1], 'number': number})


def _neighbours(book, number):
    """The chapters before and after, across books: Titus 3 is followed by Philemon 1."""
    places = [(name, n) for name, (_a, _s, chapters) in interlinear.BOOKS.items() for n in range(1, chapters + 1)]
    at = places.index((book, number))

    def link(i):
        return {'label': f'{places[i][0]} {places[i][1]}', 'url': _url(*places[i])} if 0 <= i < len(places) else None
    return link(at - 1), link(at + 1)


def _verses(data, slug, number):
    """The verses as the template prints them; only the words are long enough to be worth building in Python."""
    return [{**v, 'html': interlinear.words_html(v, data['lexicon']), 'url': f'/{slug}/{number}/{v["n"]}/',
             'only_other': bool(v['words']) and all(w['kind'] == 'variant' for w in v['words']),
             'row': len(v['headings']) + 1}
            for v in data['verses'] if v['words']]


def _page(request, book, number, data, **extra):
    slug = interlinear.BOOKS[book][1]
    return render(request, 'interlinear.html', {
        'book': book, 'number': number, 'slug': slug, 'verses': _verses(data, slug, number),
        'page_data': interlinear.page_json(data),
        'books_json': json.dumps([[name, s, n] for name, (_a, s, n) in interlinear.BOOKS.items()], separators=(',', ':')),
        **extra})


@require_safe
def interlinear_index(request):
    data = interlinear.chapter('John', 1)
    if data is None:
        raise Http404('The interlinear words are not there')
    first = {'verses': data['verses'][:1], 'parses': data['parses'],
             'lexicon': {w['number']: data['lexicon'][w['number']] for w in data['verses'][0]['words'] if w['number']}}
    names, groups = list(interlinear.BOOKS), []
    for title, start, end in GROUPS:
        part = names[names.index(start):names.index(end) + 1]
        groups.append((title, [(name, [(n, _url(name, n)) for n in range(1, interlinear.BOOKS[name][2] + 1)]) for name in part]))
    return _page(request, 'John', 1, first, index=True, groups=groups,
                 meta_title='Greek New Testament Interlinear: Every Word with Its Parsing and Lexicon | RBT',
                 meta_description='Read the Greek New Testament word by word, chapter by chapter. Choose what stands under each word, '
                                  'hide the words you know, and open the dictionaries beside the text.')


@require_safe
def interlinear_book(request, slug):
    book = interlinear.by_slug(slug)
    if not book:
        raise Http404('The interlinear has the books of the New Testament')
    return redirect(_url(book, 1))


@require_safe
def interlinear_chapter(request, slug, number):
    book = interlinear.by_slug(slug)
    data = interlinear.chapter(book, number) if book else None
    if data is None:
        raise Http404('The interlinear has the chapters of the New Testament')
    previous, following = _neighbours(book, number)
    url = request.build_absolute_uri(request.path)
    schema = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'Greek interlinear', 'item': request.build_absolute_uri(reverse('interlinear_index'))},
        {'@type': 'ListItem', 'position': 2, 'name': f'{book} {number}', 'item': url}]}
    return _page(request, book, number, data, rbt_title=rbt_books.get(book, book), previous=previous, following=following,
                 jsonld_schemas=json.dumps([schema]).replace('<', '\\u003c'),
                 meta_title=f'{book} {number} Interlinear: the Greek Word by Word with Parsing and Lexicon | RBT',
                 meta_description=(f'{book} {number} in Greek with English under every word, parsing, and the dictionaries beside the '
                                   'text: Liddell-Scott-Jones, the papyri, later Greek, and the Hebrew behind it in the Septuagint.'))
