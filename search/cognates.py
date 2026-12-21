"""The cognates of a Hebrew word, gathered from the lexicons the site already has: one row per language,
each form marked with the lexicons that cite it.

- BDB (old_testament.bdb_lexicon): a "Cognates" list, one language per item: Arabic <form> <gloss>.
- Gesenius-Buhl in English (search/library.py lexicon_buhl): the etymology at the head of the entry,
  "Aramaic ברא, ܒܪܐ; Arabic بَرَأَ, (South Arabic ברא to build ...)".

Every Arabic form is checked against Lane's lexicon (search/lane.py): found, it links to Lane's root;
not found, it is marked so. Built on request and cached a day; nothing is stored.
"""
import html as htmllib
import re
import unicodedata

from search.db_utils import execute_query

CACHE_PREFIX = 'library_cognates_v1_'

# The language names as BDB and the English Buhl write them -> (name shown, order)
LANGS = [
    (r'South Arabic|Sabean|Sabaean|Minaean|Mehri|So[ḳk]otri', 'South Arabian', 2),
    (r'Arabic', 'Arabic', 1),
    (r'Jewish Aramaic|Targum(?:ic)?|Biblical Aramaic|Old Aramaic|Aramaic|Chaldee|Mandaic|Mandean|Nabataean|'
     r'Nabatean|Palmyrene|Samaritan', 'Aramaic', 3),
    (r'Syriac', 'Syriac', 4),
    (r'Ethiopic|Ge[ʿ\']?ez|Tigre|Amharic', 'Ethiopic', 5),
    (r'Assyrian(?: \(Akkadian\))?|Akkadian|Babylonian', 'Akkadian', 6),
    (r'Ugaritic', 'Ugaritic', 7),
    (r'Phoenician|Punic|Moabite|Edomite', 'Phoenician', 8),
    (r'(?:Late|New|Post-?biblical|Mishnaic|Neo-)\s?Hebrew', 'Later Hebrew', 9),
    (r'Coptic|Egyptian', 'Egyptian', 10),
]
_LANG_RX = re.compile(r'\b(' + '|'.join(p for p, _, _ in LANGS) + r')\b')
_MARKS = re.compile('[\u0591-\u05C7\u064B-\u065F\u0670\u0730-\u074A]')


def lang_of(name):
    for pattern, shown, order in LANGS:
        if re.fullmatch(pattern, name.strip()):
            return shown, order
    return None, 99


def _key(text):
    return _MARKS.sub('', unicodedata.normalize('NFD', text or '')).strip().lower()


def _script(text):
    for ch in text:
        if '\u0600' <= ch <= '\u06FF':
            return 'ar'
        if '\u0700' <= ch <= '\u074F':
            return 'syc'
        if '\u0590' <= ch <= '\u05FF':
            return 'he'
        if '\u1200' <= ch <= '\u137F':
            return 'gez'
    return 'latn'


def _clean_gloss(text):
    g = re.sub(r'\s+', ' ', text or '').strip(' ,;:.(')
    g = re.split(r'[;(]|\bcf\.|\bsee\b|\bcompare\b', g)[0].strip(' ,.')
    if g.startswith('[') or re.search(r'\d|\?|\b[A-Z][a-z]{1,6}\.', g):     # a citation or a query, not a gloss
        return ''
    return g if 1 < len(g) <= 60 and not _LANG_RX.search(g) else ''


def bdb_cognates(number):
    """[(language, form, gloss)] from BDB's Cognates list for a Strong's number."""
    from bs4 import BeautifulSoup
    row = execute_query('SELECT bdb_html FROM old_testament.bdb_lexicon WHERE strongs_num = %s', (int(number),),
                        fetch='one')
    if not row or not row[0] or 'class="cognates"' not in row[0]:
        return []
    out = []
    soup = BeautifulSoup(row[0], 'html.parser')
    for box in soup.select('div.cognates'):
        for li in box.find_all('li'):
            lead = ''.join(t for t in li.find_all(string=True, recursive=False)[:1]).strip()
            lang, _ = lang_of(lead.split('(')[0].strip()) if lead else (None, 0)
            if not lang:
                continue
            gloss = _clean_gloss(' '.join(e.get_text(' ') for e in li.find_all('em')[:1]))
            for span in li.find_all('span'):
                cls = ' '.join(span.get('class') or [])
                if not re.search(r'script-text|hebrew|translit', cls):
                    continue
                before = span.previous_sibling
                if isinstance(before, str) and re.search(r'\b(?:synonym|compare|see|cf\.?|Hebrew)\s*$', before.strip()):
                    continue                     # "synonym בנה": a Hebrew word named beside the cognate
                form = span.get_text().strip()
                if form:
                    out.append((lang, form, gloss))
    return out


