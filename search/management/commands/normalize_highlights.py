"""
Give every NT highlight one spelling (color: blue / color: #ff00aa) so the reader's colour
toggles catch it. See translate/highlight_colours.py for exactly what changes.

    manage.py normalize_highlights                         # dry run: every change, per verse
    manage.py normalize_highlights --book Act --book Rom   # limit to books (nt.book codes)
    manage.py normalize_highlights --apply --backup b.json [--print-backup]
    manage.py normalize_highlights --restore b.json

--apply writes the backup first, then rewrites the verses and their translations in one
transaction (verses edited since the dry run are skipped), re-stamps translations that
matched the old English so nothing is translated again, and clears the reader cache.
Nothing is logged to translation_updates: the wording doesn't change.
"""
import base64
import collections
import gzip

from django.core.management.base import BaseCommand, CommandError

from translate import highlight_colours as hc


class Command(BaseCommand):
    help = 'Normalise NT highlight colours (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--book', action='append', default=[], help='nt.book code (Mat, Act, Rom…); repeatable.')
        parser.add_argument('--apply', action='store_true', help='Write the changes.')
        parser.add_argument('--backup', help='With --apply: write the original rows here first (required).')
        parser.add_argument('--print-backup', action='store_true', help='Also print the backup as gzip+base64 (for remote runs).')
        parser.add_argument('--restore', help='Put back the rows saved in a backup file.')

    def handle(self, *args, **opts):
        if opts['restore']:
            with open(opts['restore'], encoding='utf-8') as f:
                count = hc.restore(f.read())
            self.stdout.write(self.style.SUCCESS(f'Restored {count} verses (and their translations).'))
            return

        items = hc.plan(set(opts['book']) or None)
        totals = collections.Counter()
        for item in items:
            refs = ', '.join(f'{a} → {b}' for a, b in item['changes'])
            t_changed = sum(1 for t in item['translations'] if t['changes'])
            t_restamp = sum(1 for t in item['translations'] if t['restamp'])
            self.stdout.write(f"{item['book']} {item['chapter']}:{item['verse']} ({item['verse_id']}): {refs}"
                              f"  [translations: {t_changed} recoloured, {t_restamp} re-stamped of {len(item['translations'])}]")
            for a, b in item['changes']:
                totals[(a.lower(), b)] += 1
        self.stdout.write('')
        self.stdout.write(f'{len(items)} verses would change:')
        for (a, b), n in totals.most_common():
            self.stdout.write(f'  {n:5d}  {a} → {b}')

        if not opts['apply']:
            self.stdout.write(self.style.WARNING('Dry run. Re-run with --apply --backup <file> to write.'))
            return
        if not opts['backup']:
            raise CommandError('--apply needs --backup <file>.')
        data = hc.backup(items)
        with open(opts['backup'], 'w', encoding='utf-8') as f:
            f.write(data)
        if opts['print_backup']:
            self.stdout.write('BACKUP-GZ-B64 ' + base64.b64encode(gzip.compress(data.encode('utf-8'))).decode('ascii'))
        written, conflicts = hc.apply(items)
        self.stdout.write(self.style.SUCCESS(f'Wrote {len(written)} verses; backup in {opts["backup"]}.'))
        if conflicts:
            self.stdout.write(self.style.WARNING(f'Skipped (edited since the dry run): {", ".join(conflicts)}'))
