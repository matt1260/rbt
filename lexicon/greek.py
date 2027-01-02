"""The Greek lexicon of the New Testament: /lexicon/greek/ (every word, by letter) and /lexicon/greek/g4998/ (one word:
how the RBT renders it, its entries in the dictionaries of search/greek_lexicon.py, and its verses)."""
import re
import time
import unicodedata
from collections import Counter

from django.core.paginator import Paginator
from django.http import Http404, HttpResponsePermanentRedirect, JsonResponse
from django.shortcuts import render
from django.urls import reverse

from search import greek_lexicon
from search.db_utils import execute_query, safe_cache_get, safe_cache_set
from search.greek_headwords import _table
from search.seo_utils import _get_verse_url
from search.word_occurrences import strongs_counts, strongs_verses
from translate.translator import convert_book_name

LETTERS = dict(zip('αβγδεζηθικλμνξοπρστυφχψω',
                   'Alpha Beta Gamma Delta Epsilon Zeta Eta Theta Iota Kappa Lambda Mu Nu Xi Omicron Pi Rho Sigma Tau '
                   'Upsilon Phi Chi Psi Omega'.split()))
_LATIN = dict(zip('αβγδεζηθικλμνξοπρστυφχψως', 'a b g d e z ē th i k l m n x o p r s t y ph ch ps ō s'.split()))
CACHE_KEY = greek_lexicon.CACHE_PREFIX + 'words_v2'
RENDERINGS_KEY = greek_lexicon.CACHE_PREFIX + 'renderings'
CACHE_SECONDS = 60 * 60 * 24
PAGE_SIZE = 100
VERSES_SHOWN = 300


def bare(word):
    """Letters only, lower case, one sigma: what the search and the A-to-Z compare."""
    decomposed = unicodedata.normalize('NFD', word or '')
    return ''.join(c for c in decomposed if not unicodedata.combining(c)).lower().replace('ς', 'σ')


def transliterate(word):
    """'σώφρων' -> 'sōphrōn', 'ὑποτάσσω' -> 'hypotassō'."""
    out, decomposed = [], unicodedata.normalize('NFD', word or '').lower()
    letters = re.findall(r'(.)([\u0300-\u036f]*)', decomposed)
    rough = any('\u0314' in marks for _, marks in letters[:2])
    for i, (letter, marks) in enumerate(letters):
        latin = _LATIN.get(letter, letter)
        following = letters[i + 1] if i + 1 < len(letters) else ('', '')
        previous = letters[i - 1][0] if i else ''
        if letter == 'υ' and (previous in tuple('αεηο') or following[0] == 'ι') and '\u0308' not in marks + following[1]:
            latin = 'u'
        elif letter == 'γ' and following[0] in tuple('γκξχ'):
            latin = 'n'
        out.append(latin)
    text = ''.join(out)
    if rough:
        text = 'rh' + text[1:] if text.startswith('r') else 'h' + text
    text = text.replace('rr', 'rrh')
    return text[:1].upper() + text[1:] if (word or '')[:1].isupper() else text


def _glosses():
    """{'4998': 'self-controlled'}: the RBT interlinear's commonest gloss of each word."""
    rows = execute_query('SELECT strongs, mode() WITHIN GROUP (ORDER BY english) FROM rbt_greek.strongs_greek '
                         "WHERE coalesce(english, '') <> '' GROUP BY strongs", fetch='all') or []
    return {str(int(re.sub(r'\D', '', s))): re.sub(r'^\[[^\]]*\]\s*', '', (g or '').replace('\xa0', ' ')).strip() for s, g in rows if re.search(r'\d', s or '')}


# A word whose own entry has the less useful short meaning: LSJ's τεσσεράκοντα says 'forty-nine'.
OTHER_ENTRY = {'5062'}


