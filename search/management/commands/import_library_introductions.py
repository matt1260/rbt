"""Load the introductions of Menahem's Mahberet and Radak's Book of Roots into library.page (search/introductions.py).

    manage.py import_library_introductions reports/tier2-2026-12-21/introductions.json [--dry-run]

Both works must be in library.work already (import_library_menahem, import_library_radak). Replaces the two rows.
"""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search import introductions


class Command(BaseCommand):
    help = 'Import the introductions of Menahem and Radak into library.page'

    def add_arguments(self, parser):
        parser.add_argument('path', help='introductions.json from intro_export.py')
        parser.add_argument('--dry-run', action='store_true', help='insert, then roll back')

    def handle(self, path, dry_run=False, **opts):
        try:
            data = json.load(open(path, encoding='utf-8'))
        except (OSError, ValueError) as e:
            raise CommandError(f'cannot read {path}: {e}')
        if set(data) != set(introductions.WORKS):
            raise CommandError(f'expected {sorted(introductions.WORKS)}, found {sorted(data)}')
        with transaction.atomic():
            with connection.cursor() as cursor:
                for work, content in data.items():
                    cursor.execute(
                        """INSERT INTO library.page (work, seq, label, running_head, scan_url, chunks)
                           VALUES (%s, 1, %s, 'Introduction', %s, %s)
                           ON CONFLICT (work, seq) DO UPDATE SET label = EXCLUDED.label, running_head = EXCLUDED.running_head,
                               scan_url = EXCLUDED.scan_url, chunks = EXCLUDED.chunks""",
                        (work, introductions.LABEL, introductions.WORKS[work]['source'], json.dumps(content, ensure_ascii=False)))
                    items = [it for s in content['sections'] for it in s['items']]
                    self.stdout.write(f"{work}: {len(content['sections'])} sections, {sum('q' not in i for i in items)} remarks, "
                                      f"{sum('q' in i for i in items)} quotations")
            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write('dry run: rolled back')
        if not dry_run:
            from django.conf import settings
            cache = settings.CACHES['default']
            table = cache.get('LOCATION') if 'db.DatabaseCache' in cache['BACKEND'] else None
            if table:
                with connection.cursor() as cursor:
                    for w in introductions.WORKS.values():
                        cursor.execute(f'DELETE FROM {connection.ops.quote_name(table)} WHERE cache_key LIKE %s',
                                       (f"%{w['module'].CACHE_PREFIX}{introductions.LABEL}%",))
                    cursor.execute(f'DELETE FROM {connection.ops.quote_name(table)} WHERE cache_key LIKE %s',
                                   ('%sitemap_xml_v%_library_%',))
