import re

from django.http import Http404, HttpResponsePermanentRedirect, JsonResponse
from django.core.paginator import Paginator
from django.shortcuts import render

from translate.db_utils import execute_query
from translate.translator import (
    get_lexicon_word_data,
    get_strongs_numeric_value,
    is_lexicon_excluded,
    convert_book_name,
)
from search.db_utils import safe_cache_get, safe_cache_set
from search.library import buhl_stats, lexicon_buhl, lexicon_etymology, lexicon_jastrow, lexicon_library_map
from search.seo_utils import generate_lexicon_schema, _get_verse_url
from search.views.utils import strip_hebrew_vowels

from . import bridge
from .rbt_entries import rbt_entry

LEXICON_DATA_CACHE_TTL = 60 * 60 * 24  # 24h — lexicon data is static/curated
LEXICON_LIST_CACHE_TTL = 60 * 60 * 24
PAGE_SIZE = 100


def _all_dictionary_words():
    """All Hebrew Strong's dictionary rows worth a word page, numerically
    ordered. Cached — this backs both index pagination and the sitemap, and
    rarely changes. Typographic markers (see is_lexicon_excluded) are dropped
    here, which keeps them out of the index and the sitemap at once."""
    cache_key = 'lexicon_hebrew_word_list_v2'
    cached = safe_cache_get(cache_key)
    if cached is not None:
        return cached

    rows = execute_query(
        """
        SELECT strong_number, lemma, xlit, strongs_def
        FROM old_testament.strongs_hebrew_dictionary
        ORDER BY CAST(regexp_replace(strong_number, '\\D', '', 'g') AS INTEGER);
        """,
        fetch='all'
    ) or []

    words = [
        {
            'strong_number': strong_number,
            'slug': strong_number.lower(),
            'lemma': lemma or '',
            'xlit': xlit or '',
            'strongs_def': strongs_def or '',
        }
        for strong_number, lemma, xlit, strongs_def in rows
        if not is_lexicon_excluded(strong_number)
    ]
    safe_cache_set(cache_key, words, LEXICON_LIST_CACHE_TTL)
    return words


def lexicon_root_redirect(request):
    return HttpResponsePermanentRedirect('/lexicon/hebrew/')


FINAL_FORMS = {'ך': 'כ', 'ם': 'מ', 'ן': 'נ', 'ף': 'פ', 'ץ': 'צ'}
LETTER_NAMES = {'א': 'Alef', 'ב': 'Bet', 'ג': 'Gimel', 'ד': 'Dalet', 'ה': 'He', 'ו': 'Vav', 'ז': 'Zayin',
                'ח': 'Het', 'ט': 'Tet', 'י': 'Yod', 'כ': 'Kaf', 'ל': 'Lamed', 'מ': 'Mem', 'נ': 'Nun',
                'ס': 'Samekh', 'ע': 'Ayin', 'פ': 'Pe', 'צ': 'Tsade', 'ק': 'Qof', 'ר': 'Resh', 'ש': 'Shin',
                'ת': 'Tav'}


def _first_letter(lemma):
    first = strip_hebrew_vowels(lemma or '')[:1]
    return FINAL_FORMS.get(first, first)


def _with_library(words):
    """The index rows with what the library holds for each: its Gesenius-Buhl page and gloss, Klein."""
    found = lexicon_library_map()
    return [{**w, **found.get(w['strong_number'], {})} for w in words]


def _menahem_count():
    """Roots in Menahem's Mahberet for its card on the index, '' when it is not loaded."""
    from search.menahem import letters
    count = sum(len(l['entries']) for l in letters())
    return f'{count:,}' if count else ''


def _commentators_count():
    """How many notes by Rashi, Ibn Ezra and Radak are loaded, as text; '' without any."""
    from search.commentators import stats
    n = stats().get('notes')
    return f'{n:,}' if n else ''


def _radak_count():
    """Roots of Radak's Sefer HaShorashim in English so far, '' when none is loaded."""
    from search.radak import letters
    count = sum(len(l['entries']) for l in letters())
    return f'{count:,}' if count else ''