def _dictionary_glosses():
    """{'5457': 'light'}: the word's own entry first, then one filed under a look-alike or a relative (φώς, 'a man', is not φῶς,
    'light'); of two alike, the shorter Liddell and Scott."""
    rows = execute_query("SELECT es.strongs, e.work, e.gloss, es.method FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id "
                         "WHERE e.work IN ('middle-liddell', 'lsj') AND coalesce(e.gloss, '') <> '' ORDER BY e.id", fetch='all') or []
    found = {}
    for strongs, _work, gloss, _method in sorted(rows, key=lambda r: (r[3] != 'same' and r[0][1:] not in OTHER_ENTRY, r[1] != 'middle-liddell')):
        found.setdefault(strongs[1:], gloss)
    return found


def _everyday():
    """{'4151': 'spirit'}: the meaning on the word's Septuagint entry, in the traditional English people search with."""
    rows = execute_query("SELECT es.strongs, e.gloss FROM library.entry_strongs es JOIN library.entry e ON e.id = es.entry_id "
                         "WHERE e.work = 'lxx-hebrew' AND coalesce(e.gloss, '') <> ''", fetch='all') or []
    return {strongs[1:]: gloss for strongs, gloss in rows}


_said = {'until': 0, 'table': None}


def _renderings():
    """{'5457': {'light': 60, 'the light': 9, ...}}: every gloss of each word in the RBT interlinear with its count, for the search."""
    if _said['table'] and time.time() < _said['until']:
        return _said['table']
    found = safe_cache_get(RENDERINGS_KEY)
    if not found:
        found = {}
        try:
            rows = execute_query("SELECT strongs, lower(english), count(*) FROM rbt_greek.strongs_greek WHERE coalesce(english, '') <> '' "
                                 'GROUP BY 1, 2', fetch='all') or []
        except Exception:                      # the search still has the commonest gloss and the dictionaries
            return {}
        for strongs, gloss, n in rows:
            number = re.sub(r'\D', '', strongs or '')
            if number:
                one = found.setdefault(str(int(number)), {})
                one[gloss] = one.get(gloss, 0) + n
        safe_cache_set(RENDERINGS_KEY, found, CACHE_SECONDS)
    _said.update(table=found, until=time.time() + 600)
    return found


# Verbs and an adjective our headword table files under another word, because Logeion does.
LEMMAS = {'2036': 'εἶπον', '2046': 'ἐρέω', '4116': 'πλατύς'}


def greek_words():
    """Every word of the Greek New Testament in alphabetical order:
    [{number, slug, lemma, key, xlit, gloss, liddell, count}]."""
    words = safe_cache_get(CACHE_KEY)
    if words is None:
        heads, counts = {**_table()[0], **LEMMAS}, strongs_counts('greek')
        glosses = _glosses()
        try:
            liddell = _dictionary_glosses()
        except Exception:                      # the library schema is not there yet
            liddell = {}
        try:
            everyday = _everyday()
        except Exception:
            everyday = {}
        words = [{'number': n, 'slug': f'g{n}', 'lemma': lemma, 'key': bare(lemma), 'xlit': transliterate(lemma),
                  'gloss': glosses.get(n, ''), 'liddell': liddell.get(n, ''), 'everyday': everyday.get(n, ''), 'count': counts[n]}
                 for n, lemma in heads.items() if counts.get(n)]
        words.sort(key=lambda w: (w['key'], int(w['number'])))
        safe_cache_set(CACHE_KEY, words, CACHE_SECONDS)
    return words


