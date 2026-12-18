"""
Proofread the Genesis RBT Hebrew literal (genesis.html): את without points, quotation marks,
spacing, dead note markers and a few listed by-hand fixes (translate/genesis_literal_proof.py).

    manage.py proof_genesis_literal                         # dry run: summary + review list
    manage.py proof_genesis_literal --report diff.html      # dry run + before/after page
    manage.py proof_genesis_literal --only 1:28 --show
    manage.py proof_genesis_literal --apply --backup b.json [--print-backup] [--chapters 1-25]
    manage.py proof_genesis_literal --restore b.json

The literal is never translated (the reader always shows it in English), so no translation
changes; --apply updates each verse only where it still holds what was read, in one transaction,
and clears the reader cache of each verse. Nothing is logged to translation_updates.
"""
import base64
import collections
import difflib
import gzip
import html as htmlmod
import json
import re
from datetime import datetime

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from translate.genesis_literal_proof import proof

BACKUP_KIND = 'rbt-genesis-literal-proof-backup'


class Command(BaseCommand):
    help = 'Proofread the Genesis Hebrew literal (dry run unless --apply).'

    def add_arguments(self, parser):
        parser.add_argument('--only', action='append', default=[], help='A verse, e.g. 1:28 (repeatable).')
        parser.add_argument('--chapters', help='Only these chapters, e.g. 1-10 or 7.')
        parser.add_argument('--show', action='store_true', help='Print each changed verse before and after.')
        parser.add_argument('--report', help='Write a before/after HTML page here.')
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--backup', help='With --apply: the original rows are written here first (required).')
        parser.add_argument('--print-backup', action='store_true', help='Also print the backup as gzip+base64.')
        parser.add_argument('--restore', help='Put back the rows saved in a backup file.')

    def handle(self, *args, **opts):
        if opts['restore']:
            with open(opts['restore'], encoding='utf-8') as fh:
                return self._restore(json.load(fh))
        if opts['apply'] and not opts['backup']:
            raise CommandError('--apply needs --backup PATH.')
        chapters = None
        if opts['chapters']:
            m = re.fullmatch(r'(\d+)(?:-(\d+))?', opts['chapters'])
            if not m:
                raise CommandError('--chapters takes N or N-M.')
            chapters = range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)
        only = {tuple(int(x) for x in v.split(':')) for v in opts['only']}

        with connection.cursor() as cur:
            cur.execute('SELECT footnote_id FROM public.genesis_footnotes')
            known = {r[0] for r in cur.fetchall()}
            cur.execute('SELECT id, chapter, verse, html FROM public.genesis ORDER BY chapter, verse')
            rows = cur.fetchall()

        updates, totals, review = [], collections.Counter(), []
        for pk, ch, vs, html in rows:
            if only and (ch, vs) not in only:
                continue
            if chapters is not None and ch not in chapters:
                continue
            r = proof(html, ch, vs, known)
            for item in r.review:
                review.append(f'{ch}:{vs}  {item}')
            if r.html != (html or ''):
                updates.append({'pk': pk, 'chapter': ch, 'verse': vs, 'old': html or '', 'new': r.html,
                                'changes': dict(r.changes)})
                totals.update(r.changes)

        self.stdout.write(f'{len(rows)} verses read; {len(updates)} would change.')
        for k, n in totals.most_common():
            self.stdout.write(f'  {k}: {n}')
        if review:
            self.stdout.write(self.style.WARNING(f'{len(review)} for review:'))
            for line in review:
                self.stdout.write('  ' + line)
        if opts['show']:
            for u in updates:
                self.stdout.write(f"\n{u['chapter']}:{u['verse']} {u['changes']}\n- {u['old']}\n+ {u['new']}")
        if opts['report']:
            self._report(opts['report'], updates, totals, review)
            self.stdout.write(f'Report: {opts["report"]}')
        if not opts['apply']:
            self.stdout.write(self.style.WARNING('Dry run: nothing written.'))
            return
        if not updates:
            self.stdout.write('Nothing to write.')
            return

        backup = {'kind': BACKUP_KIND, 'created': datetime.now().isoformat(timespec='seconds'),
                  'verses': [{'id': u['pk'], 'chapter': u['chapter'], 'verse': u['verse'], 'html': u['old']}
                             for u in updates]}
        with open(opts['backup'], 'w', encoding='utf-8') as fh:
            json.dump(backup, fh, ensure_ascii=False)
        self.stdout.write(f'Backup written: {opts["backup"]} ({len(updates)} verses)')
        if opts['print_backup']:
            blob = base64.b64encode(gzip.compress(json.dumps(backup, ensure_ascii=False).encode('utf-8'))).decode('ascii')
            self.stdout.write('BACKUP-B64-START\n' + blob + '\nBACKUP-B64-END')

        written, skipped = [], []
        with transaction.atomic(), connection.cursor() as cur:
            for u in updates:
                cur.execute('UPDATE public.genesis SET html = %s WHERE id = %s AND html = %s', (u['new'], u['pk'], u['old']))
                (written if cur.rowcount == 1 else skipped).append(u)
        cleared = self._clear({(u['chapter'], u['verse']) for u in written})
        self.stdout.write(self.style.SUCCESS(f'Updated {len(written)} verses; {cleared} cache keys cleared.'))
        if skipped:
            self.stdout.write(self.style.WARNING('Skipped (changed meanwhile): '
                                                 + ', '.join(f"{u['chapter']}:{u['verse']}" for u in skipped)))

    def _clear(self, places):
        from translate.views import _clear_reader_cache
        return sum(len(_clear_reader_cache('Genesis', ch, vs)) for ch, vs in sorted(places))

    def _restore(self, backup):
        if not isinstance(backup, dict) or backup.get('kind') != BACKUP_KIND:
            raise CommandError('Not a Genesis literal proof backup.')
        with transaction.atomic(), connection.cursor() as cur:
            for row in backup['verses']:
                cur.execute('UPDATE public.genesis SET html = %s WHERE id = %s AND chapter = %s AND verse = %s',
                            (row['html'], row['id'], row['chapter'], row['verse']))
        cleared = self._clear({(r['chapter'], r['verse']) for r in backup['verses']})
        self.stdout.write(self.style.SUCCESS(f'Restored {len(backup["verses"])} verses; {cleared} cache keys cleared.'))

    def _report(self, path, updates, totals, review):
        def words(h):
            return re.findall(r'\S+|\s+', htmlmod.unescape(re.sub(r'<[^>]+>', '', h)))

        def diff(a, b):
            out = []
            sm = difflib.SequenceMatcher(None, words(a), words(b), autojunk=False)
            wa, wb = words(a), words(b)
            for op, i1, i2, j1, j2 in sm.get_opcodes():
                if op == 'equal':
                    out.append(htmlmod.escape(''.join(wa[i1:i2])))
                else:
                    if i2 > i1:
                        out.append('<del>' + htmlmod.escape(''.join(wa[i1:i2])).replace(' ', '·') + '</del>')
                    if j2 > j1:
                        out.append('<ins>' + htmlmod.escape(''.join(wb[j1:j2])).replace(' ', '·') + '</ins>')
            return ''.join(out)

        rows = ''.join(
            f'<tr><td class="ref">{u["chapter"]}:{u["verse"]}</td><td>{diff(u["old"], u["new"])}'
            f'<div class="k">{htmlmod.escape(", ".join(f"{k} {n}" for k, n in u["changes"].items()))}</div></td></tr>'
            for u in updates)
        summary = ''.join(f'<li>{htmlmod.escape(k)}: {n}</li>' for k, n in totals.most_common())
        rev = ''.join(f'<li>{htmlmod.escape(x)}</li>' for x in review)
        page = f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>Genesis literal proof</title><style>
body{{font:15px/1.6 Georgia,serif;max-width:1000px;margin:2em auto;color:#222}} td{{vertical-align:top;padding:.5em;border-bottom:1px solid #eee}}
.ref{{font:600 12px system-ui;color:#8a6d3b;white-space:nowrap}} del{{background:#fde2e2;color:#a00}} ins{{background:#dcf5dc;color:#060;text-decoration:none}}
.k{{font:12px system-ui;color:#888}}</style></head><body><h1>Genesis literal: proof pass</h1>
<p>{len(updates)} verses change. Deleted text red, added green; · marks a space.</p><ul>{summary}</ul>
<h2>For review ({len(review)})</h2><ul>{rev}</ul><h2>Changes</h2><table>{rows}</table></body></html>'''
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(page)
