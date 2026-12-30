"""Load one work of the Greek lexicon (search/greek_lexicon.py) into the `library` schema.

    manage.py import_library_greek reports/greek-lexicon-2026-12-29/build/lsj.json [more.json ...] [--dry-run]

Each file is {'work': {key, title, author, year, licence, source_url, credit}, 'entries': [{id, head, gloss, body,
original?, page?, link?, strongs: [[G4998, method]], raw}]}. Replaces that work's rows in one transaction and clears the
cached words. Creates the schema if it is missing (new tables only).
"""
import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import greek_lexicon as gl
from search import library as lib


class Command(BaseCommand):
    help = "Import the Greek lexicon's works into library.entry"

    def add_arguments(self, parser):
        parser.add_argument('paths', nargs='+')
        parser.add_argument('--dry-run', action='store_true', help='insert, then roll back')

    def handle(self, paths, dry_run=False, **opts):
        for path in paths:
            self.load(path, dry_run)
        if not dry_run:
            self.clear_cache()

    def load(self, path, dry_run):
        from psycopg2.extras import execute_values
        t0 = time.time()
        try:
            data = json.load(open(path, encoding='utf-8'))
            work, entries = data['work'], data['entries']
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        key = work['key']
        if key not in gl.WORKS:
            raise CommandError(f'{key} is not one of the Greek works in search/greek_lexicon.py')
        rows, links = [], []
        for e in entries:
            rows.append((key, e['id'], e['head'], e['head'], e['head'], (e.get('gloss') or '')[:200] or None,
                         gl.clean_html(e.get('body')), gl.clean_html(e.get('original')) or None, e.get('page') or None,
                         e.get('link') or None, json.dumps(e.get('raw') or {}, ensure_ascii=False)))
            for sn, method in e['strongs']:
                if not sn.startswith('G') or not gl.number_of(sn):
                    raise CommandError(f'{e["id"]}: {sn} is not a New Testament number')
                links.append((e['id'], sn, method))
        with transaction.atomic():
            with connection.cursor() as cursor:
                lib.ensure_schema(cursor)
                cursor.execute(
                    """INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author,
                           year = EXCLUDED.year, licence = EXCLUDED.licence, credit_html = EXCLUDED.credit_html,
                           source_url = EXCLUDED.source_url, imported_at = now()""",
                    (key, work['title'], work.get('author'), work.get('year'), work.get('licence'),
                     gl.clean_html(work.get('credit')), work.get('source_url')))
                cursor.execute('DELETE FROM library.entry WHERE work = %s', (key,))
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.entry (work, source_id, headword, base, cons_key, gloss, body_html,
                                           original_html, page, source_link, raw) VALUES %s""", rows, page_size=500)
                execute_values(raw, f"""INSERT INTO library.entry_strongs (strongs, entry_id, method)
                                        SELECT v.sn, e.id, v.method FROM (VALUES %s) AS v(sid, sn, method)
                                        JOIN library.entry e ON e.work = '{key}' AND e.source_id = v.sid
                                        ON CONFLICT DO NOTHING""", links, page_size=2000)
                cursor.execute("""SELECT count(*), count(DISTINCT es.strongs) FROM library.entry_strongs es
                                  JOIN library.entry e ON e.id = es.entry_id WHERE e.work = %s""", (key,))
                n_links, n_numbers = cursor.fetchone()
            if dry_run:
                transaction.set_rollback(True)
        self.stdout.write(f'{key}: {len(rows):,} entries, {n_links:,} links to {n_numbers:,} NT words '
                          f'({time.time() - t0:.1f}s){" - dry run, rolled back" if dry_run else ""}')

    def clear_cache(self):
        from django.conf import settings
        cache = settings.CACHES['default']
        table = cache.get('LOCATION') if 'db.DatabaseCache' in cache['BACKEND'] else None
        if table:
            with connection.cursor() as cursor:
                cursor.execute(f'DELETE FROM {connection.ops.quote_name(table)} WHERE cache_key LIKE %s',
                               (f'%{gl.CACHE_PREFIX}%',))