# The front page's shelf: (the work that must be loaded, the word whose page shows it well, heading line, title, text). {n} is how
# many New Testament words have it.
SHELF = (
    ('cards', '5590', 'Start here', 'The study card', 'The dictionaries in brief, each line naming its source: root, meanings, what the papyri show and how the RBT renders it. {n} words.'),
    ('uses', '3056', 'The word at work', 'Uses in Greek writers', 'Passages from Homer to the second century AD, in Greek with English, and when the word was common. {n} words.'),
    ('moulton-milligan', '932', 'Letters and receipts', 'Moulton & Milligan, 1914–29', 'What ordinary people meant by {n} New Testament words, from the papyri dug up in Egypt.'),
    ('sophocles', '4151', 'Later Greek', 'Sophocles’ Lexicon, 1870', 'How {n} words were used in Roman and Byzantine times, writer by writer with their dates.'),
    ('boisacq', '225', 'Where it comes from', 'Boisacq’s Etymology, 1916', 'The roots of {n} words in English, with his French a click away.'),
    ('leiden', '5485', 'From the Dutch', 'The Leiden dictionary', 'A present-day dictionary in short, clear senses with the Greek quoted: {n} words put into English, the Dutch a click away.'),
    ('dge', '26', 'From the Spanish', 'The DGE of Madrid', 'The fullest Greek dictionary of our time, still being written and so far open from Α to ἔξαυος: {n} words put into English, every passage cited, the Spanish a click away.'),
    ('lsj', '4982', 'The standard', 'Liddell–Scott–Jones', 'The great Greek dictionary laid out sense by sense for {n} words, with the shorter Liddell and Scott.'),
    ('lxx-hebrew', '5590', 'Greek to Hebrew', 'The Hebrew behind it', 'Which Hebrew words {n} Greek words translate in the Septuagint, each linked to the Hebrew lexicon.'),
    ('ammonius', '2962', 'Ancient dictionaries', 'Ammonius and the Suda', 'How the Greeks themselves explained the words: a handbook of near-synonyms, and a Byzantine dictionary.'),
)


def _shelf(stats):
    have = {s.get('key'): s['words'] for s in stats}
    cards = [{'href': f"{reverse('lexicon_greek_word', kwargs={'strongs': 'g' + number})}#{key}", 'kicker': kicker, 'title': title,
              'text': text.format(n=have[key])} for key, number, kicker, title, text in SHELF if have.get(key)]
    return cards and cards + [{'href': '/interlinear/', 'kicker': 'In the text', 'title': 'The New Testament interlinear',
                               'text': 'Any chapter word by word, with these dictionaries open beside the verse.'}]


def greek_index(request):
    every = greek_words()
    letter = bare((request.GET.get('letter') or '').strip()[:1])
    letter = letter if letter in LETTERS else ''
    words = [w for w in every if w['key'][:1] == letter] if letter else every
    counts = Counter(w['key'][:1] for w in every)
    paginator = Paginator(words, PAGE_SIZE)
    page = paginator.get_page(request.GET.get('page') or 1)
    if letter:
        title = f'Greek words beginning with {LETTERS[letter]} ({letter}) — New Testament Greek Lexicon | RBT'
        description = (f'{len(words):,} New Testament Greek words beginning with {LETTERS[letter]}: meanings, Liddell-Scott-Jones, '
                       'the Hebrew behind them in the Septuagint, and every verse.')
    else:
        title = 'New Testament Greek Lexicon: LSJ, Liddell & the Septuagint | RBT'
        description = (f'Every Greek word of the New Testament ({len(every):,}) with its Liddell-Scott-Jones entry laid out sense by '
                       'sense, the Hebrew word behind it in the Septuagint, how the RBT renders it, and every verse it is in.')
    if page.number > 1:
        title = title.replace(' | RBT', f', page {page.number} | RBT')
        description = f'Page {page.number} of {paginator.num_pages}. {description}'
    stats = greek_lexicon.stats()
    context = {
        'meta_title': title, 'meta_description': description, 'page': page,
        'page_numbers': paginator.get_elided_page_range(page.number, on_each_side=2, on_ends=1),
        'letters': [(c, LETTERS[c], counts[c]) for c in LETTERS if counts.get(c)],
        'active_letter': letter, 'letter_name': LETTERS.get(letter, ''),
        'total_words': f'{len(every):,}', 'shown_words': f'{len(words):,}', 'stats': [s for s in stats if s.get('key') in ('lsj', 'lxx-hebrew')], 'shelf': _shelf(stats),
    }
    params = [(k, v) for k, v in (('letter', letter), ('page', str(page.number))) if v and not (k == 'page' and v == '1')]
    if params:
        from urllib.parse import urlencode
        context['canonical_url'] = request.build_absolute_uri(request.path) + '?' + urlencode(params)
    return render(request, 'lexicon_greek_index.html', context)


