"""Load Rashi's, Ibn Ezra's and Radak's notes on words into the `library` schema (search/commentators.py).

    manage.py import_library_commentary reports/tier2-2026-12-21/commentaries/commentary_export.json [--dry-run]

Replaces every row of the three works in one transaction. The file holds the chapters done so far, so running it again
with a longer file adds the new ones.
"""
import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import commentators as com
from search import library as lib


class Command(BaseCommand):
    help = "Import Rashi's, Ibn Ezra's and Radak's notes on words into library.entry"

    def add_arguments(self, parser):
        parser.add_argument('path', help='commentary_export.json from build.py')
        parser.add_argument('--dry-run', action='store_true', help='insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        try:
            notes = json.load(open(path, encoding='utf-8'))['notes']
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        t0 = time.time()
        rows = [com.entry_row(n) for n in notes]
        links = [(n['who'], n['id'], f'H{s}') for n in notes for s in dict.fromkeys(n['s'])]

        from psycopg2.extras import execute_values
        with transaction.atomic():
            with connection.cursor() as cursor:
                lib.ensure_schema(cursor)
                for key, w in com.WORKS.items():
                    cursor.execute(
                        """INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                           VALUES (%s, %s, %s, %s, 'Public domain', %s, 'https://www.sefaria.org/texts/Tanakh')
                           ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author, year = EXCLUDED.year,
                               credit_html = EXCLUDED.credit_html, source_url = EXCLUDED.source_url, imported_at = now()""",
                        (key, w['title'], f"{w['full']} ({w['name']})" if w['full'] != w['name'] else w['name'], w['year'], com.CREDIT_HTML))
                cursor.execute('DELETE FROM library.entry WHERE work = ANY(%s)', (com.ORDER,))
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.entry (work, source_id, headword, base, cons_key, section, page, gloss,
                                           body_html, original_html, raw) VALUES %s""", rows, page_size=500)
                execute_values(raw, """INSERT INTO library.entry_strongs (strongs, entry_id, method)
                                       SELECT v.sn, e.id, 'note' FROM (VALUES %s) AS v(work, rid, sn)
                                       JOIN library.entry e ON e.work = v.work AND e.source_id = v.rid
                                       ON CONFLICT DO NOTHING""", links, page_size=2000)
            self.stdout.write(f"{len(rows):,} notes on {len({r[6] for r in rows}):,} verses, {len(links):,} links to "
                              f"{len({l[2] for l in links}):,} Strong's numbers ({time.time() - t0:.1f}s)")
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
        if not dry_run:
            from django.conf import settings
            cache = settings.CACHES['default']
            table = cache.get('LOCATION') if 'db.DatabaseCache' in cache['BACKEND'] else None
            if table:
                with connection.cursor() as cursor:
                    cursor.execute(f'DELETE FROM {connection.ops.quote_name(table)} '
                                   'WHERE cache_key LIKE %s OR cache_key LIKE %s',
                                   (f'%{com.CACHE_PREFIX}%', '%sitemap_xml_v%_library_%'))
