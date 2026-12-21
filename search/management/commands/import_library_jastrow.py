"""Load Jastrow's Dictionary of the Targumim, the Talmud and the Midrashic Literature (1903) into the
`library` schema (search/library.py).

    manage.py import_library_jastrow reports/library-plan-2026-12-15/sefaria/jastrow_export.json

The JSON comes from reports/library-plan-2026-12-15/sefaria/match_jastrow.py, which reads Sefaria's
public database dump and links the entries that are also biblical words to Strong's numbers. Verse
citations open the RBT reader; citations of the Talmud and Midrash stay links to Sefaria. Creates the
schema if it is missing (new tables only), then replaces every Jastrow row in one transaction.
"""
import json
import time
from urllib.parse import quote

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import library as lib

TITLE = 'A Dictionary of the Targumim, the Talmud Babli and Yerushalmi, and the Midrashic Literature'
CREDIT_HTML = ('Marcus Jastrow, <i>' + TITLE + '</i> (London: Luzac; New York: Putnam, 1903), public domain. '
               'Text from <a href="https://www.sefaria.org/Jastrow">Sefaria</a>.')
XREF = 'Jastrow, '


class Command(BaseCommand):
    help = "Import Jastrow's dictionary (Sefaria export) into library.entry"

    def add_arguments(self, parser):
        parser.add_argument('path', help='jastrow_export.json from match_jastrow.py')
        parser.add_argument('--dry-run', action='store_true', help='render and insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        try:
            entries = json.load(open(path, encoding='utf-8'))['entries']
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        t0 = time.time()

        # Jastrow's cross-references -> the word page, when that entry has exactly one Strong's number
        strongs_of = {e['headword']: e.get('strongs') or [] for e in entries}

        def word_href(headword):
            nums = strongs_of.get(headword) or []
            return f'/word/hebrew/{int(nums[0][1:])}/' if len(nums) == 1 else None

        rows, links = [], []
        for e in entries:
            word, hom = lib.split_homonym(e['headword'])
            content = e.get('content') or {}
            senses = lib.senses_html(content.get('senses'), word_href, xref=XREF, sefaria_others=True)
            rows.append((
                lib.JASTROW, e['rid'], e['headword'], lib.base_key(e['headword']), lib.consonants(word), hom,
                (e.get('language_code') or '').strip() or None,
                content.get('morphology') or None,
                lib.first_gloss(content.get('senses')) or None,
                senses or None, None, None,
                'https://www.sefaria.org/' + quote(f"Jastrow,_{e['headword']}.1", safe=',_.'),
                json.dumps({k: e.get(k) for k in ('alt_headwords', 'plural_form', 'language_code', 'kind')},
                           ensure_ascii=False),
            ))
            for sn in e.get('strongs') or []:
                links.append((e['rid'], sn, e.get('tier')))
        self.stdout.write(f'rendered {len(rows):,} entries, {len(links):,} Strong\'s links in {time.time() - t0:.1f}s')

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
                    (lib.JASTROW, TITLE, 'Marcus Jastrow', '1903', 'Public domain', CREDIT_HTML,
                     'https://www.sefaria.org/Jastrow'))
                cursor.execute('DELETE FROM library.entry WHERE work = %s', (lib.JASTROW,))
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.entry (work, source_id, headword, base, cons_key, homonym,
                                           lang_code, morph, gloss, senses_html, etymology_html, derivatives_html,
                                           source_link, raw) VALUES %s""", rows, page_size=1000)
                execute_values(raw, """INSERT INTO library.entry_strongs (strongs, entry_id, method)
                                       SELECT v.sn, e.id, v.method FROM (VALUES %s) AS v(rid, sn, method)
                                       JOIN library.entry e ON e.work = 'jastrow' AND e.source_id = v.rid
                                       ON CONFLICT DO NOTHING""", links, page_size=2000)
                cursor.execute("""SELECT count(*), count(DISTINCT es.strongs) FROM library.entry_strongs es
                                  JOIN library.entry e ON e.id = es.entry_id WHERE e.work = %s""", (lib.JASTROW,))
                n_links, n_numbers = cursor.fetchone()
            self.stdout.write(f'library.entry: {len(rows):,} Jastrow entries; {n_links:,} links to {n_numbers:,} '
                              f'Strong\'s numbers ({time.time() - t0:.1f}s)')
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
                                   (f'%{lib.JASTROW_CACHE_PREFIX}%',))
