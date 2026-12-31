"""
Strong's number, parsing and gloss for the Westcott-Hort words the NT interlinear does not have
(search/greek_variants.py: ἕλιγμα in John 19:39, where the interlinear's Nestle 1904 has μίγμα).

A word gets, in order of preference:
  1. the interlinear's own entry for the same form (and Strong's number, when TAGNT gives one),
     so it carries the RBT's gloss and BibleHub's parsing like its neighbours; where the form
     has entries with different parsings, the one parsed as TAGNT parses the word in this verse;
  2. otherwise STEPBible's TAGNT, which tags every word of every edition and names the editions
     that have it ("ἕλιγμα (O=heligma) a wrapping - G9993=N-ASN in: WH"). Its parsing codes
     (Robinson: V-2AAI-3S, T-NSM) are turned into the interlinear's (V-AIA-3S, Art-NMS) with a
     table learnt from the words both share; the gloss of a replaced word with the same Strong's
     number and parsing is kept (Ἄχαζ / Ἄχας), else TAGNT's gloss is used.

TAGNT ("Translators Amalgamated Greek NT", STEPBible.org, CC BY 4.0) is only read when the
variant table is built:
  https://github.com/STEPBible/STEPBible-Data/tree/master/Translators%20Amalgamated%20OT%2BNT
"""
import re
import unicodedata
from collections import Counter, defaultdict

from search.greek_variants import _key, _spelling, _strip_punct

TAGNT_ATTRIBUTION = 'STEPBible TAGNT (CC BY 4.0)'

TAGNT_BOOKS = {
    'Mat': 'Mat', 'Mrk': 'Mar', 'Luk': 'Luk', 'Jhn': 'Joh', 'Act': 'Act', 'Rom': 'Rom',
    '1Co': '1Co', '2Co': '2Co', 'Gal': 'Gal', 'Eph': 'Eph', 'Php': 'Php', 'Col': 'Col',
    '1Th': '1Th', '2Th': '2Th', '1Ti': '1Ti', '2Ti': '2Ti', 'Tit': 'Tit', 'Phm': 'Phm',
    'Heb': 'Heb', 'Jas': 'Jam', '1Pe': '1Pe', '2Pe': '2Pe', '1Jn': '1Jo', '2Jn': '2Jo',
    '3Jn': '3Jo', 'Jud': 'Jud', 'Rev': 'Rev',
}
_REF = re.compile(r'^(\w{3})\.(\d+)\.(\d+)(?:\[(\d+)\.(\d+)\])?#\d+=')
_WORD = re.compile(r'^(?P<greek>.+?)\s*\((?:\w=)?(?P<translit>[^)]*)\)\s*$')
_ALTERNATE = re.compile(
    r'^\s*(?P<greek>.+?) \((?:\w=)?(?P<translit>[^)]*)\) (?P<gloss>.*?) - '
    r'(?P<strongs>G\d+\w*)=(?P<morph>\S+) in: (?P<editions>.+?)\s*$')


def _editions(field):
    """'NA28+TR«3+Byz»2' -> {'NA28', 'TR', 'Byz'}"""
    return {re.sub(r'[«»]\d+$', '', e.strip()) for e in field.split('+') if e.strip()}


def _strongs(tag):
    """'G0846' -> '846', 'G4413H' -> '4413', 'G9993' -> '9993'"""
    m = re.match(r'G0*(\d+)', tag or '')
    return m.group(1) if m else ''