def _preamble(body):
    """The etymology at the head of a Buhl entry: up to the first sense, stem or line break."""
    cut = len(body)
    for m in re.finditer(r'<br>|—\s*1\.|\b1\.\s|\bQal\b|\bNiphal\b|\bPiel\b|\bHiphil\b', body):
        cut = m.start()
        break
    return body[:cut]


_LANG_NAMES = '|'.join(p for p, _, _ in LANGS)
_TOKEN = re.compile(r'(?P<lang>\b(?:' + _LANG_NAMES + r')\b)'
                    r'|<span lang="(?:he|ar|syc|arc|gez)"[^>]*>(?P<form>.*?)</span>'
                    r'|<i>(?P<tr>[^<]{2,30})</i>', re.S)


def buhl_cognates(entries):
    """[(language, form, gloss)] from the head of Buhl's English entries (lexicon_buhl()['entries']).
    A language's forms run from its name to the next ; or ) or language."""
    out = []
    for e in entries or []:
        # a short note in brackets with no form in it, "Arabic (Aramaic loanword) بَرَأَ", is not a language switch
        pre = re.sub(r'\s?\([^()<>]{0,40}\)', '', _preamble(e.get('body') or ''))
        lang, pos = None, 0
        for m in _TOKEN.finditer(pre):
            between = re.sub(r'<[^>]+>', '', pre[pos:m.start()])
            pos = m.end()
            if m.group('lang'):
                lang = lang_of(m.group('lang'))[0]
                continue
            if re.search(r'[;)]', between) or re.search(r'\b(?:cf|see|under|from|beside|read)\b', between):
                lang = None
            if not lang:
                continue
            form = htmllib.unescape(re.sub(r'<[^>]+>', '', m.group('form') or m.group('tr') or '')).strip()
            if not form:
                continue
            rest = re.sub(r'<[^>]+>', '', pre[pos:pos + 160])
            gloss = _clean_gloss(re.split(r'[,;)]', rest, maxsplit=1)[0]) if rest[:1] == ' ' else ''
            out.append((lang, form, gloss))
    return out


def cognates(strong_number):
    """{'rows': [{'lang', 'forms': [{'form', 'script', 'gloss', 'sources', 'lane'}]}]} for a Strong's number,
    or None. 'lane' is {'href', 'root', 'page'} when Lane has an Arabic form, False when he does not."""
    from search.db_utils import safe_cache_get, safe_cache_set
    m = re.search(r'\d+', str(strong_number or ''))
    if not m:
        return None
    number = str(int(m.group()))
    key = CACHE_PREFIX + number
    hit = safe_cache_get(key)
    if hit is not None:
        return hit or None
    try:
        from search.library import lexicon_buhl
        found = [('BDB', *c) for c in bdb_cognates(number)]
        buhl = lexicon_buhl('H' + number)
        found += [('Buhl', *c) for c in buhl_cognates((buhl or {}).get('entries'))]
    except Exception:
        return None
    rows = {}
    split = []
    for source, lang, form, gloss in found:          # 'أَبَهَات، آبَاء': two forms
        split += [(source, lang, part.strip(), gloss) for part in re.split(r'[،,]', form) if part.strip()]
    for source, lang, form, gloss in split:
        if _script(form) == 'syc':                     # "Aramaic ברא, ܒܪܐ": the Syriac-script form is Syriac
            lang = 'Syriac'
        forms = rows.setdefault(lang, {})
        k = _key(form)
        if not k:
            continue
        f = forms.setdefault(k, {'form': form, 'script': _script(form), 'gloss': '', 'sources': []})
        if source not in f['sources']:
            f['sources'].append(source)
        if gloss and not f['gloss']:
            f['gloss'] = gloss
    arabic = [f['form'] for f in rows.get('Arabic', {}).values() if f['script'] == 'ar']
    if arabic:
        try:
            from search import lane
            hits = lane.lookup(arabic)
        except Exception:
            hits = {}
        for f in rows['Arabic'].values():
            if f['script'] != 'ar':
                continue
            h = hits.get(f['form'])
            f['lane'] = ({'href': lane.root_href(h['root']), 'root': h['root'], 'page': h['page']} if h else False)
    order = {shown: o for _, shown, o in LANGS}
    result = {'rows': [{'lang': lang, 'forms': list(forms.values())}
                       for lang, forms in sorted(rows.items(), key=lambda kv: order.get(kv[0], 99)) if forms]}
    result = result if result['rows'] else {}
    safe_cache_set(key, result, 60 * 60 * 24)
    return result or None
