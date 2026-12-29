"""The introductions of two medieval dictionaries in the etymology library, in English beside the Hebrew: Menahem ben
Saruq's to his Mahberet (Córdoba, c. 950) and David Kimhi's to his Book of Roots (Provence, c. 1210).

Loaded by `manage.py import_library_introductions <json>`, from reports/tier2-2026-12-21/intro_export.py.

Table: library.page (search/library.py SCHEMA_SQL), one row per work: seq 1, label 'introduction', chunks = {sections:
[{id, title, h?: the Hebrew of the heading, items: [...]}]}. The items are those of search/menahem.py: a remark {e, h}
or a quotation {q, b, r, s, t: its English}.

Pages: /library/menahem/introduction/ and /library/radak/introduction/.
"""
import re

from search import menahem, radak
from search.db_utils import execute_query

LABEL = 'introduction'
WORKS = {
    'menahem': {
        'book': 'Menahem’s Mahberet', 'title': 'Menahem’s introduction', 'author': 'Menahem ben Saruq · Córdoba, c. 950',
        'module': menahem, 'source': 'https://www.sefaria.org/Machberet_Menachem%2C_Introduction',
        'lede': 'Before the dictionary, Menahem sets out how Hebrew words are built: eleven letters that are only root, '
                'eleven that also serve, and what each of the serving letters does. It is one of the oldest accounts of '
                'Hebrew grammar written in Hebrew.',
        'note': 'Section titles without Hebrew are ours. “The Torah” in Menahem is the whole Hebrew Bible. The English under a quotation '
                'was made for this page; the RBT’s own rendering stands at the verse. Where the 1854 edition cites the '
                'wrong verse, the link goes to the right one.',
        'meta_title': 'Menahem ben Saruq’s introduction to the Mahberet, in English',
        'meta_description': 'Menahem ben Saruq (Córdoba, c. 950) on how Hebrew words are built: root letters and serving letters, '
                            'hard and soft sounds, and words that look alike. His introduction in English beside the Hebrew.'},
    'radak': {
        'book': 'Radak’s Book of Roots', 'title': 'Radak’s introduction', 'author': 'David Kimhi (Radak) · Provence, c. 1210',
        'module': radak, 'source': 'https://www.sefaria.org/Sefer_HaShorashim%2C_Introduction',
        'lede': 'David Kimhi on why he explains hard words from Aramaic, Greek and Arabic, which manuscripts he trusts for '
                'the vowels, and what he asks of everyone who copies his book.',
        'note': '', 'meta_title': 'Radak’s introduction to the Sefer HaShorashim, in English',
        'meta_description': 'David Kimhi (Radak) introduces his Book of Roots (Provence, c. 1210): learning Hebrew words from other '
                            'languages, the exact manuscripts of Spain, and an oath for copyists. In English beside the Hebrew.'},
}


def href(work):
    return f'/library/{work}/{LABEL}/'


def english_html(text):
    """The English with Hebrew marked, *titles* in italics, references linked and {a translator's note} set apart."""
    from search.commentators import english_html as base
    return re.sub(r'\{([^}]*)\}', r'<span class="mn-note" title="Translator’s note">(\1)</span>', base(text))


def page(work):
    """One introduction for the template, or None when it is not loaded."""
    from search.db_utils import safe_cache_get, safe_cache_set
    if work not in WORKS:
        return None
    info = WORKS[work]
    key = info['module'].CACHE_PREFIX + LABEL
    sections = safe_cache_get(key)
    if sections is None:
        try:
            row = execute_query('SELECT chunks FROM library.page WHERE work = %s AND label = %s', (work, LABEL), fetch='one')
        except Exception:
            return None
        stored = menahem._raw(row[0])['sections'] if row else []
        sections = []
        for s in stored:
            items = [{**it, 'html': english_html(it['e'])} if it.get('e') else it for it in s['items']]
            sections.append({'id': s['id'], 'title': s['title'], 'hebrew': s.get('h', ''),
                             'senses': menahem.build([{'items': items}], {})})
        safe_cache_set(key, sections, menahem.DAY if sections else 60)
    if not sections:
        return None
    return {**{k: v for k, v in info.items() if k != 'module'}, 'work': work, 'href': href(work), 'index': f'/library/{work}/',
            'credit': info['module'].CREDIT_HTML, 'sections': sections}


def hrefs(work):
    """For the sitemap: the page when it is loaded."""
    return [href(work)] if page(work) else []
