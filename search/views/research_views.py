"""The public list of open research questions: /research/ (translate/research.py)."""
from collections import OrderedDict

from django.db import DatabaseError
from django.shortcuts import render
from django.views.decorators.http import require_GET

from translate import research


@require_GET
def research_page(request):
    params = {'status': 'open', 'testament': request.GET.get('testament', ''),
              'book': request.GET.get('book', ''), 'q': request.GET.get('q', '')}
    try:
        flags = research.filtered(params, public=True)
        books = research.book_counts(public=True)
    except DatabaseError:
        flags, books = [], []
    # Book → verse → flags, in the order of the Scriptures.
    grouped = OrderedDict()
    for flag in flags:
        entry = research.as_dict(flag)
        verses = grouped.setdefault(flag.book, OrderedDict())
        verses.setdefault((flag.chapter, flag.verse), {'ref': entry['ref'], 'url': entry['reader_url'], 'flags': []})['flags'].append(entry)
    groups = [{'book': book, 'verses': list(verses.values())} for book, verses in grouped.items()]
    total = len(flags)
    return render(request, 'research.html', {
        'groups': groups,
        'books': books,
        'total': total,
        'verse_total': sum(len(g['verses']) for g in groups),
        'book': params['book'],
        'q': params['q'],
        'meta_title': 'Open questions — words and verses under research | RBT',
        'meta_description': (f'{total:,} open questions in the Real Bible Translation: words and verses '
                             'still being researched, in the order of the Scriptures.'),
    })
