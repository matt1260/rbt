"""
Put the Genesis footnotes (public.genesis_footnotes) into the house form, and proofread them.

    manage.py tidy_genesis_footnotes                          # dry run: summary only
    manage.py tidy_genesis_footnotes --proofread              # dry run including the corrections
    manage.py tidy_genesis_footnotes --only 1-1-1 --show      # one note, before/after
    manage.py tidy_genesis_footnotes --proofread --apply --backup b.json [--print-backup]
    manage.py tidy_genesis_footnotes --restore b.json
    manage.py tidy_genesis_footnotes --proofread --chapters 1-10 --apply --backup b.json --print-backup

--chapters runs a batch (a remote exec session ends long before all 50 chapters are done).

The form is translate/footnote_cleanup.normalize() (markup only; a note whose wording it
would change is skipped and listed); --proofread adds translate/footnote_proofread
(listed spelling, citation and typography corrections). --apply writes the backup first,
then updates every changed note in one transaction, only where it still holds what was read
(a note edited meanwhile is skipped), keeps the translations of markup-only changes current
(their source_hash moves to the new English; their own HTML is left as it is: cleaning
~15k translations would tie up the app's CPU for many minutes), and clears the reader cache of each note's verse.
Nothing is logged to translation_updates (it feeds the public updates page).
"""
import base64
import collections
import gzip
import json
import re
from datetime import datetime

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from search.models import VerseTranslation
from translate.footnote_cleanup import _letters, normalize
from search.translation_utils import source_fingerprint
from translate.footnote_maintenance import translation_keys
from translate.footnote_proofread import proofread

ID_RE = re.compile(r'^(\d+)-(\d+)[a-z]?-')


def place(footnote_id):
    """(chapter, verse) of a Genesis note id like 1-4-15b, or None."""
    m = ID_RE.match(footnote_id or '')
    return (int(m.group(1)), int(m.group(2))) if m else None