def lexicon_index(request):
    every = _all_dictionary_words()
    letter = (request.GET.get('letter') or '').strip()[:1]
    words = [w for w in every if _first_letter(w['lemma']) == letter] if letter else every

    counts = {}
    for w in every:
        c = _first_letter(w['lemma'])
        if c in LETTER_NAMES:
            counts[c] = counts.get(c, 0) + 1
    letters = [(c, LETTER_NAMES[c], counts[c]) for c in LETTER_NAMES if c in counts]

    paginator = Paginator(words, PAGE_SIZE)
    page = paginator.get_page(request.GET.get('page') or 1)
    rows = _with_library(page.object_list)

    found = lexicon_library_map()
    stats = buhl_stats() or {}
    from search import fuerst, parkhurst
    fuerst_stats = fuerst.stats()
    parkhurst_stats = parkhurst.stats()
    letter_name = LETTER_NAMES.get(letter)
    if letter_name:
        meta_title = f"Hebrew words beginning with {letter_name} ({letter}) — Hebrew Lexicon | RBT"
        meta_description = (f"{len(words):,} Hebrew words beginning with {letter_name} ({letter}): Strong's numbers, "
                            "meanings, Klein's etymology, Gesenius-Buhl in English, BDB, Fürst and Gesenius.")
    else:
        meta_title = "Hebrew Lexicon: Strong's, Gesenius-Buhl, Klein & BDB | RBT"
        meta_description = (
            f"Every Hebrew word of the Old Testament ({len(every):,} Strong's numbers) with its meaning, "
            "Klein's etymology, Gesenius-Buhl in English, BDB, Fürst and Gesenius entries, and every verse it is in."
        )
    if page.number > 1:
        meta_title = meta_title.replace(' | RBT', f', page {page.number} | RBT')
        meta_description = f"Page {page.number} of {paginator.num_pages}. {meta_description}"

    context = {
        'meta_title': meta_title,
        'meta_description': meta_description,
        'page': page,
        'rows': rows,
        'page_numbers': paginator.get_elided_page_range(page.number, on_each_side=2, on_ends=1),
        'letters': letters,
        'active_letter': letter if letter_name else '',
        'letter_name': letter_name,
        'total_words': f'{len(every):,}',
        'shown_words': f'{len(words):,}',
        'stats': {
            'buhl': f"{sum(1 for v in found.values() if 'buhl' in v):,}",
            'klein': f"{sum(1 for v in found.values() if v.get('klein')):,}",
            'greek': bridge.counts()[0],
            'menahem': _menahem_count(),
            'radak': _radak_count(),
            'commentators': _commentators_count(),
            'fuerst': f"{fuerst_stats['entries']:,}" if fuerst_stats.get('entries') else '',
            'parkhurst': f"{parkhurst_stats['entries']:,}" if parkhurst_stats.get('entries') else '',
            'buhl_entries': f"{stats['entries']:,}" if stats.get('entries') else '',
        },
    }
    # letter and page views are their own pages ("Hebrew words beginning with Alef"), not copies of the index
    params = [(k, v) for k, v in (('letter', context['active_letter']), ('page', str(page.number)))
              if v and not (k == 'page' and v == '1')]
    if params:
        from urllib.parse import urlencode
        context['canonical_url'] = request.build_absolute_uri(request.path) + '?' + urlencode(params)
    return render(request, 'lexicon_index.html', context)


def _xlit_key(text):
    """Transliterations compared loosely: shâlôwm, shalom and shalowm are one word to a searcher."""
    import unicodedata
    t = unicodedata.normalize('NFD', (text or '').lower())
    t = ''.join(ch for ch in t if not unicodedata.combining(ch) and ch not in "ʼʽ'`’‘-· ")
    for a, b in (('ow', 'o'), ('uw', 'u'), ('iy', 'i'), ('kh', 'ch'), ('th', 't'), ('ph', 'p'), ('ts', 'ts')):
        t = t.replace(a, b)
    return re.sub(r'(.)\1+', r'\1', t)


def _search_words(query, limit=25):
    """Rank the dictionary for the search box: Strong's number, Hebrew (with or without points),
    transliteration, then English in Strong's definition and in Gesenius-Buhl's gloss."""
    words = _all_dictionary_words()
    number = re.fullmatch(r'[Hh]?\s*0*(\d{1,4})', query)
    if number:
        n = f'H{int(number.group(1))}'
        return [w for w in words if w['strong_number'] == n]
    found = lexicon_library_map()
    hebrew = strip_hebrew_vowels(query)
    is_hebrew = bool(re.search(r'[\u05d0-\u05ea]', hebrew))
    key = _xlit_key(query)
    english = re.compile(r'\b' + re.escape(query.lower()), re.I)
    whole = re.compile(r'\b' + re.escape(query.lower()) + r'(?:s|es)?\b', re.I)   # god finds "gods
    try:
        from search.word_occurrences import strongs_counts
        counts = strongs_counts('hebrew')
    except Exception:
        counts = {}
    import math
    scored = []
    for k, w in enumerate(words):
        score = 0
        if is_hebrew:
            lemma = strip_hebrew_vowels(w['lemma'])
            score = 100 if lemma == hebrew else 70 if lemma.startswith(hebrew) else 40 if hebrew in lemma else 0
        else:
            x = _xlit_key(w['xlit'])
            if key and x == key:
                score = 95
            elif key and len(key) > 2 and x.startswith(key):
                score = 60
            d = (w['strongs_def'] or '').lower()
            m = whole.search(d)
            if m:
                score = max(score, 80 if m.start() < 12 else 55)
            elif english.search(d):
                score = max(score, 40 if english.search(d).start() < 12 else 25)
            gloss = ((found.get(w['strong_number']) or {}).get('buhl') or {}).get('gloss', '')
            g = whole.search(gloss) if gloss else None
            if g:
                score = max(score, 80 if g.start() < 12 else 55)
        if score:
            # among equal matches, the words the Bible uses most come first
            score += min(15, 5 * math.log10(1 + counts.get(w['strong_number'][1:], 0)))
            scored.append((-score, k, w))
    scored.sort(key=lambda t: (t[0], t[1]))
    return [w for _, _, w in scored[:limit]]


