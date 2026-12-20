"""One run of the X reply desk: track your replies and followers, scan X, draft replies.

Meant for a Northflank cron job (e.g. every 30-60 minutes) using the web service's image:
    python manage.py outreach_tick
It reads X and drafts; it never posts. Scanning only happens while it is switched on at
/translate/outreach/ (Settings); tracking runs whenever an X handle and token are set.
"""
from django.core.management.base import BaseCommand

from outreach import engine


class Command(BaseCommand):
    help = 'Track, scan and draft for the X reply desk (never posts).'

    def add_arguments(self, parser):
        parser.add_argument('--no-track', action='store_true')
        parser.add_argument('--no-scan', action='store_true')
        parser.add_argument('--no-draft', action='store_true')
        parser.add_argument('--force', action='store_true', help='Scan and draft even if switched off.')

    def handle(self, *args, **opts):
        run = engine.tick(trigger='manual' if opts['force'] else 'cron', do_track=not opts['no_track'],
                          do_scan=not opts['no_scan'], do_draft=not opts['no_draft'])
        self.stdout.write(run.log)
        self.stdout.write(f'posts read {run.posts_read}, new {run.new_candidates}, drafted {run.drafted}, '
                          f'X ${run.x_cost_usd}, Claude ${run.llm_cost_usd}, ok={run.ok}')