# Words of the English Bibles that neither the RBT nor the dictionaries' short meanings use, and the Greek behind them.
TRADITIONAL = {
    'church': ('1577',), 'baptize': ('907',), 'devil': ('1228',), 'demon': ('1140', '1142'), 'jesus': ('2424',), 'saint': ('40',), 'saints': ('40',),
    'bishop': ('1985',), 'overseer': ('1985',), 'deacon': ('1249',), 'elder': ('4245',), 'resurrection': ('386',), 'cross': ('4716',),
    'world': ('2889', '165'), 'pastor': ('4166',), 'shepherd': ('4166',), 'miracle': ('1411', '4592'), 'parable': ('3850',), 'disciple': ('3101',),
    'sword': ('3162',), 'forgive': ('863',), 'forgiveness': ('859',), 'gentile': ('1484',), 'gentiles': ('1484',), 'ghost': ('4151',), 'comforter': ('3875',),
    'charity': ('26',), 'sanctify': ('37',), 'justify': ('1344',), 'fornication': ('4202',), 'propitiation': ('2435', '2434'), 'satan': ('4567',),
}
_LITTLE = re.compile(r'\[[^\]]*\]|\b(?:the|a|an|of|to|in|by|for|with|this|his)\b')


def _latin_key(text):
    decomposed = unicodedata.normalize('NFD', text or '')
    return re.sub(r'[^a-z]', '', ''.join(c for c in decomposed if not unicodedata.combining(c)).lower())


def search_words(query, limit=25):
    """Words matching a Strong's number, a Greek word (accents do not matter), a transliteration or an English meaning."""
    query = (query or '').strip()[:60]
    every = greek_words()
    m = re.fullmatch(r'[Gg]?0*(\d{1,4})', query)
    if m:
        return [w for w in every if w['number'] == m.group(1)][:limit]
    if re.search('[\u0370-\u03ff\u1f00-\u1fff]', query):
        key = re.sub('[^α-ω]', '', bare(query))
        ranked = [(0 if w['key'] == key else 1 if w['key'].startswith(key) else 2, -w['count'], w) for w in every if key and key in w['key']]
    else:
        latin, term = _latin_key(query), re.escape(query.lower())
        if len(query) < 2 or not latin:
            return []
        ranked, said, whole = [], _renderings(), re.compile(rf'\b{term}\b')
        known = TRADITIONAL.get(query.lower(), ())
        for w in every:
            xlit, own = _latin_key(w['xlit']), said.get(w['number']) or {w['gloss'].lower(): w['count']}
            # how often the RBT says it with this word; a gloss of many words ("was bringing to light") counts for less
            times = sum(n / max(1, len(_LITTLE.sub('', g).split()) - len(term.split()) + 1) for g, n in own.items() if whole.search(g))
            # and the dictionary's own senses, the first before the second: the RBT has φῶς as 'daylight', Liddell and Scott as 'light'
            # The everyday meaning speaks only where another source agrees: it was drawn from the Hebrew, which gives ἐμός 'word'.
            agreed = times or whole.search(w['liddell'].lower())
            for meaning in (w['liddell'], w.get('everyday', '') if agreed else ''):
                senses = [_LITTLE.sub('', x).strip() for x in re.split('[,;]', meaning.lower())]
                if query.lower() in senses:
                    times += w['count'] / (senses.index(query.lower()) + 1)
            rank = (0 if xlit == latin else 1 if times else 2 if xlit.startswith(latin) else
                    3 if whole.search(w['liddell'].lower()) else None)
            if w['number'] in known:
                rank = -1
            if rank is not None:
                ranked.append((rank, -(times or w['count']), w))
    ranked.sort(key=lambda r: r[:2])
    return [w for _, _, w in ranked[:limit]]


