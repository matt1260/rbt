"""Make the thumbnails of the signs catalogue (/signs/) that are not made yet; see search/signs.py."""
from django.conf import settings
from django.core.management.base import BaseCommand

from search import signs


class Command(BaseCommand):
    help = 'Make the missing thumbnails of the signs catalogue (video frames, small pictures).'

    def add_arguments(self, parser):
        parser.add_argument('--retry-failed', action='store_true', help='Also retry files that failed in the last day.')
        parser.add_argument('--rebuild', action='store_true', help='Remake every thumbnail.')
        parser.add_argument('--workers', type=int, default=4, help='Files fetched from WordPress at a time (default 4).')

    def handle(self, *args, **options):
        settings.SIGNS_THUMBS_IN_BACKGROUND = False     # this command does the work itself
        signs.invalidate()
        index = signs.get_index()
        if options['rebuild']:
            signs.safe_cache_set(signs.DONE_KEY, {}, None)
            signs.cache.delete_many([signs.THUMB_KEY.format(id=s['id']) for s in index['signs']])
        if options['retry_failed'] or options['rebuild']:
            signs.safe_cache_set(signs.FAILED_KEY, {}, None)
        missing = signs.missing_thumbs(index)
        self.stdout.write(f"{len(index['signs'])} signs, {len(missing)} without a thumbnail")
        made = signs.make_missing_thumbs(index, log=self.stdout.write, workers=options['workers'])
        failed = signs.safe_cache_get(signs.FAILED_KEY, None) or {}
        self.stdout.write(self.style.SUCCESS(f'made {made}; {len(failed)} failed'))
        by_id = index['by_id']
        for sid in failed:
            if sid in by_id:
                self.stdout.write(f"  failed: {by_id[sid]['u']}")
