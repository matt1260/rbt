"""Load the biblical Dead Sea Scrolls into library.dss_word (search/scrolls.py).

    manage.py import_library_dss reports/dss-2026-12-21/dss_biblical.tsv.gz [--names iaa_names.json]

The TSV comes from scripts/dss_export.py (Abegg's transcriptions via ETCBC/dss, CC BY-NC). Abegg numbers
verses as the Hebrew text does; each row is moved to the reader's numbering (search/library.py reader_verse).
--names is a JSON of {scroll: {url, h1: [name]}} from the IAA manuscript pages (links and names only).
Creates the tables if they are missing (new tables only), then replaces every row in one transaction.
"""
import csv
import gzip
import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import scrolls


class Command(BaseCommand):
    help = 'Import the biblical Dead Sea Scrolls (scripts/dss_export.py TSV) into library.dss_word'

    def add_arguments(self, parser):
        parser.add_argument('path', help='dss_biblical.tsv.gz from scripts/dss_export.py')
        parser.add_argument('--names', help='iaa_names.json: scroll -> IAA manuscript page and name')
        parser.add_argument('--dry-run', action='store_true', help='insert, then roll back')

    def handle(self, path, names=None, dry_run=False, **opts):
        t0 = time.time()
        try:
            with gzip.open(path, 'rt', encoding='utf-8') if path.endswith('.gz') else open(path, encoding='utf-8') as fh:
                src = list(csv.DictReader(fh, delimiter='\t'))
        except OSError as e:
            raise CommandError(f'cannot read {path}: {e}')
        iaa = json.load(open(names, encoding='utf-8')) if names else {}

        rows, skipped, per_scroll, books_of = [], 0, {}, {}
        for r in src:
            ref = scrolls.reader_ref(r['book'], r['chapter'], r['verse'])
            if not ref or not int(r['chapter']) or not int(r['verse']):     # Abegg has a few 'verse 0' rows
                skipped += 1
                continue
            book, c, v = ref
            rows.append((int(r['seq']), r['scroll'], r['fragment'] or None, r['line'] or None, book, c, v,
                         int(r['chapter']), int(r['verse']), r['letters'], r['mask'], r['paleo'] == '1',
                         r['lang'] or None))
            per_scroll[r['scroll']] = per_scroll.get(r['scroll'], 0) + 1
            counts = books_of.setdefault(r['scroll'], {})
            counts[book] = counts.get(book, 0) + 1
        scroll_rows = []
        for s, n in sorted(per_scroll.items()):
            info = iaa.get(s) or {}
            iaa_name = next((h for h in info.get('h1') or [] if h), '') or ''
            scroll_rows.append((s, scrolls.scroll_label(s, books_of[s], iaa_name), info.get('url') or scrolls.OTHER_IMAGES.get(s), n))
        self.stdout.write(f'{len(rows):,} words in {len(scroll_rows)} scrolls ({skipped} skipped)')

        from psycopg2.extras import execute_values
        with transaction.atomic():
            with connection.cursor() as cursor:
                scrolls.ensure_schema(cursor)
                cursor.execute(
                    """INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author,
                           year = EXCLUDED.year, licence = EXCLUDED.licence, credit_html = EXCLUDED.credit_html,
                           source_url = EXCLUDED.source_url, imported_at = now()""",
                    (scrolls.WORK, scrolls.TITLE, 'Martin G. Abegg Jr.; CACCHT project', None, 'CC BY-NC',
                     scrolls.CREDIT_HTML, 'https://github.com/ETCBC/dss'))
                cursor.execute('DELETE FROM library.dss_word')
                cursor.execute('DELETE FROM library.dss_scroll')
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.dss_word (seq, scroll, fragment, line, book, chapter, verse,
                                           src_chapter, src_verse, letters, mask, paleo, lang) VALUES %s""",
                               rows, page_size=2000)
                execute_values(raw, 'INSERT INTO library.dss_scroll (scroll, name, iaa_url, words) VALUES %s',
                               scroll_rows, page_size=500)
                cursor.execute('SELECT count(DISTINCT (book, chapter, verse)) FROM library.dss_word')
                verses = cursor.fetchone()[0]
            self.stdout.write(f'library.dss_word: {len(rows):,} words, {verses:,} verses ({time.time() - t0:.1f}s)')
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
        if not dry_run:
            # cached verse answers, including "no scroll has this verse" from before the import
            from django.conf import settings
            table = settings.CACHES['default'].get('LOCATION') if 'db.DatabaseCache' in settings.CACHES['default']['BACKEND'] else None
            if table:
                with connection.cursor() as cursor:
                    cursor.execute(f'DELETE FROM {connection.ops.quote_name(table)} WHERE cache_key LIKE %s',
                                   (f'%{scrolls.CACHE_PREFIX}%',))
