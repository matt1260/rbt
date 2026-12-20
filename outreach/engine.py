"""What one cron run does, in order: track (your account and your replies), expire stale posts,
scan X for new posts, draft replies for the best of them. Every step reads only; nothing posts.

Spend is held under the monthly X budget: a scan stops once this month's estimated X spend
reaches the budget, or today's share of it (budget / days in month) is used up.
"""
import calendar
import math
import threading
from datetime import timedelta
from decimal import Decimal

from django.conf import settings as django_settings
from django.db import close_old_connections, transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from . import drafter, xapi
from .models import AccountSnapshot, Candidate, OutreachSettings, ScanRun, WatchQuery

STALE_AFTER_HOURS = 24          # unreplied drafts older than this (post age) are expired
METRICS_REFRESH_HOURS = 24      # how often your recent replies' likes/replies are re-read
ACCOUNT_CHECK_MINUTES = 60      # how often your follower count is read


# ---------------------------------------------------------------------------
# Time: the site runs with USE_TZ = False and TIME_ZONE = 'UTC', so times are naive UTC and
# "today" is the UTC day. X sends UTC timestamps with a Z; they are stored the same way.

def day_start(now=None):
    return (now or timezone.now()).replace(hour=0, minute=0, second=0, microsecond=0)


def today():
    return timezone.now().date()


def parse_x_time(value):
    dt = parse_datetime(value) if value else None
    if dt is not None and not django_settings.USE_TZ and timezone.is_aware(dt):
        dt = timezone.make_naive(dt, timezone.get_default_timezone())
    return dt


# ---------------------------------------------------------------------------
# Spend

def month_spend():
    start = day_start().replace(day=1)
    agg = ScanRun.objects.filter(started_at__gte=start).aggregate(x=Sum('x_cost_usd'), llm=Sum('llm_cost_usd'))
    return agg['x'] or Decimal('0'), agg['llm'] or Decimal('0')


def today_x_spend():
    start = day_start()
    return ScanRun.objects.filter(started_at__gte=start).aggregate(x=Sum('x_cost_usd'))['x'] or Decimal('0')


def daily_x_budget(settings):
    now = timezone.now()
    return settings.monthly_x_budget_usd / calendar.monthrange(now.year, now.month)[1]


def x_budget_left(settings, run=None):
    """USD of X reads still allowed now (today's share, and the month's)."""
    pending = run.x_cost_usd if run else Decimal('0')
    month_x, _ = month_spend()
    month_left = settings.monthly_x_budget_usd - month_x - pending
    day_left = daily_x_budget(settings) - today_x_spend() - pending
    return min(month_left, day_left)


def _charge(run, settings, page):
    run.posts_read += page.posts_read
    run.users_read += page.users_read
    run.x_cost_usd += page.posts_read * settings.x_post_read_price + page.users_read * settings.x_user_read_price


# ---------------------------------------------------------------------------
# Scoring

def score(post, now=None):
    """Bigger audience, more engagement and fresher posts first."""
    now = now or timezone.now()
    created = parse_x_time(post.get('created_at'))
    age = max(0.0, (now - created).total_seconds() / 3600) if created else 6.0
    a = post['author']
    return round(2.0 * math.log10(a['followers'] + 10) + 3.0 * math.log10(post['likes'] + 1)
                 + 1.0 * math.log10(post['replies'] + 1) + (1.0 if a['verified'] else 0.0) - 0.15 * age, 3)


def _recently_engaged(author_id, days):
    if not author_id or not days:
        return False
    since = timezone.now() - timedelta(days=days)
    return Candidate.objects.filter(author_id=author_id).filter(
        status__in=('drafted', 'opened', 'replied'), found_at__gte=since).exists()