class Command(BaseCommand):
    help = 'Put the Genesis footnotes into the house form (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--proofread', action='store_true', help='Also apply the listed proofreading corrections.')
        parser.add_argument('--only', action='append', default=[], help='A footnote id (repeatable).')
        parser.add_argument('--chapters', help='Only notes of these chapters, e.g. 1-10 or 7.')
        parser.add_argument('--show', action='store_true', help='Print each changed note before and after.')
        parser.add_argument('--apply', action='store_true', help='Write the changes.')
        parser.add_argument('--backup', help='With --apply: write the original rows here first (required).')
        parser.add_argument('--print-backup', action='store_true', help='Also print the backup as gzip+base64.')
        parser.add_argument('--restore', help='Put back the rows saved in a backup file.')

    def handle(self, *args, **opts):
        if opts['restore']:
            with open(opts['restore'], encoding='utf-8') as fh:
                self._restore(json.load(fh))
            return
        if opts['apply'] and not opts['backup']:
            raise CommandError('--apply needs --backup PATH (the original rows are saved there first).')

        chapters = None
        if opts['chapters']:
            m = re.fullmatch(r'(\d+)(?:-(\d+))?', opts['chapters'])
            if not m:
                raise CommandError('--chapters takes N or N-M.')
            chapters = range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)
        plan = self._plan(opts['only'], opts['proofread'], chapters)
        self._summary(plan, opts['show'])
        if not opts['apply']:
            self.stdout.write(self.style.WARNING('Dry run: nothing written. Add --apply --backup PATH to write.'))
            return
        if not plan['updates']:
            self.stdout.write('Nothing to write.')
            return

        backup = {'kind': 'rbt-genesis-footnote-backup', 'created': datetime.now().isoformat(timespec='seconds'),
                  'footnotes': [{'id': u['pk'], 'footnote_id': u['fid'], 'footnote_html': u['old']} for u in plan['updates']],
                  'translations': [{'pk': t['pk'], 'footnote_text': t['old_text'], 'source_hash': t['old_hash']}
                                   for t in plan['translations']]}
        with open(opts['backup'], 'w', encoding='utf-8') as fh:
            json.dump(backup, fh, ensure_ascii=False)
        self.stdout.write(f'Backup written: {opts["backup"]} ({len(backup["footnotes"])} notes, '
                          f'{len(backup["translations"])} translations)')
        if opts['print_backup']:
            blob = base64.b64encode(gzip.compress(json.dumps(backup, ensure_ascii=False).encode('utf-8'))).decode('ascii')
            self.stdout.write('BACKUP-B64-START\n' + blob + '\nBACKUP-B64-END')

        written, skipped = 0, []
        with transaction.atomic():
            with connection.cursor() as cur:
                for u in plan['updates']:
                    cur.execute('UPDATE public.genesis_footnotes SET footnote_html = %s WHERE id = %s AND footnote_html = %s',
                                (u['new'], u['pk'], u['old']))
                    if cur.rowcount == 1:
                        written += 1
                    else:
                        skipped.append(u['fid'])
            moved = {t['pk'] for t in plan['translations'] if t['fid'] not in skipped}
            for t in plan['translations']:
                if t['pk'] in moved:
                    VerseTranslation.objects.filter(pk=t['pk']).update(source_hash=t['new_hash'])
        cleared = self._clear({place(u['fid']) for u in plan['updates'] if u['fid'] not in skipped} - {None})
        self.stdout.write(self.style.SUCCESS(
            f'Updated {written} notes and {len(moved)} translations; {cleared} cache keys cleared.'))
        if skipped:
            self.stdout.write(self.style.WARNING(f'Skipped (changed while running): {", ".join(skipped)}'))

    # ------------------------------------------------------------------ plan
    def _plan(self, only, do_proofread, chapters=None):
        with connection.cursor() as cur:
            cur.execute('SELECT id, footnote_id, footnote_html FROM public.genesis_footnotes ORDER BY id')
            rows = cur.fetchall()
        plan = {'notes': len(rows), 'updates': [], 'wording': [], 'review': [], 'translations': [],
                'changes': collections.Counter(), 'corrections': collections.Counter()}
        markup_only = {}
        for pk, fid, html in rows:
            if only and fid not in only:
                continue
            if chapters is not None and (place(fid) or (None,))[0] not in chapters:
                continue
            old = html or ''
            result = normalize(old)
            if result.text_changed:
                plan['wording'].append(fid)
                continue
            new = result.html
            for c in result.changes:
                plan['changes'][re.sub(r' \(\d+\)$', '', c)] += 1
            if result.review:
                plan['review'].append((fid, result.review))
            corrections = collections.Counter()
            if do_proofread:
                proofed, corrections = proofread(new)
                if corrections:
                    second = normalize(proofed)
                    new = second.html
                    plan['corrections'].update(corrections)
            if new == old:
                continue
            plan['updates'].append({'pk': pk, 'fid': fid, 'old': old, 'new': new, 'corrections': dict(corrections)})
            if _letters(old) == _letters(new):
                markup_only[fid] = (source_fingerprint(old), source_fingerprint(new))
        # Translations follow a markup-only change (same wording); a corrected note's don't.
        keys = {key: fid for fid in markup_only for key in translation_keys('Gen', fid)}
        for pk, key, text, old_hash in VerseTranslation.objects.filter(footnote_id__in=list(keys)) \
                .exclude(footnote_text__isnull=True).values_list('pk', 'footnote_id', 'footnote_text', 'source_hash'):
            before, after = markup_only[keys[key]]
            if old_hash == before:
                plan['translations'].append({'pk': pk, 'fid': keys[key], 'old_text': text, 'new_text': text,
                                             'old_hash': old_hash, 'new_hash': after})
        return plan

    def _summary(self, plan, show):
        self.stdout.write(f'{plan["notes"]} Genesis notes; {len(plan["updates"])} would change; '
                          f'{len(plan["translations"])} translations would be kept current.')
        for kind, n in plan['changes'].most_common():
            self.stdout.write(f'  {n:5}  {kind}')
        if plan['corrections']:
            self.stdout.write('Proofreading:')
            for kind, n in plan['corrections'].most_common():
                self.stdout.write(f'  {n:5}  {kind}')
        if plan['wording']:
            self.stdout.write(self.style.WARNING(f'Left alone (the clean-up would change their wording): {", ".join(plan["wording"])}'))
        for fid, review in plan['review']:
            self.stdout.write(f'Review {fid}: {"; ".join(review)}')
        if show:
            for u in plan['updates']:
                self.stdout.write(f'\n=== {u["fid"]} {u["corrections"] or ""}\n--- before\n{u["old"]}\n--- after\n{u["new"]}')

    # ------------------------------------------------------------------ cache / restore
    def _clear(self, places):
        from translate.views import _clear_reader_cache
        return sum(len(_clear_reader_cache('Genesis', ch, vs)) for ch, vs in sorted(places))

    def _restore(self, backup):
        if not isinstance(backup, dict) or backup.get('kind') != 'rbt-genesis-footnote-backup':
            raise CommandError('Not a Genesis footnote backup.')
        with transaction.atomic():
            with connection.cursor() as cur:
                for row in backup['footnotes']:
                    cur.execute('UPDATE public.genesis_footnotes SET footnote_html = %s WHERE id = %s AND footnote_id = %s',
                                (row['footnote_html'], row['id'], row['footnote_id']))
            for t in backup.get('translations', []):
                VerseTranslation.objects.filter(pk=t['pk']).update(footnote_text=t['footnote_text'], source_hash=t['source_hash'])
        cleared = self._clear({place(r['footnote_id']) for r in backup['footnotes']} - {None})
        self.stdout.write(self.style.SUCCESS(
            f'Restored {len(backup["footnotes"])} notes and {len(backup.get("translations", []))} translations; '
            f'{cleared} cache keys cleared.'))