def search_results(words):
    return [{'url': reverse('lexicon_greek_word', kwargs={'strongs': w['slug']}), 'number': w['number'], 'lemma': w['lemma'],
             'xlit': w['xlit'], 'gloss': w['gloss'], 'liddell': w['liddell']} for w in words]


def greek_search(request):
    return JsonResponse({'results': search_results(search_words(request.GET.get('term')))})


def greek_word(request, strongs):
    number = greek_lexicon.number_of(strongs)
    every = greek_words()
    pos = next((i for i, w in enumerate(every) if w['number'] == number), None) if number else None
    if pos is None:
        raise Http404('No such word in the New Testament')
    word = every[pos]
    if strongs != word['slug']:
        return HttpResponsePermanentRedirect(reverse('lexicon_greek_word', kwargs={'strongs': word['slug']}))
    from search.verse_study import renderings
    from .bridge import hebrew_for
    works = greek_lexicon.entries(number)
    verses, books, shown = strongs_verses(number, 'greek'), [], 0
    for v in verses[:VERSES_SHOWN]:
        name = convert_book_name(v['book']) or v['book']
        if not books or books[-1]['book'] != name:
            books.append({'book': name, 'verses': []})
        books[-1]['verses'].append({'ref': f"{v['chapter']}:{v['verse']}", 'gloss': '; '.join(v['glosses']),
                                    'url': _get_verse_url('en', name, v['chapter'], v['verse'])})
        shown += 1
    meaning = word['liddell'] or word['gloss']
    names = ', '.join(dict.fromkeys(w['title'].split(',')[0] for w in works if w['key'] not in ('cards', 'uses', 'lxx-hebrew')))
    url = request.build_absolute_uri(request.path)
    index_url = request.build_absolute_uri(reverse('lexicon_greek_index'))
    import json
    schema = [
        {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Greek Lexicon', 'item': index_url},
            {'@type': 'ListItem', 'position': 2, 'name': f"{word['lemma']} (G{number})", 'item': url}]},
        {'@context': 'https://schema.org', '@type': 'DefinedTerm', 'name': word['lemma'], 'termCode': f'G{number}',
         'description': meaning[:300], 'url': url, 'inDefinedTermSet': {
             '@type': 'DefinedTermSet', 'name': 'New Testament Greek Lexicon — Real Bible Translation Project', 'url': index_url}},
    ]
    return render(request, 'lexicon_greek_word.html', {
        'word': word, 'works': works, 'rbt': renderings([number], 'greek').get(number) or {},
        'hebrew': hebrew_for(number), 'books': books, 'verse_count': f'{len(verses):,}', 'verses_shown': shown if shown < len(verses) else 0, 'count': f"{word['count']:,}",
        'prev_word': every[pos - 1] if pos else None, 'next_word': every[pos + 1] if pos + 1 < len(every) else None,
        'letter': word['key'][:1], 'letter_name': LETTERS.get(word['key'][:1], ''),
        'meta_title': f"{word['lemma']} ({word['xlit']}, G{number}) — Meaning in Greek | New Testament Lexicon | RBT",
        'meta_description': (f"{word['lemma']} (Strong's G{number})" + (f': {meaning[:110].rstrip(" .;,")}' if meaning else '') + '. '
                             + (f'Entries from {names}, ' if names else '') + f"and all {word['count']:,} New Testament uses.").strip(),
        'jsonld_schemas': json.dumps(schema, ensure_ascii=False).replace('<', '\\u003c'),
    })
