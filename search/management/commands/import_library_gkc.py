"""Load Gesenius' Hebrew Grammar (Kautzsch-Cowley 1910) into the etymology library (search/grammar.py).

    manage.py import_library_gkc reports/gkc-2026-12-21 [--dry-run]

The directory holds pages.json (the Wikisource page transcriptions), titles.json (Wikisource's section
titles) and rendered/<section>.html (each section rendered by Wikisource with its references swapped for
markers; see search/grammar.py). Every section becomes a library.page row (work 'gkc'); every verse it cites a library.verse_cite row. Creates
the tables if they are missing (new tables only), then replaces GKC's rows in one transaction.
"""
import json
import os
import re
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import grammar


class Command(BaseCommand):
    help = "Import Gesenius' Hebrew Grammar (Wikisource) into library.page and library.verse_cite"

    def add_arguments(self, parser):
        parser.add_argument('path', help='reports/gkc-2026-12-21 (pages.json and rendered/)')
        parser.add_argument('--dry-run', action='store_true', help='insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        t0 = time.time()
        try:
            pages = json.load(open(os.path.join(path, 'pages.json'), encoding='utf-8'))['pages']
        except OSError as e:
            raise CommandError(f'cannot read {path}: {e}')
        order = []                     # sections in the order their first page comes
        for n in sorted(pages, key=int):
            for m in re.finditer(r'<section begin="?([^ "/>]+)"?\s*/>', pages[n]):
                if m.group(1) not in order:
                    order.append(m.group(1))
        # section titles as Wikisource names its section pages ('58': 'The Pronominal Suffixes of the Verb')
        try:
            titles = json.load(open(os.path.join(path, 'titles.json'), encoding='utf-8'))
        except OSError:
            titles = {}

        page_rows, cite_rows, missing = [], [], []
        for name in order:
            if re.fullmatch(r'par\d+[ab]?', name):
                label = name[3:]
                number = int(re.match(r'\d+', label).group(0))
                part = grammar.part_of(number)[0]
                title = titles.get(label) or f'§ {label}'
            elif name in grammar.FRONT:
                label, part, title = name.replace('_', '-'), 'front', grammar.FRONT[name]
            else:
                continue          # the index of Hebrew words: GKC's own index, not needed here
            fn = os.path.join(path, 'rendered', name + '.html')
            if not os.path.exists(fn):
                missing.append(name)
                continue
            html, cites, printed = grammar.clean_section(open(fn, encoding='utf-8').read(), label)
            span = (f'{printed[0]}–{printed[-1]}' if printed and printed[0] != printed[-1]
                    else (str(printed[0]) if printed else ''))
            source = "https://en.wikisource.org/wiki/Gesenius%27_Hebrew_Grammar/" + (
                label if part != 'front' else title.replace('’', "'").replace(' ', '_'))
            page_rows.append((grammar.WORK, len(page_rows) + 1, label, part, title, span, source,
                              json.dumps([{'html': html}], ensure_ascii=False)))
            for book, chapter, verse, letter, snippet, page in cites:
                cite_rows.append((grammar.WORK, book, chapter, verse, label, letter, snippet[:160],
                                  str(page) if page else None))
        if missing:
            self.stdout.write(f'not rendered yet: {", ".join(missing)}')
        self.stdout.write(f'{len(page_rows)} sections, {len(cite_rows):,} verse citations ({time.time() - t0:.1f}s)')

        from psycopg2.extras import execute_values
        with transaction.atomic():
            with connection.cursor() as cursor:
                from search import library as lib
                lib.ensure_schema(cursor)
                cursor.execute(grammar.SCHEMA_SQL)
                cursor.execute(
                    """INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author,
                           year = EXCLUDED.year, licence = EXCLUDED.licence, credit_html = EXCLUDED.credit_html,
                           source_url = EXCLUDED.source_url, imported_at = now()""",
                    (grammar.WORK, grammar.TITLE, 'Wilhelm Gesenius, E. Kautzsch, A. E. Cowley', '1910',
                     'Public domain (Wikisource transcription CC BY-SA)', grammar.CREDIT_HTML,
                     'https://en.wikisource.org/wiki/Gesenius%27_Hebrew_Grammar'))
                cursor.execute('DELETE FROM library.verse_cite WHERE work = %s', (grammar.WORK,))
                cursor.execute('DELETE FROM library.page WHERE work = %s', (grammar.WORK,))
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.page (work, seq, label, section, running_head, first_head,
                                           scan_url, chunks) VALUES %s""", page_rows, page_size=50)
                execute_values(raw, """INSERT INTO library.verse_cite (work, book, chapter, verse, label, anchor,
                                           snippet, printed) VALUES %s""", cite_rows, page_size=2000)
            self.stdout.write(f'library.page: {len(page_rows)} GKC sections; library.verse_cite: {len(cite_rows):,} '
                              f'({time.time() - t0:.1f}s)')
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
                                   (f'%{grammar.CACHE_PREFIX}%',))
