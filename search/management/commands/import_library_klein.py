"""Load Klein's etymological dictionary into the `library` schema (search/library.py).

    manage.py import_library_klein reports/library-plan-2026-12-15/sefaria/klein_export.json

The JSON comes from reports/library-plan-2026-12-15/sefaria/match_klein.py, which reads Sefaria's
public database dump and links each Klein entry to Strong's numbers. This command creates the
schema if it is missing (new tables only), then replaces every Klein row in one transaction, so a
rerun is safe. --dry-run renders everything and rolls back.
"""
import json
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import library as lib

TITLE = 'A Comprehensive Etymological Dictionary of the Hebrew Language for Readers of English'
CREDIT_HTML = ('Ernest Klein, <i>' + TITLE + '</i> (Carta Jerusalem / University of Haifa, 1987). '
               'Text from <a href="https://www.sefaria.org/Klein_Dictionary">Sefaria</a>, '
               'licensed <a href="https://creativecommons.org/licenses/by-nc/4.0/">CC BY-NC</a>.')


class Command(BaseCommand):
    help = "Import Klein's etymological dictionary (Sefaria export) into library.entry"

    def add_arguments(self, parser):
        parser.add_argument('path', help='klein_export.json from match_klein.py')
        parser.add_argument('--dry-run', action='store_true', help='render and insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        try:
            entries = json.load(open(path, encoding='utf-8'))['entries']
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        t0 = time.time()

        # headword (as Klein's own cross-references spell it) -> the word page, when it has one number
        strongs_of = {e['headword']: e.get('strongs') or [] for e in entries}

        def word_href(headword):
            nums = strongs_of.get(headword) or strongs_of.get(lib.split_homonym(headword)[0]) or []
            return f'/word/hebrew/{int(nums[0][1:])}/' if len(nums) == 1 else None

        rows, links = [], []
        for e in entries:
            word, hom = lib.split_homonym(e['headword'])
            content = e.get('content') or {}
            rows.append((
                lib.KLEIN, e['rid'], e['headword'], lib.base_key(e['headword']), lib.consonants(word), hom,
                (e.get('language_code') or '').strip() or None,
                content.get('morphology') or None,
                lib.first_gloss(content.get('senses')) or None,
                lib.senses_html(content.get('senses'), word_href) or None,
                lib.clean_html(lib.strip_brackets(e.get('notes')), word_href) or None,
                lib.clean_html(e.get('derivatives'), word_href) or None,
                lib.sefaria_link(e['headword']),
                json.dumps({k: e.get(k) for k in ('content', 'notes', 'derivatives', 'alt_headwords', 'language_code')},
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
                    (lib.KLEIN, TITLE, 'Ernest Klein', '1987', 'CC BY-NC', CREDIT_HTML,
                     'https://www.sefaria.org/Klein_Dictionary'))
                cursor.execute('DELETE FROM library.entry WHERE work = %s', (lib.KLEIN,))
                raw = cursor.cursor
                execute_values(raw, """INSERT INTO library.entry (work, source_id, headword, base, cons_key, homonym,
                                           lang_code, morph, gloss, senses_html, etymology_html, derivatives_html,
                                           source_link, raw) VALUES %s""", rows, page_size=1000)
                execute_values(raw, """INSERT INTO library.entry_strongs (strongs, entry_id, method)
                                       SELECT v.sn, e.id, v.method FROM (VALUES %s) AS v(rid, sn, method)
                                       JOIN library.entry e ON e.work = 'klein' AND e.source_id = v.rid
                                       ON CONFLICT DO NOTHING""", links, page_size=2000)
                cursor.execute("""SELECT count(*), count(DISTINCT es.strongs) FROM library.entry_strongs es
                                  JOIN library.entry e ON e.id = es.entry_id WHERE e.work = %s""", (lib.KLEIN,))
                n_links, n_numbers = cursor.fetchone()
            self.stdout.write(f'library.entry: {len(rows):,} Klein entries; {n_links:,} links to {n_numbers:,} '
                              f'Strong\'s numbers ({time.time() - t0:.1f}s)')
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
        if not dry_run:
            from django.core.cache import cache
            cache.delete(lib.HOMONYMS_CACHE_KEY)      # the Homonyms page is built from these links
            cache.delete(lib.LEXICON_MAP_CACHE_KEY)   # the lexicon index marks words Klein has
