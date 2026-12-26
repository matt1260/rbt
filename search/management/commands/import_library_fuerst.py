"""Load Fürst's Hebrew & Chaldee Lexicon (1867) into the `library` schema (search/fuerst.py).

    manage.py import_library_fuerst reports/fuerst-2026-12-22/build/fuerst_export.json [--dry-run]

Creates the schema if it is missing (new tables only), renders every article and page, and replaces Fürst's rows in one
transaction, so a rerun is safe.
"""
import collections
import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import fuerst as fu
from search import library as lib

LANG = {'hebrew': 'heb', 'aramaic': 'arc'}


def article_links(entries):
    """{(pointed headword, Roman numeral or None): href}: a numbered article under its number, and a spelling that
    has only one real article without one."""
    by = collections.defaultdict(list)
    for e in entries:
        if not e.get('see'):
            by[fu.head_key(e['headword'])].append(e)
    heads = {}
    for key, group in by.items():
        for e in group:
            if e.get('homonym'):
                heads.setdefault((key, lib.ROMAN_TEXT.get(e['homonym'])), fu.page_href(e['pages'][0], e['source_id']))
        if len(group) == 1:
            heads[(key, None)] = fu.page_href(group[0]['pages'][0], group[0]['source_id'])
    return heads


def form_keys(forms):
    """The consonants of an appendix heading, one word per form, and without a leading waw ("וַ־תֵּרֶב": ותרב תרב)."""
    keys = []
    for form in forms:
        keys.append(lib.consonants(form))
        parts = form.strip('\u05be').split('\u05be')
        if len(parts) > 1 and len(lib.consonants(parts[0])) == 1:
            keys.append(lib.consonants(''.join(parts[1:])))
    return ' '.join(dict.fromkeys(filter(None, keys)))


