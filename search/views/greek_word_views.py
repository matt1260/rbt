"""Public page listing every NT verse a Greek Strong's number occurs in: /word/greek/<N>/."""
from django.db import connection
from django.http import Http404
from django.shortcuts import render

from search.greek_headwords import logeion_headword, logeion_url
from search.greek_occurrences import form_summary, strongs_verses, verse_text_html
from search.seo_utils import _get_verse_url
from translate.translator import convert_book_name

PAGE_SIZE = 50


def _verse_texts(verses):
    """{(book, chapter, verse): RBT English html} for one page of verses."""
    if not verses:
        return {}
    keys = [(v['book'], v['chapter'], v['verse']) for v in verses]
    placeholders = ', '.join(['(%s, %s, %s)'] * len(keys))
    with connection.cursor() as cursor:
        cursor.execute(f'SELECT book, chapter, startverse, rbt FROM new_testament.nt '
                       f'WHERE (book, chapter, startverse) IN ({placeholders})',
                       [part for key in keys for part in key])
        return {(b, c, v): rbt for b, c, v, rbt in cursor.fetchall()}


def greek_word_occurrences(request, strongs):
    number = str(int(strongs))
    verses = strongs_verses(number)
    if not verses:
        raise Http404(f"Strong's G{number} does not occur in the New Testament interlinear.")
    try:
        page = max(1, int(request.GET.get('page', '1')))
    except ValueError:
        page = 1
    pages = (len(verses) + PAGE_SIZE - 1) // PAGE_SIZE
    page = min(page, pages)
    shown = verses[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]
    texts = _verse_texts(shown)
    rows = []
    for v in shown:
        book_name = convert_book_name(v['book']) or v['book']
        rows.append({
            'reference': f'{book_name} {v["chapter"]}:{v["verse"]}',
            'url': _get_verse_url('en', book_name, v['chapter'], v['verse']),
            'forms': ' · '.join(v['forms']),
            'glosses': '; '.join(v['glosses']),
            'count': v['count'],
            'text': verse_text_html(texts.get((v['book'], v['chapter'], v['verse']))),
        })
    forms = form_summary(verses)
    total = sum(v['count'] for v in verses)
    headword = logeion_headword('', number, forms[0][0] if forms else '')
    return render(request, 'greek_word_occurrences.html', {
        'strongs': number,
        'headword': headword,
        'logeion': logeion_url(headword),
        'forms': forms[:24],
        'more_forms': max(0, len(forms) - 24),
        'total': total,
        'total_shown': f'{total:,}',
        'verse_count': len(verses),
        'verse_count_shown': f'{len(verses):,}',
        'rows': rows,
        'page': page,
        'pages': pages,
        'first_number': (page - 1) * PAGE_SIZE + 1,
        'last_number': (page - 1) * PAGE_SIZE + len(rows),
        'is_staff': request.user.is_authenticated and request.user.is_staff,
        'meta_title': f"Strong's G{number} {headword} — every New Testament occurrence | RBT",
        'meta_description': (f"All {total:,} occurrences of Strong's G{number} ({headword}) in "
                             f"{len(verses):,} New Testament verses, with the Real Bible Translation."),
    })