def lexicon_search(request):
    """The index's search box (JSON): Strong's numbers (H430, 430), Hebrew, transliteration or English."""
    query = (request.GET.get('term') or '').strip()[:60]
    if len(query) < 2 and not query.isdigit():
        return JsonResponse({'results': []})
    return JsonResponse({'results': _search_results(query)})


def _search_results(query, words=None):
    found = lexicon_library_map()
    return [{
        'strong_number': w['strong_number'],
        'slug': w['slug'],
        'lemma': w['lemma'],
        'xlit': w['xlit'],
        'strongs_def': (w['strongs_def'] or '')[:120],
        'url': f"/lexicon/hebrew/{w['slug']}/",
        'buhl': (found.get(w['strong_number']) or {}).get('buhl'),
        'klein': bool((found.get(w['strong_number']) or {}).get('klein')),
    } for w in (_search_words(query) if words is None else words)]


def lexicon_search_both(request):
    """The search box of both front pages: {'hebrew': [...], 'greek': [...], 'via': {...}}. ?first= names the page's own language,
    which gets the longer list. A Hebrew word also finds the Greek words that translate it in the Septuagint, and the reverse;
    'via' then holds the word they were found by."""
    from . import greek
    query, first = (request.GET.get('term') or '').strip()[:60], request.GET.get('first')
    if len(query) < 2 and not query.isdigit():
        return JsonResponse({'hebrew': [], 'greek': [], 'via': {}})
    own, other = 25, 8
    hebrew_words = _search_words(query, own if first != 'greek' else other)
    greek_words, via = greek.search_words(query, own if first == 'greek' else other), {}
    if hebrew_words and not greek_words and re.search('[\u05d0-\u05ea]', query):
        numbers = [g['number'] for g in bridge.greek_for(hebrew_words[0]['strong_number'])][:other]
        by_number = {w['number']: w for w in greek.greek_words()} if numbers else {}
        greek_words = [by_number[n] for n in numbers if n in by_number]
        via = {'greek': hebrew_words[0]['lemma']} if greek_words else {}
    elif greek_words and not hebrew_words and re.search('[\u0370-\u03ff\u1f00-\u1fff]', query):
        numbers = [h['number'] for h in bridge.hebrew_for(greek_words[0]['number'])][:other]
        by_number = {w['strong_number']: w for w in _all_dictionary_words()} if numbers else {}
        hebrew_words = [by_number[n] for n in numbers if n in by_number]
        via = {'hebrew': greek_words[0]['lemma']} if hebrew_words else {}
    return JsonResponse({'hebrew': _search_results(query, hebrew_words), 'greek': greek.search_results(greek_words), 'via': via})


def _canonical_slug(strongs_param: str):
    numeric_value = get_strongs_numeric_value(strongs_param or '')
    if numeric_value is None:
        return None
    return f'h{numeric_value}'


def _verse_link(occurrence):
    ref = occurrence.get('ref') or ''
    parts = ref.split('.')
    if len(parts) < 3:
        return None
    book_code = parts[0]
    chapter = parts[1]
    verse = parts[2].split('-')[0]
    book_name = convert_book_name(book_code) or book_code
    url = _get_verse_url('en', book_name, chapter, verse)
    if not url or url.startswith('?'):
        return None
    return {
        'book': book_name,
        'chapter': chapter,
        'verse': verse,
        'url': url,
    }


