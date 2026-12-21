"""Load Lane's Arabic-English Lexicon into the etymology library (search/lane.py).

    manage.py import_library_lane <dir of Perseus XML files> [--dry-run]

The directory is a copy of github.com/laneslexicon/lexicon_xml (the Perseus TEI with later fixes). Every
entry becomes a library.entry row (work 'lane'); every Arabic form Lane gives goes into library.form_index
so that a cognate cited by a Hebrew lexicon can be looked up. Creates the tables if they are missing (new
tables only), then replaces Lane's rows in one transaction.
"""
import glob
import json
import os
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import lane


class Command(BaseCommand):
    help = "Import Lane's Arabic-English Lexicon (Perseus TEI) into library.entry"

    def add_arguments(self, parser):
        parser.add_argument('path', help='directory of the Perseus XML files (laneslexicon/lexicon_xml)')
        parser.add_argument('--dry-run', action='store_true', help='insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        t0 = time.time()
        files = sorted(glob.glob(os.path.join(path, '*.xml')), key=lane.file_order)
        if not files:
            raise CommandError(f'no .xml files in {path}')

        entries, forms, seen_ids = [], [], set()
        for f in files:
            for root in lane.parse_file(f):
                base = lane.ar_key(root['root'])
                for e in root['entries']:
                    sid = e['source_id'] or f'x{len(entries)}'
                    while sid in seen_ids:
                        sid += '_'
                    seen_ids.add(sid)
                    entries.append((lane.WORK, sid, e['headword'], base, lane.ar_key(e['headword']), 'ar',
                                    e['itype'] or None, e['gloss'] or None, e['html'], e['page'], root['root'],
                                    json.dumps({'letter': root['letter'], 'root_bw': root['root_bw'],
                                                'key_bw': e['key_bw'], 'pages': e['pages']}, ensure_ascii=False)))
                    keyed = {}
                    for ar, rank in [(e['headword'], 0)] + e['forms']:
                        words = ar.split()
                        for w in words:
                            r = rank if len(words) == 1 else 3
                            k = lane.ar_key(w)
                            if len(k) >= 2 and (k not in keyed or keyed[k][1] > r):
                                keyed[k] = (w, r)
                    forms.append((sid, keyed))
        self.stdout.write(f'{len(entries):,} entries in {len({e[3] for e in entries}):,} roots '
                          f'from {len(files)} files ({time.time() - t0:.1f}s)')

        from psycopg2.extras import execute_values
        with transaction.atomic():
            with connection.cursor() as cursor:
                lane.ensure_schema(cursor)
                cursor.execute(
                    """INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author,
                           year = EXCLUDED.year, licence = EXCLUDED.licence, credit_html = EXCLUDED.credit_html,
                           source_url = EXCLUDED.source_url, imported_at = now()""",
                    (lane.WORK, lane.TITLE, 'Edward William Lane', '1863–1893', 'CC BY-SA 3.0 US',
                     lane.CREDIT_HTML, 'https://github.com/laneslexicon/lexicon_xml'))
                cursor.execute('DELETE FROM library.form_index WHERE work = %s', (lane.WORK,))
                cursor.execute('DELETE FROM library.entry WHERE work = %s', (lane.WORK,))
                self.stdout.write(f'  old rows deleted ({time.time() - t0:.1f}s)')
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.entry (work, source_id, headword, base, cons_key, lang_code,
                                           morph, gloss, body_html, page, section, raw) VALUES %s""",
                               entries, page_size=2000)
                self.stdout.write(f'  entries inserted ({time.time() - t0:.1f}s)')
                cursor.execute('SELECT source_id, id FROM library.entry WHERE work = %s', (lane.WORK,))
                ids = dict(cursor.fetchall())
                rows = [(lane.WORK, k, w, ids[sid], r) for sid, keyed in forms for k, (w, r) in keyed.items()]
                execute_values(raw, 'INSERT INTO library.form_index (work, form_key, form, entry_id, rank) VALUES %s',
                               rows, page_size=5000)
            self.stdout.write(f'library.entry: {len(entries):,} Lane entries; library.form_index: {len(rows):,} forms '
                              f'({time.time() - t0:.1f}s)')
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
        if not dry_run:
            # Lane's own pages, and Gesenius-Buhl answers whose Arabic is now linked to Lane
            from django.conf import settings
            from search import library as lib
            cache = settings.CACHES['default']
            table = cache.get('LOCATION') if 'db.DatabaseCache' in cache['BACKEND'] else None
            if table:
                with connection.cursor() as cursor:
                    for prefix in (lane.CACHE_PREFIX, lib.BUHL_CACHE_PREFIX):
                        cursor.execute(f'DELETE FROM {connection.ops.quote_name(table)} WHERE cache_key LIKE %s',
                                       (f'%{prefix}%',))
            # the two answers that take seconds to build: the root index and the Hebrew words Buhl compares
            t1 = time.time()
            lane.letters()
            cited = lane.buhl_citations()
            self.stdout.write(f'cache warmed: {len(cited):,} Lane roots cited by Gesenius-Buhl ({time.time() - t1:.1f}s)')
