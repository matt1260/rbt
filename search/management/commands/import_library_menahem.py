"""Load Menahem ben Saruq's Mahberet into the `library` schema (search/menahem.py).

    manage.py import_library_menahem reports/tier2-2026-12-21/menahem/menahem_export.json [--dry-run]

Creates the schema if it is missing (new tables only), then replaces every Menahem row in one transaction.
"""
import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import library as lib
from search import menahem


class Command(BaseCommand):
    help = "Import Menahem ben Saruq's Mahberet into library.entry"

    def add_arguments(self, parser):
        parser.add_argument('path', help='menahem_export.json from export.py')
        parser.add_argument('--dry-run', action='store_true', help='insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        try:
            entries = json.load(open(path, encoding='utf-8'))['entries']
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        t0 = time.time()
        rows, links = [], []
        for e in entries:
            if e['letter'] not in menahem.HEBREW:
                raise CommandError(f"unknown letter {e['letter']}")
            items = [it for s in e['senses'] for it in s['items']]
            rows.append((menahem.WORK, e['id'], e['hw'], lib.base_key(e['hw']), lib.consonants(e['hw']), e['letter'],
                         menahem.gloss_of(e['senses']) or None,
                         json.dumps({'n': e['n'], 'senses': e['senses'], 'quotes': sum('q' in i for i in items),
                                     'remarks': sum('q' not in i for i in items)}, ensure_ascii=False)))
            where = {}
            for i, s in enumerate(e['senses'], 1):
                for it in s['items']:
                    for n in it.get('s') or []:
                        if i not in where.setdefault(n, []):
                            where[n].append(i)
            links += [(e['id'], f'H{n}', 'senses:' + ','.join(map(str, ss))) for n, ss in where.items()]

        from psycopg2.extras import execute_values
        with transaction.atomic():
            with connection.cursor() as cursor:
                lib.ensure_schema(cursor)
                cursor.execute(
                    """INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author,
                           year = EXCLUDED.year, licence = EXCLUDED.licence, credit_html = EXCLUDED.credit_html,
                           source_url = EXCLUDED.source_url, imported_at = now()""",
                    (menahem.WORK, menahem.TITLE, 'Menahem ben Saruq', 'c. 950', 'Public domain', menahem.CREDIT_HTML,
                     'https://www.sefaria.org/Machberet_Menachem'))
                cursor.execute('DELETE FROM library.entry WHERE work = %s', (menahem.WORK,))
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.entry (work, source_id, headword, base, cons_key, section,
                                           gloss, raw) VALUES %s""", rows, page_size=500)
                execute_values(raw, """INSERT INTO library.entry_strongs (strongs, entry_id, method)
                                       SELECT v.sn, e.id, v.method FROM (VALUES %s) AS v(rid, sn, method)
                                       JOIN library.entry e ON e.work = 'menahem' AND e.source_id = v.rid
                                       ON CONFLICT DO NOTHING""", links, page_size=2000)
            self.stdout.write(f"{len(rows):,} entries, {len(links):,} links to {len({l[1] for l in links}):,} Strong's "
                              f'numbers ({time.time() - t0:.1f}s)')
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
        if not dry_run:
            from django.conf import settings
            cache = settings.CACHES['default']
            table = cache.get('LOCATION') if 'db.DatabaseCache' in cache['BACKEND'] else None
            if table:
                with connection.cursor() as cursor:
                    cursor.execute(f'DELETE FROM {connection.ops.quote_name(table)} WHERE cache_key LIKE %s',
                                   (f'%{menahem.CACHE_PREFIX}%',))
