"""Load Gesenius-Buhl (17th edition, 1915) into the `library` schema (search/library.py).

    manage.py import_library_buhl reports/library-plan-2026-12-15/buhl/buhl_export.json

The JSON comes from reports/library-plan-2026-12-15/buhl/match_buhl.py: every entry of the book as
read from the archive.org scan (German) and machine-translated (English), with its pages and its
Strong's links. This command creates the schema if it is missing (new tables and columns only),
then replaces every Gesenius-Buhl row in one transaction, so a rerun is safe. --dry-run renders
everything and rolls back.
"""
import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import library as lib

ITEM = 'hebrischesunda00geseuoft'
TITLE = 'Hebräisches und aramäisches Handwörterbuch über das Alte Testament'
CREDIT_HTML = (
    'Wilhelm Gesenius, <i>' + TITLE + '</i>, 17th edition by Frants Buhl (Leipzig: F. C. W. Vogel, 1915), '
    'public domain; <a href="https://archive.org/details/' + ITEM + '">scan at the Internet Archive</a>. '
    'Text read from the scan and translated into English by machine for the Real Bible Translation '
    'Project (2026); Hebrew, Greek, Arabic and Syriac forms are checked against the German reading.'
)
LANG = {'hebrew': 'heb', 'aramaic': 'arc'}


class Command(BaseCommand):
    help = 'Import Gesenius-Buhl (buhl_export.json from match_buhl.py) into library.entry'

    def add_arguments(self, parser):
        parser.add_argument('path', help='buhl_export.json from match_buhl.py')
        parser.add_argument('--dry-run', action='store_true', help='render and insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        try:
            data = json.load(open(path, encoding='utf-8'))
            entries, book_pages = data['entries'], data.get('pages') or []
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        t0 = time.time()
        rows, links = [], []
        for e in entries:
            pages = e.get('pages') or [{}]
            rows.append((
                lib.BUHL, e['source_id'], e['headword'], lib.base_key(e['headword']) or e['headword'],
                lib.consonants(e['headword']), e.get('homonym'), LANG.get(e['section']),
                lib.buhl_gloss(e.get('en')) or None,
                pages[0].get('scan'), e['section'], lib.buhl_label(pages[0]) if pages[0] else None,
                lib.buhl_html(e.get('en')) or None,
                lib.buhl_html(e.get('de'), link_refs=False) or None,
                json.dumps({k: e.get(k) for k in ('de', 'en', 'refs', 'cognates', 'pages', 'uncertain', 'tier')},
                           ensure_ascii=False),
            ))
            for sn in e.get('strongs') or []:
                links.append((sn, e['source_id'], e.get('tier')))
        page_rows = self.render_pages(entries, book_pages)
        self.stdout.write(f'rendered {len(rows)} entries, {len(links)} links, {len(page_rows)} pages '
                          f'in {time.time() - t0:.1f}s')

        from psycopg2.extras import execute_values
        with transaction.atomic():
            with connection.cursor() as c:
                lib.ensure_schema(c)
                c.execute(
                    """INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author,
                           year = EXCLUDED.year, licence = EXCLUDED.licence, credit_html = EXCLUDED.credit_html,
                           source_url = EXCLUDED.source_url, imported_at = now()""",
                    (lib.BUHL, TITLE, 'Wilhelm Gesenius, ed. Frants Buhl', '1915', 'public domain',
                     CREDIT_HTML, f'https://archive.org/details/{ITEM}'))
                c.execute('DELETE FROM library.entry WHERE work = %s', (lib.BUHL,))
                raw = c.cursor if hasattr(c, 'cursor') else c
                execute_values(raw, """INSERT INTO library.entry
                    (work, source_id, headword, base, cons_key, homonym, lang_code, gloss, source_link,
                     section, page, body_html, original_html, raw) VALUES %s""", rows, page_size=1000)
                c.execute('SELECT source_id, id FROM library.entry WHERE work = %s', (lib.BUHL,))
                ids = dict(c.fetchall())
                execute_values(raw, 'INSERT INTO library.entry_strongs (strongs, entry_id, method) VALUES %s '
                                    'ON CONFLICT DO NOTHING',
                               [(sn, ids[sid], m) for sn, sid, m in links], page_size=2000)
                c.execute('DELETE FROM library.page WHERE work = %s', (lib.BUHL,))
                execute_values(raw, """INSERT INTO library.page (work, seq, label, image, section, running_head,
                    first_head, last_head, scan_url, chunks, uncertain) VALUES %s""", page_rows, page_size=200)
                c.execute("""SELECT count(*), count(DISTINCT es.strongs) FROM library.entry_strongs es
                             JOIN library.entry e ON e.id = es.entry_id WHERE e.work = %s""", (lib.BUHL,))
                n_links, n_numbers = c.fetchone()
            self.stdout.write(f'{len(rows)} entries, {n_links} links to {n_numbers} Strong\'s numbers '
                              f'in {time.time() - t0:.1f}s')
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
                return
        from django.core.cache import cache
        cache.delete_many([lib.BUHL_PAGES_CACHE_KEY, lib.BUHL_LETTERS_CACHE_KEY, 'library_buhl_stats_v1',
                           lib.LEXICON_MAP_CACHE_KEY])
        self.stdout.write('lexicon pages pick up the new text within a day (cache ' + lib.BUHL_CACHE_PREFIX + '*)')

    def render_pages(self, entries, book_pages):
        """library.page rows: every printed page with its chunks rendered (English and German HTML),
        each chunk pointing at its entry and that entry's Strong's numbers."""
        by_id = {e['source_id']: e for e in entries}
        glosses = lib.strongs_glosses()
        label_of = {}
        rows = []
        for seq, p in enumerate(book_pages, 1):
            label = lib.buhl_label({'image': p['image'], 'printed': p['label']})
            label_of[p['image']] = label
            chunks, heads = [], []
            for k, ch in enumerate(p['chunks']):
                e = by_id.get(ch['entry']) or {}
                first_page = (e.get('pages') or [{}])[0]
                cont = ch['continued'] or first_page.get('image') != f"n{p['image']}"
                if not cont:
                    heads.append(e.get('headword') or ch['headword'])
                chunks.append({
                    'id': ch['entry'] if not cont else f"{ch['entry']}-{label}",
                    'entry': ch['entry'], 'headword': e.get('headword') or ch['headword'],
                    'homonym': lib.ROMAN_TEXT.get(e.get('homonym')) if e.get('homonym') else None,
                    'continued': cont,
                    'from': lib.buhl_page_href(label_of.get(int(first_page['image'][1:]), ''), ch['entry'])
                            if cont and first_page.get('image') else '',
                    'section': ch['section'],
                    'en': lib.buhl_html(ch.get('en')), 'de': lib.buhl_html(ch.get('de'), link_refs=False),
                    'strongs': [] if cont else [{'n': int(sn[1:]), 'g': glosses.get(str(int(sn[1:])), '')}
                                                for sn in e.get('strongs') or []],
                })
            rows.append((lib.BUHL, seq, label, p['image'], p['chunks'][0]['section'], p.get('running_head') or None,
                         heads[0] if heads else None, heads[-1] if heads else None, p['scan'],
                         json.dumps(chunks, ensure_ascii=False), json.dumps(p.get('uncertain') or [], ensure_ascii=False)))
        return rows
