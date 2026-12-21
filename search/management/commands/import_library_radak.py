"""Load David Kimhi's Sefer HaShorashim into the `library` schema (search/radak.py).

    manage.py import_library_radak reports/tier2-2026-12-21/radak/radak_export.json [--dry-run]

Creates the schema if it is missing (new tables only), then replaces every Radak row in one transaction. The file holds
the letters translated so far, so running it again with a longer file adds the new letters.
"""
import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import library as lib
from search import radak


class Command(BaseCommand):
    help = "Import David Kimhi's Sefer HaShorashim into library.entry"

    def add_arguments(self, parser):
        parser.add_argument('path', help='radak_export.json from export.py')
        parser.add_argument('--dry-run', action='store_true', help='insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        try:
            entries = json.load(open(path, encoding='utf-8'))['entries']
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        t0 = time.time()
        rows, links, seen = [], [], {}
        order = {name: i for i, (name, _) in enumerate(radak.LETTERS)}
        for n, e in enumerate(sorted(entries, key=lambda e: (order[e['letter']], e['n'])), 1):
            slug = lib.consonants(e['hw'])
            seen[slug] = seen.get(slug, 0) + 1
            if seen[slug] > 1:
                slug = f'{slug}-{seen[slug]}'
            raw = {'n': n, 'slug': slug, 'en': e['en'], 'he': e['he'], 'p': e['p'], 'notes': e['notes'],
                   'quotes': sum(bool(p.get('r')) for p in e['p'].values())}
            if e.get('levita'):
                raw['levita'] = 1
            rows.append((radak.WORK, e['id'], e['hw'], lib.base_key(e['hw']), lib.consonants(e['hw']), e['letter'],
                         e.get('g') or None, json.dumps(raw, ensure_ascii=False)))
            links += [(e['id'], f'H{num}', f"{'root' if own else 'other'}:{count}") for num, (count, own) in e['s'].items()]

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
                    (radak.WORK, radak.TITLE, 'David Kimhi (Radak)', 'c. 1210', 'Public domain', radak.CREDIT_HTML,
                     'https://www.sefaria.org/Sefer_HaShorashim'))
                cursor.execute('DELETE FROM library.entry WHERE work = %s', (radak.WORK,))
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.entry (work, source_id, headword, base, cons_key, section,
                                           gloss, raw) VALUES %s""", rows, page_size=300)
                execute_values(raw, """INSERT INTO library.entry_strongs (strongs, entry_id, method)
                                       SELECT v.sn, e.id, v.method FROM (VALUES %s) AS v(rid, sn, method)
                                       JOIN library.entry e ON e.work = 'radak' AND e.source_id = v.rid
                                       ON CONFLICT DO NOTHING""", links, page_size=2000)
            self.stdout.write(f"{len(rows):,} roots in {len({r[5] for r in rows})} letters, {len(links):,} links to "
                              f"{len({l[1] for l in links}):,} Strong's numbers ({time.time() - t0:.1f}s)")
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
        if not dry_run:
            from django.conf import settings
            cache = settings.CACHES['default']
            table = cache.get('LOCATION') if 'db.DatabaseCache' in cache['BACKEND'] else None
            if table:
                with connection.cursor() as cursor:
                    # the library sitemap too: each run adds the pages of new letters
                    cursor.execute(f'DELETE FROM {connection.ops.quote_name(table)} '
                                   'WHERE cache_key LIKE %s OR cache_key LIKE %s',
                                   (f'%{radak.CACHE_PREFIX}%', '%sitemap_xml_v%_library_%'))
