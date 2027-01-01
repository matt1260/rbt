"""Public pages listing every verse a Strong's number occurs in: /word/greek/<N>/, /word/hebrew/<N>/."""
from django.db import connection
from django.db.models import Q
from django.http import Http404
from django.shortcuts import render

from search.greek_headwords import logeion_headword, logeion_url
from search.models import Genesis
from search.seo_utils import _get_verse_url
from search.word_occurrences import form_summary, strongs_verses, verse_text_html
from translate.translator import convert_book_name

PAGE_SIZE = 50
# hebrewdata codes convert_book_name does not know (search/scholarship.py)
BOOK_CODES = {'Joe': 'Joel', 'Nah': 'Nahum'}


def _book_name(code):
    return convert_book_name(code) or BOOK_CODES.get(code) or code


def _greek_texts(verses):
    """{(book, chapter, verse): (RBT English html, '')} for one page of NT verses."""
    keys = [(v['book'], v['chapter'], v['verse']) for v in verses]
    placeholders = ', '.join(['(%s, %s, %s)'] * len(keys))
    with connection.cursor() as cursor:
        cursor.execute(f'SELECT book, chapter, startverse, rbt FROM new_testament.nt '
                       f'WHERE (book, chapter, startverse) IN ({placeholders})',
                       [part for key in keys for part in key])
        return {(b, c, v): (rbt, '') for b, c, v, rbt in cursor.fetchall()}


def _hebrew_texts(verses):
    """
    {(book, chapter, verse): (html, kind)} for one page of OT verses: the RBT paraphrase where there
    is one (Genesis: genesis.rbt_reader; other books: the verse's -01 hebrewdata row), else the
    RBT literal built from the word glosses, as the reader builds it (kind 'literal').
    """
    texts = {}
    genesis = [v for v in verses if v['book'] == 'Gen']
    if genesis:
        query = Q()
        for v in genesis:
            query |= Q(chapter=v['chapter'], verse=v['verse'])
        for g in Genesis.objects.filter(query).only('chapter', 'verse', 'rbt_reader', 'html'):
            if (g.rbt_reader or '').strip():
                texts[('Gen', g.chapter, g.verse)] = (g.rbt_reader, '')
            elif (g.html or '').strip():
                texts[('Gen', g.chapter, g.verse)] = (g.html, 'literal')
    rest = [v for v in verses if (v['book'], v['chapter'], v['verse']) not in texts]
    if rest:
        prefixes = [f"{v['ref']}-%" for v in rest]
        with connection.cursor() as cursor:
            cursor.execute('SELECT ref, eng, html FROM old_testament.hebrewdata WHERE '
                           + ' OR '.join(['ref LIKE %s'] * len(prefixes)) + ' ORDER BY id', prefixes)
            rows = cursor.fetchall()
        words, paraphrase = {}, {}
        for ref, eng, html in rows:
            verse_ref, seq = ref.rsplit('-', 1)
            words.setdefault(verse_ref, []).append((eng or '').replace('\xa0', ' ').strip())
            if seq == '01' and (html or '').strip():
                paraphrase[verse_ref] = html
        for v in rest:
            key = (v['book'], v['chapter'], v['verse'])
            if v['ref'] in paraphrase:
                texts[key] = (paraphrase[v['ref']], '')
            elif words.get(v['ref']):
                texts[key] = (' '.join(w for w in words[v['ref']] if w), 'literal')
    return texts