def parse_tagnt(lines):
    """
    TAGNT lines -> {'Joh.19.39': [word, ...]}, each word a dict: greek, translit, gloss, strongs,
    morph (TAGNT's), wh (Westcott-Hort has it), main (the line's own word, not an alternate),
    editions (the set of editions that have it: {'NA27', 'SBL', 'TR', ...}).
    A verse numbered differently in other Bibles ('Act.2.11[2.10]') is filed under both.
    """
    verses = defaultdict(list)
    for line in lines:
        m = _REF.match(line)
        if not m:
            continue
        cols = line.rstrip('\n').split('\t')
        if len(cols) < 6:
            continue
        book = TAGNT_BOOKS.get(m.group(1))
        if not book:
            continue
        refs = [f'{book}.{int(m.group(2))}.{int(m.group(3))}']
        if m.group(4):
            refs.append(f'{book}.{int(m.group(4))}.{int(m.group(5))}')
        found = []
        word = _WORD.match(cols[1])
        if word and '=' in cols[3]:
            strongs, morph = cols[3].split('=', 1)
            found.append({
                'greek': _strip_punct(word.group('greek')), 'translit': word.group('translit'),
                'gloss': cols[2], 'strongs': _strongs(strongs), 'morph': morph.strip(),
                'wh': 'WH' in _editions(cols[5]), 'main': True, 'editions': _editions(cols[5]),
            })
        for alternate in (cols[6].split('¦') if len(cols) > 6 else []):
            alt = _ALTERNATE.match(alternate)
            if alt:
                found.append({
                    'greek': _strip_punct(alt.group('greek')), 'translit': alt.group('translit'),
                    'gloss': alt.group('gloss'), 'strongs': _strongs(alt.group('strongs')),
                    'morph': alt.group('morph'), 'wh': 'WH' in _editions(alt.group('editions')),
                    'editions': _editions(alt.group('editions')),
                    'main': False,
                })
        for ref in refs:
            verses[ref].extend(found)
    return verses


def _form(word):
    return unicodedata.normalize('NFC', _strip_punct(word or '')).strip()


_LETTERS = {'α': 'a', 'β': 'b', 'γ': 'g', 'δ': 'd', 'ε': 'e', 'ζ': 'z', 'η': 'ē', 'θ': 'th',
            'ι': 'i', 'κ': 'k', 'λ': 'l', 'μ': 'm', 'ν': 'n', 'ξ': 'x', 'ο': 'o', 'π': 'p',
            'ρ': 'r', 'σ': 's', 'ς': 's', 'τ': 't', 'υ': 'y', 'φ': 'ph', 'χ': 'ch', 'ψ': 'ps',
            'ω': 'ō'}


def transliterate(greek):
    """The interlinear's transliteration (BibleHub's): Ἄχας -> Achas, ἁλεεῖς -> haleeis,
    υἱός -> huios, ἀγγέλλω -> angellō, ῥῆμα -> rhēma."""
    letters = unicodedata.normalize('NFD', greek or '')
    rough = '̔' in letters[:4]
    base = ''.join(c for c in letters if not unicodedata.combining(c))
    capital = base[:1].isupper()
    base = base.lower()
    out = []
    for i, c in enumerate(base):
        prev, nxt = base[i - 1] if i else '', base[i + 1] if i + 1 < len(base) else ''
        if c == 'γ' and nxt and nxt in 'γκξχ':
            out.append('n')
        elif c == 'υ' and ((prev and prev in 'αεηο') or nxt == 'ι'):
            out.append('u')
        elif c == 'ρ' and (i == 0 or prev == 'ρ'):
            out.append('rh')
        else:
            out.append(_LETTERS.get(c, c))
    text = ''.join(out)
    if rough and text[:1] != 'r':
        text = 'h' + text
    return text[:1].upper() + text[1:] if capital else text


def _clean_gloss(gloss, greek):
    gloss = re.sub(r'[<>\[\]¶]', '', gloss or '').strip()
    gloss = re.sub(r'[\s.,;:·?!]+$', '', gloss)
    if gloss and greek and not greek[0].isupper():
        gloss = gloss[0].lower() + gloss[1:]
    return gloss