def store_post(post, query=None, source='scan', settings=None, enforce_filters=True):
    """Save one post as a Candidate. Returns (candidate, reason it was passed over or '')."""
    settings = settings or OutreachSettings.load()
    existing = Candidate.objects.filter(x_id=post['id']).first()
    if existing:
        return existing, 'already seen'
    a = post['author']
    reason = ''
    if enforce_filters:
        if settings.x_user_id and a['id'] == settings.x_user_id:
            return None, 'own post'
        if any(kind == 'retweeted' for kind, _ in post.get('referenced') or []):
            return None, 'repost'
        if a['followers'] < settings.min_author_followers:
            reason = f'author has {a["followers"]} followers'
        elif _recently_engaged(a['id'], settings.author_cooldown_days):
            reason = f'replied to @{a["handle"]} in the last {settings.author_cooldown_days} days'
        created = parse_x_time(post.get('created_at'))
        if not reason and created and (timezone.now() - created) > timedelta(hours=settings.max_post_age_hours):
            reason = 'too old'
    c = Candidate.objects.create(
        x_id=post['id'], conversation_id=post.get('conversation_id', ''), author_id=a['id'],
        author_handle=a['handle'], author_name=a['name'][:100], author_followers=a['followers'],
        author_verified=a['verified'], text=post['text'], lang=post.get('lang', ''),
        posted_at=parse_x_time(post.get('created_at')),
        like_count=post['likes'], reply_count=post['replies'], repost_count=post['reposts'],
        quote_count=post['quotes'], query=query, source=source, score=score(post),
        status='skipped' if reason else 'new', skip_reason=f'filter: {reason}' if reason else '',
    )
    return c, reason


# ---------------------------------------------------------------------------
# Steps

def track(settings, run):
    """Your follower count (hourly) and your new replies (matched to drafts, which then count as replied)."""
    if not settings.x_handle:
        run.note('track: no X handle set; skipped')
        return
    now = timezone.now()
    if not settings.x_user_id or not settings.last_account_check or \
            now - settings.last_account_check >= timedelta(minutes=ACCOUNT_CHECK_MINUTES):
        user = xapi.get_user(settings.x_handle)
        run.users_read += 1
        run.x_cost_usd += settings.x_user_read_price
        settings.x_user_id = user['id']
        settings.last_account_check = now
        AccountSnapshot.objects.update_or_create(date=today(), defaults={
            'followers': user['followers'], 'following': user['following'], 'post_count': user['posts']})
        run.note(f'track: {user["followers"]} followers')

    # New posts of yours since the last run: replies to posts on the desk become "replied".
    page = xapi.user_posts(settings.x_user_id, since_id=settings.own_since_id,
                           start_time=None if settings.own_since_id else now - timedelta(days=2), max_results=100)
    _charge(run, settings, page)
    if page.newest_id:
        settings.own_since_id = page.newest_id
    run.replies_matched += _match_replies(page.posts)

    # Once a day, re-read the last week's replies for their likes and replies.
    if not settings.last_metrics_refresh or now - settings.last_metrics_refresh >= timedelta(hours=METRICS_REFRESH_HOURS):
        if Candidate.objects.filter(status='replied', replied_at__gte=now - timedelta(days=7)).exists():
            week = xapi.user_posts(settings.x_user_id, start_time=now - timedelta(days=7), max_results=100)
            _charge(run, settings, week)
            run.replies_matched += _match_replies(week.posts)
        settings.last_metrics_refresh = now
    settings.save()


def _match_replies(posts):
    matched = 0
    for p in posts:
        targets = [rid for kind, rid in p.get('referenced') or [] if kind == 'replied_to']
        if not targets:
            continue
        c = Candidate.objects.filter(x_id__in=targets).first()
        if not c:
            continue
        newly = c.status != 'replied'
        c.status = 'replied'
        c.my_reply_id = p['id']
        c.my_reply_text = p['text']
        c.replied_at = c.replied_at or parse_x_time(p.get('created_at')) or timezone.now()
        c.reply_likes, c.reply_replies = p['likes'], p['replies']
        c.reply_reposts, c.reply_impressions = p['reposts'], p.get('impressions') or 0
        c.metrics_updated_at = timezone.now()
        c.save()
        matched += newly
    return matched


def expire():
    cutoff = timezone.now() - timedelta(hours=STALE_AFTER_HOURS)
    return Candidate.objects.filter(status__in=('new', 'drafted', 'approved', 'failed'), posted_at__lt=cutoff).update(status='expired')