def _hebrew_entry(number):
    """(lemma, transliteration, definition) from Strong's Hebrew dictionary."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT lemma, xlit, strongs_def FROM old_testament.strongs_hebrew_dictionary '
                       'WHERE strong_number = %s', [f'H{number}'])
        row = cursor.fetchone()
    return tuple((x or '').strip() for x in row) if row else ('', '', '')


def word_occurrences_page(request, strongs, language):
    number = str(int(strongs))
    verses = strongs_verses(number, language)
    if not verses:
        raise Http404(f"Strong's {number} has no occurrences page.")
    try:
        page = max(1, int(request.GET.get('page', '1')))
    except ValueError:
        page = 1
    pages = (len(verses) + PAGE_SIZE - 1) // PAGE_SIZE
    page = min(page, pages)
    shown = verses[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]
    texts = (_greek_texts if language == 'greek' else _hebrew_texts)(shown)
    rows = []
    for v in shown:
        book_name = _book_name(v['book'])
        html, kind = texts.get((v['book'], v['chapter'], v['verse']), ('', ''))
        rows.append({
            'reference': f'{book_name} {v["chapter"]}:{v["verse"]}',
            'url': _get_verse_url('en', book_name, v['chapter'], v['verse']),
            'forms': ' · '.join(v['forms']),
            'glosses': '; '.join(v['glosses']),
            'count': v['count'],
            'text': verse_text_html(html),
            'literal': kind == 'literal',
        })
    forms = form_summary(verses)
    total = sum(v['count'] for v in verses)
    if language == 'greek':
        headword = logeion_headword('', number, forms[0][0] if forms else '')
        code, xlit, definition = f'G{number}', '', ''
        links = [('Lexicon', f'/lexicon/greek/g{number}/'), ('Λογεῖον', logeion_url(headword)), ('Biblehub', f'https://biblehub.com/greek/{number}.htm')]
        testament = 'New Testament'
        edit_url = f'/translate/word-occurrences/?strongs={number}'
    else:
        headword, xlit, definition = _hebrew_entry(number)
        headword = headword or (forms[0][0] if forms else '')
        code = f'H{number}'
        links = [('Lexicon', f'/lexicon/hebrew/h{number}/'),
                 ('Biblehub', f'https://biblehub.com/hebrew/{number}.htm')]
        testament = 'Hebrew Scriptures'
        edit_url = ''
    return render(request, 'word_occurrences_public.html', {
        'language': language,
        'code': code,
        'headword': headword,
        'xlit': xlit,
        'definition': definition,
        'links': links,
        'testament': testament,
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
        'edit_url': edit_url if request.user.is_authenticated and request.user.is_staff else '',
        'meta_title': f"Strong's {code} {headword} — every occurrence in the {testament} | RBT",
        'meta_description': (f"All {total:,} occurrences of Strong's {code} ({headword}) in "
                             f"{len(verses):,} verses of the {testament}, with the Real Bible Translation."),
    })


def greek_word_occurrences(request, strongs):
    return word_occurrences_page(request, strongs, 'greek')


def hebrew_word_occurrences(request, strongs):
    return word_occurrences_page(request, strongs, 'hebrew')


def word_renderings(request, language):
    """How the RBT renders each of a verse's words across the testament, for the verse page's
    word inspector: GET ?n=776,1961,... -> {"776": {"verses", "forms", "rows": [[gloss, n]]}}.
    One request per verse page, made by the page after it loads (search/verse_study.py)."""
    from django.http import JsonResponse
    from search.verse_study import renderings

    if language not in ('greek', 'hebrew'):
        raise Http404
    numbers = [n for n in (request.GET.get('n') or '').split(',') if n.strip()]
    response = JsonResponse(renderings(numbers, language))
    # An editor sees the new count as soon as a gloss is saved (search/word_occurrences.py forget_glosses)
    editor = getattr(getattr(request, 'user', None), 'is_authenticated', False)
    response['Cache-Control'] = 'private, no-cache' if editor else 'public, max-age=3600'
    return response


def word_etymology(request, language):
    """Klein's etymology for each of a verse's words, for the verse page's word inspector:
    GET ?n=5315,1254,... -> {"credit": {...}, "words": {"5315": [entry, ...]}} (search/library.py).
    One request per verse page, made after it loads, like word_renderings. Hebrew only for now."""
    from django.http import JsonResponse
    from search.library import etymology

    if language not in ('greek', 'hebrew'):
        raise Http404
    numbers = [n for n in (request.GET.get('n') or '').split(',') if n.strip()]
    response = JsonResponse(etymology(numbers, language))
    response['Cache-Control'] = 'public, max-age=86400'
    return response


def word_buhl(request, language):
    """Gesenius-Buhl (in English) for each of a verse's words: GET ?n=5315,1254,... ->
    {"credit": html, "words": {"5315": [entry, ...]}} (search/library.py buhl_for_words). Loaded after
    the page by the verse page's word inspector and by the OT editor's word cards. Hebrew only."""
    from django.http import JsonResponse
    from search.library import buhl_for_words

    if language != 'hebrew':
        raise Http404
    numbers = [n for n in (request.GET.get('n') or '').split(',') if n.strip()]
    response = JsonResponse(buhl_for_words(numbers))
    response['Cache-Control'] = 'public, max-age=86400'
    return response


def word_fuerst(request, language):
    """Fürst's articles for each of a verse's words: GET ?n=5315,... -> {"credit": html, "words": {"5315":
    [entry, ...]}} (search/fuerst.py for_words). Hebrew only."""
    from django.http import JsonResponse
    from search.fuerst import CREDIT_HTML, for_words

    if language != 'hebrew':
        raise Http404
    words = for_words([n for n in (request.GET.get('n') or '').split(',') if n.strip()])
    response = JsonResponse({'credit': CREDIT_HTML if words else '', 'words': {k[1:]: v for k, v in words.items()}})
    response['Cache-Control'] = 'public, max-age=86400'
    return response


def word_parkhurst(request, language):
    """The roots under which Parkhurst (1823) treats each of a verse's words: GET ?n=5315,... -> {"credit": html, "label": text,
    "words": {...}, "entries": {...}} (search/parkhurst.py for_words). Hebrew only."""
    from django.http import JsonResponse
    from search.parkhurst import CREDIT_HTML, LABEL, for_words

    if language != 'hebrew':
        raise Http404
    found = for_words([n for n in (request.GET.get('n') or '').split(',') if n.strip()])
    response = JsonResponse({'credit': CREDIT_HTML, 'label': LABEL, **found} if found else {'words': {}, 'entries': {}})
    response['Cache-Control'] = 'public, max-age=86400'
    return response


def word_jastrow(request, language):
    """Jastrow (the word in the Targums, Talmud and Midrash) for each of a verse's words: GET ?n=5315,...
    -> {"credit": html, "words": {"5315": [entry, ...]}} (search/library.py jastrow_for_words). Hebrew only."""
    from django.http import JsonResponse
    from search.library import jastrow_for_words

    if language != 'hebrew':
        raise Http404
    numbers = [n for n in (request.GET.get('n') or '').split(',') if n.strip()]
    response = JsonResponse(jastrow_for_words(numbers))
    response['Cache-Control'] = 'public, max-age=86400'
    return response


def word_entries(request, language):
    """The Greek dictionaries on one NT word (or a few): GET ?n=4998 -> {"words": {"4998": [{key, label, title, credit,
    entries}, ...]}} (search/greek_lexicon.py). Asked for by the word panel when a word is opened. Greek only."""
    from django.http import JsonResponse
    from django.utils.cache import get_conditional_response, set_response_etag
    from search.greek_lexicon import for_words

    if language != 'greek':
        raise Http404
    response = JsonResponse({'words': for_words((request.GET.get('n') or '').split(','))})
    # Browsers keep a copy but ask each time whether it is still current, so an import shows at once.
    response['Cache-Control'] = 'public, no-cache'
    response['X-Robots-Tag'] = 'noindex'
    set_response_etag(response)
    return get_conditional_response(request, etag=response['ETag'], response=response)


def word_scrolls(request, language):
    """The Dead Sea Scrolls that have a verse, lined up with the Masoretic text, for the verse page:
    GET ?slug=deuteronomy&c=5&v=10 (the reader's numbering) -> search/scrolls.py verse_witnesses()."""
    from django.http import JsonResponse
    from search.scrolls import verse_witnesses
    from search.seo_utils import slug_to_book

    if language != 'hebrew':
        raise Http404
    book = slug_to_book(request.GET.get('slug') or '')
    try:
        chapter, verse = int(request.GET.get('c')), int(request.GET.get('v'))
    except (TypeError, ValueError):
        raise Http404
    if not book:
        raise Http404
    response = JsonResponse(verse_witnesses(book, chapter, verse))
    response['Cache-Control'] = 'public, max-age=86400'
    response['X-Robots-Tag'] = 'noindex'
    return response


def word_notes(request, language):
    """Rashi's, Ibn Ezra's and Radak's notes on a verse's words, for the verse page: GET ?slug=genesis&c=1&v=2 (the
    reader's numbering) -> search/commentators.py verse_notes()."""
    from django.http import JsonResponse
    from search.commentators import verse_notes
    from search.seo_utils import slug_to_book

    if language != 'hebrew':
        raise Http404
    book = slug_to_book(request.GET.get('slug') or '')
    try:
        chapter, verse = int(request.GET.get('c')), int(request.GET.get('v'))
    except (TypeError, ValueError):
        raise Http404
    if not book:
        raise Http404
    response = JsonResponse(verse_notes(book, chapter, verse))
    response['Cache-Control'] = 'public, max-age=86400'
    response['X-Robots-Tag'] = 'noindex'
    return response


def word_qumran(request, language):
    """Where each of a verse's words is used in the non-biblical Dead Sea Scrolls: GET ?n=5315,...
    -> {"credit": html, "words": {"5315": {count, scroll_count, scrolls, samples}}} (search/qumran.py)."""
    from django.http import JsonResponse
    from search.qumran import uses_for_words

    if language != 'hebrew':
        raise Http404
    numbers = [n for n in (request.GET.get('n') or '').split(',') if n.strip()]
    response = JsonResponse(uses_for_words(numbers))
    response['Cache-Control'] = 'public, max-age=86400'
    response['X-Robots-Tag'] = 'noindex'
    return response


def word_grammar(request, language):
    """Where Gesenius' Hebrew Grammar cites a verse, for the verse page: GET ?slug=genesis&c=27&v=7 (the
    reader's numbering) -> search/grammar.py verse_cites()."""
    from django.http import JsonResponse
    from search.grammar import verse_cites
    from search.seo_utils import slug_to_book

    if language != 'hebrew':
        raise Http404
    book = slug_to_book(request.GET.get('slug') or '')
    try:
        chapter, verse = int(request.GET.get('c')), int(request.GET.get('v'))
    except (TypeError, ValueError):
        raise Http404
    if not book:
        raise Http404
    response = JsonResponse(verse_cites(book, chapter, verse))
    response['Cache-Control'] = 'public, max-age=86400'
    response['X-Robots-Tag'] = 'noindex'
    return response


def homonyms_page(request):
    """/homonyms/: every set of Klein homonyms with a word in the Hebrew Bible, each drawn as a map
    from Klein's words to the Strong's numbers (search/library.py homonym_sets; drawn by
    static/homonyms.js). ?q= filters by Hebrew or English."""
    from django.shortcuts import render
    from search.library import homonym_sets

    try:
        data = homonym_sets()
    except Exception:
        # the library tables are not there yet (production before the Klein import)
        raise Http404('The homonyms map is not available yet.')
    stats = data['stats']
    return render(request, 'homonyms.html', {
        'homonym_data': data,
        'shown': {k: f'{v:,}' for k, v in stats.items()},
        'query': (request.GET.get('q') or '')[:60],
        'meta_title': 'Homonyms — one spelling, several words in the Hebrew Bible | RBT',
        'meta_description': (f"{stats['sets']:,} Hebrew spellings that stand for more than one word, from Klein's "
                             f"etymological dictionary, mapped to Strong's numbers: {stats['merged']:,} places where "
                             f"one Strong's number holds two of Klein's words."),
    })