class WhTagger:
    """
    interlinear_rows: every interlinear word as (verse ref 'Joh.19.39', strongs, translit, lemma,
    english, morph, morph_desc); tagnt: parse_tagnt's result.
    """

    def __init__(self, interlinear_rows, tagnt):
        self.tagnt = tagnt
        self.by_form = defaultdict(Counter)       # 'ἕλιγμα' -> Counter of row tuples
        self.by_fold = defaultdict(Counter)       # folded spelling -> Counter of row tuples
        by_verse = defaultdict(list)
        for ref, strongs, translit, lemma, english, morph, desc in interlinear_rows:
            form = _form(lemma)
            if not form:
                continue
            row = (str(strongs or ''), translit or '', lemma, english or '', morph or '', desc or '')
            self.by_form[form.lower()][row] += 1
            self.by_fold[_spelling(_key(form))][row] += 1
            by_verse[ref].append((_key(form), row))
        # TAGNT's Strong's numbers (it extends them: οἶδα G6063, where the interlinear has 1492)
        # and parsing codes -> the interlinear's, learnt from the words both have in a verse
        strongs_votes = defaultdict(Counter)
        morph_votes = defaultdict(Counter)
        for ref, words in tagnt.items():
            ours = defaultdict(list)
            for key, row in by_verse.get(ref, []):
                ours[key].append(row)
            for word in words:
                if word['main']:
                    for row in ours.get(_key(word['greek']), []):
                        strongs_votes[word['strongs']][row[0]] += 1
                        if row[0] == word['strongs']:
                            morph_votes[word['morph']][(row[4], row[5])] += 1
        self.strongs_map = {n: c.most_common(1)[0][0] for n, c in strongs_votes.items()}
        self.morph_map = {code: c.most_common(1)[0][0] for code, c in morph_votes.items()}

    def _tagnt_word(self, ref, greek):
        key = _key(greek)
        book, chapter, verse = ref.split('.')
        nearby = [ref] + [f'{book}.{chapter}.{int(verse) + d}' for d in (-1, 1)]
        for exact in (True, False):
            for r in nearby:
                for word in self.tagnt.get(r, []):
                    if not word['wh']:
                        continue
                    other = _key(word['greek'])
                    if other == key if exact else _spelling(other) == _spelling(key):
                        return word
        return None

    def tag(self, ref, greek, replaced=(), counterpart=None):
        """
        One Westcott-Hort word of verse ref -> {lemma, strongs, translit, english, morph,
        morph_desc, source}. replaced: the interlinear rows it stands for, each (strongs,
        translit, english, morph, morph_desc); counterpart: the one of them in its place when
        a reading replaces word for word (Ἄχαζ Ἄχαζ / Ἄχας Ἄχας). source is 'interlinear',
        'tagnt', 'counterpart' or 'none'.
        """
        form = _form(greek)
        tagnt = self._tagnt_word(ref, form)
        strongs = self.strongs_map.get(tagnt['strongs'], tagnt['strongs']) if tagnt else ''

        candidates = self.by_form.get(form.lower())
        if candidates:
            rows = [r for r, _n in candidates.most_common() if not strongs or r[0] == strongs]
            exact = [r for r in rows if _form(r[2]) == form]
            rows = exact or rows
            if tagnt and len({r[4] for r in rows}) > 1:
                # One spelling, two parsings (αἰτοῦσιν: "to those asking" in Mat 7:11, "they
                # are asking" in Luke 12:20): the row parsed as TAGNT parses this verse's word.
                morph = self.morph_map.get(tagnt['morph'], (tagnt['morph'], ''))[0]
                rows = [r for r in rows if r[4] == morph] or rows
            row = (rows or [None])[0]
            if row:
                return {'lemma': form, 'strongs': row[0], 'translit': row[1], 'english': row[3],
                        'morph': row[4], 'morph_desc': row[5], 'source': 'interlinear'}

        if tagnt:
            morph, desc = self.morph_map.get(tagnt['morph'], (tagnt['morph'], ''))
            english = _clean_gloss(tagnt['gloss'], form)
            for r_strongs, _t, r_english, r_morph, _d in replaced:
                if str(r_strongs) == strongs and r_morph == morph and r_english:
                    english = r_english                  # the same word spelt otherwise
                    break
            return {'lemma': form, 'strongs': strongs, 'translit': transliterate(form),
                    'english': english, 'morph': morph, 'morph_desc': desc, 'source': 'tagnt'}

        if counterpart:                                  # a spelling TAGNT does not list
            c_strongs, _t, c_english, c_morph, c_desc = counterpart
            return {'lemma': form, 'strongs': str(c_strongs or ''), 'translit': transliterate(form),
                    'english': c_english or '', 'morph': c_morph or '', 'morph_desc': c_desc or '',
                    'source': 'counterpart'}

        folded = self.by_fold.get(_spelling(_key(form)))
        if folded:
            row = folded.most_common(1)[0][0]
            return {'lemma': form, 'strongs': row[0], 'translit': transliterate(form),
                    'english': row[3], 'morph': row[4], 'morph_desc': row[5], 'source': 'interlinear'}
        return {'lemma': form, 'strongs': '', 'translit': transliterate(form), 'english': '',
                'morph': '', 'morph_desc': '', 'source': 'none'}