class Command(BaseCommand):
    help = 'Import Fürst (fuerst_export.json from reports/fuerst-2026-12-22/export.py) into library.entry and library.page'

    def add_arguments(self, parser):
        parser.add_argument('path')
        parser.add_argument('--dry-run', action='store_true', help='render and insert, then roll back')

    def exists(self):
        """exists(book, chapter, verse): whether the reader has the verse (the OT as old_testament.hebrewdata numbers it)."""
        from search.chapter_verses import chapter_verse_numbers
        from search.db_utils import execute_query
        from translate.translator import book_abbreviations
        last = {(b, int(c)): int(v) for b, c, v in execute_query(
            """SELECT split_part(ref, '.', 1), split_part(ref, '.', 2), max(split_part(split_part(ref, '.', 3), '-', 1)::int)
                 FROM old_testament.hebrewdata WHERE ref ~ '^[^.]+[.][0-9]+[.][0-9]+-' GROUP BY 1, 2""", (), fetch='all') or []}
        nt = {}

        def exists(book, chapter, verse):
            code = {'Joel': 'Joe', 'Nahum': 'Nah'}.get(book) or book_abbreviations.get(book) or book   # hebrewdata's own codes
            if (code, chapter) in last:
                return 1 <= verse <= last[(code, chapter)]
            if (code, 1) in last:
                return False
            if (book, chapter) not in nt:
                nt[(book, chapter)] = {int(v) for v in chapter_verse_numbers(book, chapter)}
            return verse in nt[(book, chapter)]
        return exists

    def handle(self, path, dry_run=False, **opts):
        try:
            data = json.load(open(path, encoding='utf-8'))
            entries, pages = data['entries'], data['pages']
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        t0 = time.time()
        render = fu.Renderer(article_links(entries), self.exists())
        by_id = {e['source_id']: e for e in entries}
        glosses = lib.strongs_glosses()
        rows, links = [], []
        for e in entries:
            label = e['pages'][0]
            rows.append((fu.WORK, e['source_id'], e['headword'], lib.base_key(e['headword']) or e['headword'],
                         lib.consonants(e['headword']), e.get('homonym'), LANG[e['section']], fu.gloss(e['text']) or None,
                         fu.scan_url(label), e['section'], label,
                         render.html(e['text'], fu.page_href(label, e['source_id'])) or None,
                         json.dumps({k: e.get(k) for k in ('text', 'pages', 'see', 'old')}, ensure_ascii=False)))
            links += [(sn, e['source_id'], m) for sn, m in e.get('strongs') or []]
        page_rows, state = [], {}
        for p in pages:
            chunks, heads = [], []
            for ch in p['chunks']:
                e = by_id[ch['entry']]
                href = fu.page_href(e['pages'][0], e['source_id'])
                if not ch['continued']:
                    state = {}
                    heads.append(e['headword'])
                chunks.append({
                    'id': e['source_id'] + ('-c' if ch['continued'] else ''), 'headword': e['headword'],
                    'homonym': lib.ROMAN_TEXT.get(e['homonym']) if e.get('homonym') else None,
                    'continued': ch['continued'], 'from': href if ch['continued'] else '', 'from_label': e['pages'][0],
                    'section': e['section'], 'html': render.html(ch['text'], href, state),
                    'strongs': [] if ch['continued'] else [{'n': int(sn[1:]), 'g': glosses.get(str(int(sn[1:])), '')}
                                                           for sn, m in e.get('strongs') or [] if m != 'inside']})
            n = int(p['printed'])
            page_rows.append((fu.WORK, n, p['printed'], n + fu.FIRST_SCAN - 1, 'lexicon', None, heads[0] if heads else None,
                              heads[-1] if heads else None, fu.scan_url(n), json.dumps(chunks, ensure_ascii=False), '[]'))
        forms = 0
        for p in data.get('appendix') or []:
            chunks, heads, label = [], [], p['printed']
            for it in p['items']:
                if 'letter' in it:
                    chunks.append({'letter': it['letter']})
                elif 'intro' in it:
                    chunks.append({'title': it['title'], 'html': render.html(it['intro'])})
                else:
                    start = str(int(it['id'][1:5]))
                    href = fu.page_href(start, it['id'])
                    if not it['continued']:
                        state = {}
                        heads.append(it['head'])
                        full = it['text']                        # its end stands first on the next page
                        for q in data['appendix']:
                            full += ''.join(' ' + x['text'] for x in q['items'] if x.get('id') == it['id'] and x['continued'])
                        rows.append((fu.WORK, it['id'], it['head'], '', form_keys(it['forms']), None, 'heb', None, fu.scan_url(label),
                                     'appendix', label, render.appendix_html(full, href),
                                     json.dumps({'text': full, 'pages': [label]}, ensure_ascii=False)))
                        forms += 1
                    chunks.append({'id': it['id'] + ('-c' if it['continued'] else ''), 'headword': it['head'], 'homonym': None,
                                   'continued': it['continued'], 'from': href if it['continued'] else '', 'from_label': start,
                                   'section': 'appendix', 'html': render.appendix_html(it['text'], href, state), 'strongs': []})
            n = int(label)
            page_rows.append((fu.WORK, n, label, n + fu.FIRST_SCAN - 1, 'appendix', fu.APPENDIX, heads[0], heads[-1],
                              fu.scan_url(n), json.dumps(chunks, ensure_ascii=False), '[]'))
        self.stdout.write(f'appendix: {forms} forms')
        self.stdout.write(f'rendered {len(rows)} entries, {len(links)} links, {len(page_rows)} pages in {time.time() - t0:.1f}s')

        from psycopg2.extras import execute_values
        with transaction.atomic():
            with connection.cursor() as c:
                lib.ensure_schema(c)
                c.execute("""INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                             VALUES (%s, %s, %s, %s, %s, %s, %s)
                             ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author,
                                 year = EXCLUDED.year, licence = EXCLUDED.licence, credit_html = EXCLUDED.credit_html,
                                 source_url = EXCLUDED.source_url, imported_at = now()""",
                          (fu.WORK, fu.TITLE, 'Julius Fürst, tr. Samuel Davidson', '1867', 'public domain', fu.CREDIT_HTML,
                           'https://read.realbible.tech/library/fuerst/'))
                c.execute('DELETE FROM library.entry WHERE work = %s', (fu.WORK,))
                raw = c.cursor if hasattr(c, 'cursor') else c
                execute_values(raw, """INSERT INTO library.entry (work, source_id, headword, base, cons_key, homonym, lang_code,
                    gloss, source_link, section, page, body_html, raw) VALUES %s""", rows, page_size=1000)
                c.execute('SELECT source_id, id FROM library.entry WHERE work = %s', (fu.WORK,))
                ids = dict(c.fetchall())
                execute_values(raw, 'INSERT INTO library.entry_strongs (strongs, entry_id, method) VALUES %s '
                                    'ON CONFLICT DO NOTHING', [(sn, ids[sid], m) for sn, sid, m in links], page_size=2000)
                c.execute('DELETE FROM library.page WHERE work = %s', (fu.WORK,))
                execute_values(raw, """INSERT INTO library.page (work, seq, label, image, section, running_head, first_head,
                    last_head, scan_url, chunks, uncertain) VALUES %s""", page_rows, page_size=200)
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
                return
        from django.core.cache import cache
        cache.delete_many([fu.CACHE_PREFIX + k for k in ('pages', 'letters', 'stats')])
        self.stdout.write(f'done in {time.time() - t0:.1f}s')