def lexicon_word_detail(request, strongs):
    canonical_slug = _canonical_slug(strongs)
    if canonical_slug is None:
        raise Http404("Not a valid Strong's number")

    if strongs != canonical_slug:
        return HttpResponsePermanentRedirect(f'/lexicon/hebrew/{canonical_slug}/')

    strong_number = 'H' + canonical_slug[1:]

    # Checked ahead of the cache read: markers cached before they were excluded
    # would otherwise keep serving from that entry.
    if is_lexicon_excluded(strong_number):
        raise Http404("Not a lexicon word")

    cache_key = f'lexicon_word_v1_{canonical_slug}'
    word = safe_cache_get(cache_key)
    if word is None:
        word = get_lexicon_word_data(strong_number)
        if word is not None:
            safe_cache_set(cache_key, word, LEXICON_DATA_CACHE_TTL)

    if word is None:
        raise Http404("No lexicon entry for this Strong's number")

    verse_links = []
    for occurrence in word['verse_occurrences']:
        link = _verse_link(occurrence)
        if link:
            verse_links.append({**occurrence, **link})

    klein = lexicon_etymology(word['strong_number'])
    buhl = lexicon_buhl(word['strong_number'])
    jastrow = lexicon_jastrow(word['strong_number'])
    from search.qumran import word_uses
    from search.cognates import cognates
    qumran = word_uses(word['strong_number'])
    cognate_rows = cognates(word['strong_number'])
    from search.menahem import lexicon_menahem
    menahem = lexicon_menahem(word['strong_number'])
    from search.radak import lexicon_radak
    radak = lexicon_radak(word['strong_number'])
    from search.commentators import lexicon_commentators
    commentators = lexicon_commentators(word['strong_number'])
    from search.fuerst import lexicon_fuerst
    fuerst = lexicon_fuerst(word['strong_number'])
    from search.parkhurst import lexicon_parkhurst
    parkhurst = lexicon_parkhurst(word['strong_number'])

    # neighbours in Strong's order, and the letter this word files under
    every = _all_dictionary_words()
    pos = next((k for k, w in enumerate(every) if w['strong_number'] == word['strong_number']), None)
    prev_word = every[pos - 1] if pos else None
    next_word = every[pos + 1] if pos is not None and pos + 1 < len(every) else None
    letter = _first_letter(word['lemma'])

    # the occurrences shown, by book, and how the RBT renders the word in them
    books, renderings = [], {}
    for occ in verse_links:
        if not books or books[-1]['book'] != occ['book']:
            books.append({'book': occ['book'], 'verses': []})
        books[-1]['verses'].append(occ)
        if occ.get('eng'):
            renderings[occ['eng']] = renderings.get(occ['eng'], 0) + 1
    renderings = sorted(renderings.items(), key=lambda kv: -kv[1])

    # Strong's numbers in the derivation ("plural of H433 (אלוה);") link to their pages
    from django.utils.html import escape
    derivation_html = re.sub(r'\bH(\d{1,4})\b', lambda m: f'<a href="/lexicon/hebrew/h{int(m.group(1))}/">H{m.group(1)}</a>',
                             escape(word.get('derivation') or ''))

    # the scanned lexicons live on the WordPress host; ask for them over https (the reader is https)
    for key in ('fuerst_entries', 'gesenius_entries'):
        for entry in word.get(key) or []:
            if (entry.get('scan_img_url') or '').startswith('http://'):
                entry['scan_img_url'] = 'https://' + entry['scan_img_url'][7:]

    short_def = (word['strongs_def'] or word['kjv_def'] or '')[:160]
    if klein or buhl:
        meta_title = f"{word['lemma']} ({word['strong_number']}) — Meaning & Etymology | Hebrew Lexicon | RBT"
        sources = "Strong's, BDB, Fürst, Gesenius" + (", Gesenius-Buhl (in English)" if buhl else "") + \
            (" and Klein's etymology" if klein else "")
    else:
        meta_title = f"{word['lemma']} ({word['strong_number']}) — Hebrew Lexicon | RBT"
        sources = "Strong's, BDB, Fürst, and Gesenius Hebrew lexicon entries"
    meta_description = (
        f"{word['lemma']} ({word['strong_number']}): " + (f"{short_def.rstrip(' .;,')}. " if short_def.strip() else '') +
        f"Full {sources} with {word['occurrence_count']} Bible occurrences."
    ).strip()

    context = {
        'meta_title': meta_title,
        'meta_description': meta_description,
        'word': word,
        'verse_links': verse_links,
        'jsonld_schemas': generate_lexicon_schema(request, word),
        'rbt_entry': rbt_entry(word['strong_number']),
        'klein': klein,
        'buhl': buhl,
        'jastrow': jastrow,
        'qumran': qumran,
        'cognates': cognate_rows,
        'menahem': menahem,
        'radak': radak,
        'commentators': commentators,
        'greek': bridge.greek_for(word['strong_number']),
        'fuerst': fuerst,
        'parkhurst': parkhurst,
        'prev_word': prev_word,
        'next_word': next_word,
        'letter': letter,
        'letter_name': LETTER_NAMES.get(letter, ''),
        'occurrence_books': books,
        'renderings': renderings,
        'derivation_html': derivation_html,
        'occurrence_count_shown': f"{word['occurrence_count']:,}" if word.get('occurrence_count') else '',
    }
    return render(request, 'lexicon_word.html', context)
