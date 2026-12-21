"""Load the non-biblical Dead Sea Scrolls into library.dss_text (search/qumran.py).

    manage.py import_library_dss_texts reports/dss-2026-12-21/nonbiblical [--names a.json --names b.json]

The folder holds texts.tsv.gz (dss_export_nonbib.py: Abegg's transcriptions via ETCBC/dss, CC BY-NC) and
lex_map.json (match_lex.py: Abegg's lexemes -> Strong's numbers, Hebrew and Aramaic apart). --names: JSON files of {scroll: {url, h1}}
from the IAA manuscript pages (iaa_names.py; links and names only). Creates the tables if they are missing
(new tables only), then replaces every row in one transaction.
"""
import csv
import gzip
import json
import os
import re
import time
import unicodedata

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import qumran


# The great scrolls of Caves 1 and 11 and the Cairo copy of the Damascus Document are not in the IAA's online
# catalogue (most are in the Israel Museum): their standard names, used only where the IAA gives none.
KNOWN = {
    '1QS': 'Community Rule', '1QSa': 'Rule of the Congregation', '1QSb': 'Rule of Blessings',
    '1QM': 'War Scroll', '1QHa': 'Hodayot, the Thanksgiving Hymns', '1QpHab': 'Pesher Habakkuk',
    '11Q19': 'Temple Scroll a', 'CD': 'Damascus Document', '4Q223_224': 'papJubilees h',
    '1Q34bis': 'Festival Prayers', 'Mas1k': 'Songs of the Sabbath Sacrifice',
}


def clean_name(scroll, h1):
    """'4Q Instruction d' -> 'Instruction d'; the IAA puts the cave (or site) before the name."""
    name = (h1 or '').strip()
    m = re.match(r'^(?:\d+Q|Mas|Mur|X?Hev|\d+/\d+Hev|XQ)\s+', name)
    if m:
        name = name[m.end():]
    if not name or name.replace(' ', '') == scroll:
        return ''
    return name


class Command(BaseCommand):
    help = 'Import the non-biblical Dead Sea Scrolls (dss_export_nonbib.py) into library.dss_text'

    def add_arguments(self, parser):
        parser.add_argument('folder', help='folder with texts.tsv.gz and lex_map.json')
        parser.add_argument('--names', action='append', default=[], help='iaa_names.json (may repeat)')
        parser.add_argument('--dry-run', action='store_true', help='insert, then roll back')

    def handle(self, folder, names=(), dry_run=False, **opts):
        from psycopg2.extras import execute_values

        t0 = time.time()
        texts, lex_map_path = os.path.join(folder, 'texts.tsv.gz'), os.path.join(folder, 'lex_map.json')
        if not os.path.exists(texts) or not os.path.exists(lex_map_path):
            raise CommandError(f'{folder} needs texts.tsv.gz and lex_map.json')
        maps = json.load(open(lex_map_path, encoding='utf-8'))      # {'he': {lex: {'s': '1254', ...}}, 'ar': {...}}
        lex_map = {lang: {unicodedata.normalize('NFC', k): v['s'] for k, v in maps[lang].items()} for lang in ('he', 'ar')}
        iaa = {}
        for path in names:
            iaa.update(json.load(open(path, encoding='utf-8')))

        rows, per = [], {}
        with gzip.open(texts, 'rt', encoding='utf-8') as fh:
            for r in csv.DictReader(fh, delimiter='\t'):
                numbers = []
                table = lex_map['ar' if r['lang'] == 'a' else 'he']
                for lex in filter(None, (r['lexes'] or '').split('|')):
                    n = table.get(unicodedata.normalize('NFC', lex))
                    if n and n not in numbers:
                        numbers.append(n)
                aramaic = r['lang'] == 'a'
                rows.append((int(r['seq']), r['scroll'], r['fragment'] or None, r['line'] or None, r['letters'],
                             r['mask'], aramaic, r['lexes'] or None, r['morphs'] or None, numbers or None))
                if r['mask'] != 'g':
                    c = per.setdefault(r['scroll'], [0, 0])
                    c[0] += 1
                    c[1] += aramaic
        scroll_rows = []
        for i, s in enumerate(sorted(per, key=qumran.sort_key)):
            info = iaa.get(s) or {}
            h1 = next((h for h in info.get('h1') or [] if h), '')
            scroll_rows.append((s, clean_name(s, h1) or KNOWN.get(s, ''), info.get('url'), per[s][0], per[s][1], i))
        linked = sum(1 for r in rows if r[9])
        words = sum(1 for r in rows if r[5] != 'g')
        self.stdout.write(f'{words:,} words in {len(per):,} scrolls, {linked:,} with a Strong\'s number '
                          f'({linked / max(words, 1):.1%}); {sum(1 for r in scroll_rows if r[1]):,} named '
                          f'({time.time() - t0:.1f}s)')

        with transaction.atomic():
            with connection.cursor() as cursor:
                qumran.ensure_schema(cursor)
                cursor.execute(
                    """INSERT INTO library.work (key, title, author, year, licence, credit_html, source_url)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (key) DO UPDATE SET title = EXCLUDED.title, author = EXCLUDED.author,
                           year = EXCLUDED.year, licence = EXCLUDED.licence, credit_html = EXCLUDED.credit_html,
                           source_url = EXCLUDED.source_url, imported_at = now()""",
                    (qumran.WORK, qumran.TITLE, 'Martin G. Abegg Jr.; CACCHT project', None, 'CC BY-NC',
                     qumran.CREDIT_HTML, 'https://github.com/ETCBC/dss'))
                cursor.execute('DELETE FROM library.dss_text')
                cursor.execute('DELETE FROM library.dss_text_scroll')
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.dss_text (seq, scroll, fragment, line, letters, mask,
                                           aramaic, lexes, morphs, strongs) VALUES %s""", rows, page_size=2000)
                execute_values(raw, """INSERT INTO library.dss_text_scroll (scroll, name, iaa_url, words, aramaic, sort)
                                       VALUES %s""", scroll_rows, page_size=500)
            self.stdout.write(f'library.dss_text: {len(rows):,} rows; library.dss_text_scroll: {len(scroll_rows):,} '
                              f'({time.time() - t0:.1f}s)')
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
        if not dry_run:
            from django.conf import settings
            cfg = settings.CACHES['default']
            table = cfg.get('LOCATION') if 'db.DatabaseCache' in cfg['BACKEND'] else None
            if table:
                with connection.cursor() as cursor:
                    cursor.execute(f'DELETE FROM {connection.ops.quote_name(table)} WHERE cache_key LIKE %s',
                                   (f'%{qumran.CACHE_PREFIX}%',))
            qumran.scrolls()
            self.stdout.write('cache cleared and the scroll list warmed')
