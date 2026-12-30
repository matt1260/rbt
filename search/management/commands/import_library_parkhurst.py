"""Load Parkhurst's Hebrew and English Lexicon (1823) into the `library` schema (search/parkhurst.py).

    manage.py import_library_parkhurst reports/parkhurst-2026-12-29/build/parkhurst_export.json [--dry-run]

Creates the schema if it is missing (new tables only), renders every entry and page, and replaces Parkhurst's rows in one
transaction, so a rerun is safe. Gesenius-Buhl, Klein and Fürst must be loaded first: each root links to its entry there.
"""
import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import library as lib
from search import parkhurst as pk


class Command(BaseCommand):
    help = 'Import Parkhurst (parkhurst_export.json from reports/parkhurst-2026-12-29/export.py) into library.entry and library.page'

    def add_arguments(self, parser):
        parser.add_argument('path')
        parser.add_argument('--dry-run', action='store_true', help='render and insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        from search.db_utils import execute_query
        try:
            data = json.load(open(path, encoding='utf-8'))
            entries, pages = data['entries'], data['pages']
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        t0 = time.time()
        render = pk.Renderer({e['source_id']: pk.page_href(e['pages'][0], e['source_id']) for e in entries})
        by_id = {e['source_id']: e for e in entries}
        glosses = lib.strongs_glosses()
        there = {(w, sid): page for w, sid, page in execute_query(
            'SELECT work, source_id, page FROM library.entry WHERE work = ANY(%s)', ([lib.BUHL, 'klein', 'fuerst'],), fetch='all') or []}
        rows, links, others = [], [], {}
        for e in entries:
            label = str(e['pages'][0])
            others[e['source_id']] = pk.link_others([
                (o['work'], o['label'], o['hom'], there[o['work'], o['sid']], o['sid'], o['n'])
                for o in e['others'] if (o['work'], o['sid']) in there])
            rows.append((pk.WORK, e['source_id'], e['headword'], lib.base_key(e['headword']) or e['headword'],
                         ' '.join(filter(None, map(lib.consonants, e['headword'].split()))), 'heb', e['gloss'] or None,
                         pk.scan_url(label), e['section'], label, render.entry(e),
                         json.dumps({'pages': e['pages'], 'see': e['see'], 'others': others[e['source_id']], 'senses': e.get('senses') or {}}, ensure_ascii=False)))
            links += [(sn, e['source_id'], m) for sn, m in e['strongs']]
        page_rows = []
        for p in pages:
            chunks = pk.page_chunks(p['items'], by_id, p['page'], render)
            for ch in chunks:
                if 'id' not in ch or ch['continued']:
                    continue
                e = by_id[ch['id']]
                ch['strongs'] = [{'n': int(sn[1:]), 'g': glosses.get(sn[1:], '')} for sn, m in e['strongs'] if m != 'root'][:6]
                ch['others'] = others[ch['id']]
            heads = [ch['headword'] for ch in chunks if ch.get('id') and not ch['continued']]
            page_rows.append((pk.WORK, p['page'], str(p['page']), p['page'] + 75, 'lexicon', None, heads[0] if heads else None,
                              heads[-1] if heads else None, pk.scan_url(p['page']), json.dumps(chunks, ensure_ascii=False), '[]'))
        self.stdout.write(f'rendered {len(rows)} entries, {len(links)} links, {len(page_rows)} pages, '
                          f'{sum(map(bool, others.values()))} entries tied to the other lexicons in {time.time() - t0:.1f}s')

        from psycopg2.extras import execute_values
        with transaction.atomic():
            with connection.cursor() as c:
                lib.ensure_schema(c)
                c.execute("""INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                             VALUES (%s, %s, %s, %s, %s, %s, %s)
                             ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author,
                                 year = EXCLUDED.year, licence = EXCLUDED.licence, credit_html = EXCLUDED.credit_html,
                                 source_url = EXCLUDED.source_url, imported_at = now()""",
                          (pk.WORK, pk.TITLE, 'John Parkhurst', '1823', 'public domain', pk.CREDIT_HTML,
                           'https://archive.org/details/hebrewenglishlex00parkuoft'))
                c.execute('DELETE FROM library.entry WHERE work = %s', (pk.WORK,))
                raw = c.cursor if hasattr(c, 'cursor') else c
                execute_values(raw, """INSERT INTO library.entry (work, source_id, headword, base, cons_key, lang_code,
                    gloss, source_link, section, page, body_html, raw) VALUES %s""", rows, page_size=500)
                c.execute('SELECT source_id, id FROM library.entry WHERE work = %s', (pk.WORK,))
                ids = dict(c.fetchall())
                execute_values(raw, 'INSERT INTO library.entry_strongs (strongs, entry_id, method) VALUES %s '
                                    'ON CONFLICT DO NOTHING', [(sn, ids[sid], m) for sn, sid, m in links], page_size=2000)
                c.execute('DELETE FROM library.page WHERE work = %s', (pk.WORK,))
                execute_values(raw, """INSERT INTO library.page (work, seq, label, image, section, running_head, first_head,
                    last_head, scan_url, chunks, uncertain) VALUES %s""", page_rows, page_size=200)
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
                return
        from django.core.cache import cache
        cache.delete_many([pk.CACHE_PREFIX + k for k in ('pages', 'letters', 'stats')])
        self.stdout.write(f'done in {time.time() - t0:.1f}s')