def scan(settings, run):
    queries = list(WatchQuery.objects.filter(active=True).order_by('last_scanned_at')[:settings.queries_per_tick])
    if not queries:
        run.note('scan: no active searches')
    for q in queries:
        expected = settings.posts_per_query * settings.x_post_read_price + settings.posts_per_query * settings.x_user_read_price
        if x_budget_left(settings, run) < expected:
            run.note(f'scan: X budget reached for today/month; stopped before "{q.label}"')
            break
        page = xapi.search_recent(q.query, since_id=q.since_id, max_results=settings.posts_per_query)
        _charge(run, settings, page)
        new = 0
        for post in page.posts:
            c, reason = store_post(post, query=q, settings=settings)
            if c and not reason and c.found_at >= run.started_at:
                new += 1
        q.since_id = page.newest_id or q.since_id
        q.last_scanned_at = timezone.now()
        q.total_found += page.posts_read
        q.save(update_fields=['since_id', 'last_scanned_at', 'total_found'])
        run.new_candidates += new
        run.note(f'scan: "{q.label}" read {page.posts_read}, kept {new}')


def drafts_today():
    start = day_start()
    return Candidate.objects.filter(drafted_at__gte=start).count()


def draft_one(candidate, settings, run=None):
    """Draft (or redraft) one candidate and save the result. Returns the candidate."""
    try:
        result = drafter.draft(candidate, settings)
    except drafter.DraftError as exc:
        candidate.status, candidate.draft_error = 'failed', str(exc)[:2000]
        candidate.save(update_fields=['status', 'draft_error'])
        if run:
            run.note(f'draft: {candidate.x_id} failed: {exc}')
        return candidate
    candidate.draft_model = result['model']
    candidate.draft_cost_usd += result['cost']
    candidate.drafted_at = timezone.now()
    candidate.draft_error = ''
    if result['decision'] == 'skip':
        candidate.status, candidate.skip_reason = 'skipped', f'drafter: {result["skip_reason"]}'
    else:
        candidate.status = 'drafted'
        candidate.draft_text, candidate.draft_angle, candidate.draft_hook = result['reply'], result['angle'], result['hook']
        candidate.draft_refs = result['refs']
    candidate.save()
    if run:
        run.llm_cost_usd += result['cost']
        run.drafted += result['decision'] == 'reply'
        run.note(f'draft: {candidate.x_id} {result["decision"]} (${result["cost"]})')
    return candidate


def draft_batch(settings, run):
    room = settings.daily_draft_cap - drafts_today()
    if room <= 0:
        run.note('draft: daily draft cap reached')
        return
    for c in Candidate.objects.filter(status='new').order_by('-score')[:room]:
        with transaction.atomic():
            claimed = Candidate.objects.filter(pk=c.pk, status='new').update(status='drafting')
        if claimed:
            c.status = 'drafting'
            draft_one(c, settings, run)


def tick(trigger='cron', do_scan=True, do_draft=True, do_track=True):
    """One run of the whole job. Returns the ScanRun."""
    settings = OutreachSettings.load()
    run = ScanRun.objects.create(trigger=trigger)
    try:
        if do_track and xapi.configured():
            try:
                track(settings, run)
            except xapi.XError as exc:
                run.note(f'track: {exc}')
        run.note(f'expire: {expire()} stale')
        if not settings.scanning_enabled and trigger == 'cron':
            run.note('scanning is switched off')
        else:
            if do_scan:
                if not xapi.configured():
                    run.note('scan: X_BEARER_TOKEN is not set')
                else:
                    scan(settings, run)
            if do_draft:
                if not drafter.configured():
                    run.note('draft: ANTHROPIC_API_KEY is not set')
                else:
                    draft_batch(settings, run)
    except xapi.XError as exc:
        run.ok = False
        run.note(f'error: {exc}')
    except Exception as exc:  # noqa: BLE001 - the run is logged, the cron job must not crash-loop
        run.ok = False
        run.note(f'error: {type(exc).__name__}: {exc}')
        raise
    finally:
        run.finished_at = timezone.now()
        run.save()
    return run


# ---------------------------------------------------------------------------
# Background work for the dashboard (gunicorn's 60 s timeout is too short to wait on Claude)

def running_tick():
    return ScanRun.objects.filter(finished_at__isnull=True, started_at__gte=timezone.now() - timedelta(minutes=15)).exists()


def in_background(fn, *args, **kwargs):
    def go():
        close_old_connections()
        try:
            fn(*args, **kwargs)
        finally:
            close_old_connections()
    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t
