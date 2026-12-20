"""Staff dashboard for the X reply desk: /translate/outreach/.

Tabs: Queue (drafts to read, edit and post), Replied (outcomes), Skipped, Searches, Runs, Settings.
"Reply on X" opens X's own compose screen with the draft filled in; Matt presses Post there.
"""
import json
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError
from django.db.models import Avg, Case, Count, IntegerField, Q, Sum, Value, When
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import drafter, engine, xapi
from .models import AccountSnapshot, Candidate, OutreachSettings, ScanRun, WatchQuery

NOT_READY = 'The reply desk tables are not on this database yet: run  python manage.py migrate outreach'

STARTER_QUERIES = [
    ('Mistranslation claims',
     '("Bible mistranslated" OR (mistranslation Bible) OR "the Hebrew actually says" OR "in the original Greek" '
     'OR "the original Hebrew") -is:retweet lang:en', ''),
    ('Genesis 1 / creation', '("Genesis 1" OR "Gen 1:1" OR "in the beginning God") -is:retweet lang:en', ''),
    ('John 1:1 / the Word', '("John 1:1" OR "the Word was God") -is:retweet lang:en', ''),
    ('Elohim / "Let us make"', '(Elohim OR "let us make man" OR "God is plural") -is:retweet lang:en', ''),
    ("Eve / Adam's rib", '("Adam\'s rib" OR "Eve was created" OR "Eve was made" OR "name Eve") -is:retweet lang:en',
     'RBT renders the name Eve (חוה) as "She Who Shows Forth", from the verb "to show forth".'),
    ('Lilith / Isaiah 34:14', '((Lilith Bible) OR "Isaiah 34:14") -is:retweet lang:en',
     'RBT article on Isaiah 34:14 treats it as an evidence study (peoples vs. creatures) and leaves the '
     'reading open; do not claim certainty either way.'),
    ('Queen of Heaven', '("Queen of Heaven" (Bible OR Jeremiah OR Mary)) -is:retweet lang:en', ''),
]


def staff_only(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_staff:
            return HttpResponseForbidden('Staff only.')
        return view(request, *args, **kwargs)
    return wrapper


def compose_url(c):
    return 'https://x.com/intent/post?' + urlencode({'in_reply_to': c.x_id, 'text': c.draft_text})


def as_dict(c):
    return {
        'id': c.id, 'x_id': c.x_id, 'status': c.status, 'status_label': c.get_status_display(),
        'author_handle': c.author_handle, 'author_name': c.author_name, 'author_followers': c.author_followers,
        'author_verified': c.author_verified, 'text': c.text, 'post_url': c.post_url,
        'posted_at': c.posted_at.isoformat() if c.posted_at else None,
        'likes': c.like_count, 'replies': c.reply_count, 'reposts': c.repost_count, 'score': c.score,
        'query': c.query.label if c.query_id and c.query else ('pasted link' if c.source == 'manual' else ''),
        'draft_text': c.draft_text, 'draft_angle': c.draft_angle, 'draft_hook': c.draft_hook,
        'draft_refs': c.draft_refs, 'draft_error': c.draft_error, 'skip_reason': c.skip_reason,
        'draft_cost': str(c.draft_cost_usd), 'draft_model': c.draft_model,
        'x_length': drafter.x_length(c.draft_text), 'compose_url': compose_url(c) if c.draft_text else '',
        'my_reply_url': c.my_reply_url, 'reply_likes': c.reply_likes, 'reply_replies': c.reply_replies,
        'reply_impressions': c.reply_impressions,
        'approved_at': c.approved_at.isoformat() if c.approved_at else None,
        'replied_at': c.replied_at.isoformat() if c.replied_at else None,
    }


# ---------------------------------------------------------------------------
# Setup

def setup_problems(settings):
    """What stops the desk working, in the order to fix it."""
    out = []
    if not xapi.configured():
        out.append({'blocks_scan': True, 'text': 'X_BEARER_TOKEN is not set on the server. Get a bearer token from your '
                    'app in the X Developer Console (with pay-per-use credits) and add it to the rbt-app service\'s '
                    'environment in Northflank (and to the cron job).'})
    if not WatchQuery.objects.filter(active=True).exists():
        out.append({'blocks_scan': True, 'text': 'There are no active searches. Add some on the Searches tab '
                    '("Add starter searches" gives you seven to edit).'})
    if not drafter.configured():
        out.append({'blocks_scan': False, 'text': 'ANTHROPIC_API_KEY is not set on the server, so posts are found but '
                    'no replies are drafted. Add a key with credits to the rbt-app environment.'})
    if not settings.x_handle:
        out.append({'blocks_scan': False, 'text': 'Your X handle is not set (Settings), so followers and your posted '
                    'replies are not tracked.'})
    if not settings.scanning_enabled:
        out.append({'blocks_scan': False, 'text': 'Scanning is switched off, so the cron job does nothing on its own '
                    '("Scan now" still works).'})
    return out


def run_problem(run):
    """The line of a run's log worth showing in the top bar, if any."""
    if not run:
        return ''
    for line in run.log.splitlines():
        if any(k in line for k in ('not set', 'error', 'budget', 'refused', 'rate limit', 'no active', 'cap reached')):
            return line
    return ''


# ---------------------------------------------------------------------------
# Monitoring

def _snapshot_on_or_before(day):
    return AccountSnapshot.objects.filter(date__lte=day).order_by('-date').first()


def stats(settings):
    now = timezone.now()
    today = engine.today()
    day_start = engine.day_start()
    replied = Candidate.objects.filter(status='replied')
    r7 = replied.filter(replied_at__gte=now - timedelta(days=7))
    r30 = replied.filter(replied_at__gte=now - timedelta(days=30))

    latest = AccountSnapshot.objects.order_by('-date').first()
    def gain(days):
        old = _snapshot_on_or_before(today - timedelta(days=days))
        if not latest or not old or old.date == latest.date:
            return None
        return latest.followers - old.followers
    gain7, gain30 = gain(7), gain(30)
    n30 = r30.count()
    # Followers gained per 100 replies over the last 30 days, or since the first snapshot if newer.
    base = _snapshot_on_or_before(today - timedelta(days=30)) or \
        AccountSnapshot.objects.filter(date__gte=today - timedelta(days=30)).order_by('date').first()
    follows_per_reply, conversion_since = None, None
    if latest and base and base.date < latest.date:
        n_since = replied.filter(replied_at__gte=datetime.combine(base.date, datetime.min.time())).count()
        if n_since:
            follows_per_reply = round(100 * (latest.followers - base.followers) / n_since, 1)
            conversion_since = (base.date, n_since)

    agg30 = r30.aggregate(likes=Avg('reply_likes'), impressions=Avg('reply_impressions'))
    answered30 = r30.filter(reply_replies__gt=0).count()
    month_x, month_llm = engine.month_spend()

    # 30-day series
    series = []
    snaps = {s.date: s.followers for s in AccountSnapshot.objects.filter(date__gte=today - timedelta(days=29))}
    per_day = {}
    for d in r30.values_list('replied_at', flat=True):
        k = d.date()
        per_day[k] = per_day.get(k, 0) + 1
    for i in range(29, -1, -1):
        d = today - timedelta(days=i)
        series.append({'date': d.isoformat(), 'label': d.strftime('%-d %b'), 'replies': per_day.get(d, 0),
                       'followers': snaps.get(d)})
    max_replies = max([s['replies'] for s in series] + [settings.daily_reply_goal, 1])
    known = [s['followers'] for s in series if s['followers'] is not None]
    lo, hi = (min(known), max(known)) if known else (0, 1)
    points = []
    for i, s in enumerate(series):
        s['x'] = i * 20 + 3
        s['bar'] = round(100 * s['replies'] / max_replies)
        s['bar_y'] = 120 - s['bar']
        if s['followers'] is not None:
            points.append(f"{s['x'] + 7},{118 - round(96 * (s['followers'] - lo) / max(hi - lo, 1))}")

    last = ScanRun.objects.order_by('-started_at').first()
    return {
        'replies_today': replied.filter(replied_at__gte=day_start).count(),
        'goal': settings.daily_reply_goal,
        'waiting': Candidate.objects.filter(status__in=('drafted', 'approved', 'opened')).count(),
        'approved': Candidate.objects.filter(status='approved').count(),
        'drafts_today': engine.drafts_today(), 'draft_cap': settings.daily_draft_cap,
        'followers': latest.followers if latest else None, 'gain7': gain7, 'gain30': gain30,
        'replies7': r7.count(), 'replies30': n30, 'follows_per_reply': follows_per_reply,
        'conversion_since': conversion_since, 'goal_y': 120 - round(100 * settings.daily_reply_goal / max_replies),
        'avg_likes': round(agg30['likes'] or 0, 1), 'avg_impressions': round(agg30['impressions'] or 0),
        'answered_pct': round(100 * answered30 / n30) if n30 else None,
        'month_x': month_x, 'month_llm': month_llm, 'x_budget': settings.monthly_x_budget_usd,
        'x_budget_pct': min(100, round(100 * month_x / settings.monthly_x_budget_usd)) if settings.monthly_x_budget_usd else 0,
        'series': series, 'line_points': ' '.join(points) if len(points) > 1 else '', 'followers_lo': lo, 'followers_hi': hi,
        'last_run': last, 'running': engine.running_tick(),
        'checks': {'x': xapi.configured(), 'claude': drafter.configured(), 'handle': bool(settings.x_handle)},
        'last_problem': run_problem(last),
        'last_summary': (f'read {last.posts_read} posts, kept {last.new_candidates}, drafted {last.drafted}'
                         if last and last.finished_at else ''),
    }


def query_table():
    rows = WatchQuery.objects.annotate(
        found=Count('candidates'),
        kept=Count('candidates', filter=~Q(candidates__skip_reason__startswith='filter:')),
        drafted=Count('candidates', filter=Q(candidates__drafted_at__isnull=False) & ~Q(candidates__status='skipped')),
        model_skips=Count('candidates', filter=Q(candidates__skip_reason__startswith='drafter:')),
        replied=Count('candidates', filter=Q(candidates__status='replied')),
        likes=Avg('candidates__reply_likes', filter=Q(candidates__status='replied')),
    ).order_by('label')
    return rows


# ---------------------------------------------------------------------------
# Page

QUEUE = ('new', 'drafting', 'drafted', 'approved', 'opened', 'failed')
# Approved first (in the order approved), then drafts by score; posts sent to compose last.
QUEUE_ORDER = Case(When(status='approved', then=Value(0)), When(status='opened', then=Value(2)), default=Value(1),
                   output_field=IntegerField())

TAB_LABELS = [('queue', 'Queue'), ('replied', 'Replied'), ('skipped', 'Skipped'), ('searches', 'Searches'),
              ('runs', 'Runs'), ('settings', 'Settings')]
TABS = tuple(t for t, _ in TAB_LABELS)
SKIP_VIEWS = [('drafter', 'Skipped by the drafter'), ('mine', 'Skipped by you'), ('filter', 'Filtered out'),
              ('expired', 'Expired'), ('all', 'All')]


@staff_only
@require_GET
def dashboard(request):
    tab = request.GET.get('tab') if request.GET.get('tab') in TABS else 'queue'
    try:
        settings = OutreachSettings.load()
    except DatabaseError:
        return render(request, 'outreach/dashboard.html', {'not_ready': NOT_READY})
    ctx = {'tab': tab, 'settings': settings, 'stats': stats(settings), 'models': drafter.MODELS,
           'problems': setup_problems(settings),
           'efforts': [e for e, _ in OutreachSettings.EFFORTS]}
    if tab == 'queue':
        ctx['items'] = [as_dict(c) for c in Candidate.objects.filter(
            status__in=QUEUE).select_related('query').order_by(QUEUE_ORDER, 'approved_at', '-score')[:100]]
    elif tab == 'replied':
        ctx['items'] = [as_dict(c) for c in Candidate.objects.filter(status='replied')
                        .select_related('query').order_by('-replied_at')[:200]]
    elif tab == 'skipped':
        show = request.GET.get('show', 'drafter')
        qs = Candidate.objects.filter(status__in=('skipped', 'expired')).select_related('query').order_by('-found_at')
        if show == 'drafter':
            qs = qs.filter(skip_reason__startswith='drafter:')
        elif show == 'mine':
            qs = qs.exclude(skip_reason__startswith='drafter:').exclude(skip_reason__startswith='filter:').filter(status='skipped')
        elif show == 'filter':
            qs = qs.filter(skip_reason__startswith='filter:')
        elif show == 'expired':
            qs = qs.filter(status='expired')
        ctx['show'] = show
        ctx['items'] = [as_dict(c) for c in qs[:200]]
    elif tab == 'searches':
        ctx['queries'] = query_table()
    elif tab == 'runs':
        ctx['runs'] = ScanRun.objects.all()[:60]
    ctx['items_json'] = ctx.get('items', [])
    ctx['tab_labels'] = TAB_LABELS
    ctx['skip_views'] = SKIP_VIEWS
    return render(request, 'outreach/dashboard.html', ctx)


# ---------------------------------------------------------------------------
# Candidate actions (JSON)

def _body(request):
    try:
        return json.loads(request.body or b'{}')
    except ValueError:
        return {}


@staff_only
@require_GET
def candidate_state(request, pk):
    return JsonResponse(as_dict(get_object_or_404(Candidate, pk=pk)))


@staff_only
@require_POST
def candidate_action(request, pk, action):
    c = get_object_or_404(Candidate, pk=pk)
    data = _body(request)
    now = timezone.now()
    if action == 'save':
        c.draft_text = (data.get('text') or '').strip()
        if c.status in ('new', 'failed'):
            c.status = 'drafted'
        c.save(update_fields=['draft_text', 'status'])
    elif action == 'approve':
        c.draft_text = (data.get('text') or c.draft_text).strip()
        if not c.draft_text:
            return JsonResponse({'error': 'Nothing to approve: the draft is empty.'}, status=400)
        c.status, c.approved_at = 'approved', now
        c.save(update_fields=['draft_text', 'status', 'approved_at'])
    elif action == 'unapprove':
        c.status, c.approved_at = 'drafted', None
        c.save(update_fields=['status', 'approved_at'])
    elif action == 'opened':
        c.draft_text = (data.get('text') or c.draft_text).strip()
        c.status, c.opened_at = 'opened', now
        c.save(update_fields=['draft_text', 'status', 'opened_at'])
    elif action == 'replied':
        reply_id = xapi.post_id_from_url(data.get('reply_url') or '')
        c.status, c.replied_at = 'replied', c.replied_at or now
        if reply_id:
            c.my_reply_id = reply_id
        c.my_reply_text = c.my_reply_text or c.draft_text
        c.save()
    elif action == 'skip':
        c.status, c.skip_reason = 'skipped', ('mine: ' + (data.get('reason') or 'not worth it'))[:300]
        c.save(update_fields=['status', 'skip_reason'])
    elif action == 'restore':
        c.status, c.skip_reason = ('drafted' if c.draft_text else 'new'), ''
        c.save(update_fields=['status', 'skip_reason'])
    elif action == 'redraft':
        if not drafter.configured():
            return JsonResponse({'error': 'ANTHROPIC_API_KEY is not set.'}, status=400)
        if c.status == 'drafting':
            return JsonResponse({'error': 'Already drafting.'}, status=409)
        c.redraft_note = (data.get('note') or '')[:500]
        c.status = 'drafting'
        c.save(update_fields=['redraft_note', 'status'])
        engine.in_background(engine.draft_one, c, OutreachSettings.load())
    else:
        return JsonResponse({'error': 'Unknown action.'}, status=400)
    return JsonResponse(as_dict(c))


@staff_only
@require_POST
def bulk(request):
    """Approve, unapprove or skip several drafts at once: {action, items: [{id, text}], reason}."""
    data = _body(request)
    action = data.get('action')
    if action not in ('approve', 'unapprove', 'skip'):
        return JsonResponse({'error': 'Unknown action.'}, status=400)
    texts = {}
    for item in data.get('items') or []:
        try:
            texts[int(item.get('id'))] = (item.get('text') or '').strip()
        except (TypeError, ValueError, AttributeError):
            continue
    now = timezone.now()
    done, refused = [], []
    for c in Candidate.objects.filter(pk__in=texts, status__in=('drafted', 'approved', 'failed', 'new')):
        if action == 'approve':
            c.draft_text = texts[c.pk] or c.draft_text
            if not c.draft_text:
                refused.append(c.pk)
                continue
            c.status, c.approved_at = 'approved', c.approved_at or now
        elif action == 'unapprove':
            if c.status != 'approved':
                continue
            c.status, c.approved_at = 'drafted', None
        else:
            if texts[c.pk]:
                c.draft_text = texts[c.pk]
            c.status, c.skip_reason = 'skipped', ('mine: ' + (data.get('reason') or 'not worth it'))[:300]
        c.save()
        done.append(as_dict(c))
    return JsonResponse({'items': done, 'refused': refused})


@staff_only
@require_POST
def add_post(request):
    """Paste a post's link: fetch it (one X read) and draft a reply, skipping the scan filters."""
    data = _body(request)
    post_id = xapi.post_id_from_url(data.get('url') or '')
    if not post_id:
        return JsonResponse({'error': 'That is not an x.com post link.'}, status=400)
    existing = Candidate.objects.filter(x_id=post_id).first()
    if existing and existing.status != 'expired':
        return JsonResponse(as_dict(existing))
    if not xapi.configured():
        return JsonResponse({'error': 'X_BEARER_TOKEN is not set.'}, status=400)
    settings = OutreachSettings.load()
    run = ScanRun.objects.create(trigger='paste')
    try:
        page = xapi.get_post(post_id)
    except xapi.XError as exc:
        run.ok, run.finished_at = False, timezone.now()
        run.note(str(exc))
        run.save()
        return JsonResponse({'error': str(exc)}, status=502)
    engine._charge(run, settings, page)
    run.finished_at = timezone.now()
    run.note(f'paste: {post_id}')
    run.save()
    if not page.posts:
        return JsonResponse({'error': 'X returned no post for that link (deleted or protected?).'}, status=404)
    if existing:
        existing.delete()
    c, _ = engine.store_post(page.posts[0], source='manual', settings=settings, enforce_filters=False)
    if drafter.configured():
        c.status = 'drafting'
        c.save(update_fields=['status'])
        engine.in_background(engine.draft_one, c, settings)
    return JsonResponse(as_dict(c))


@staff_only
@require_POST
def scan_now(request):
    if engine.running_tick():
        return JsonResponse({'error': 'A run is already going.'}, status=409)
    problems = setup_problems(OutreachSettings.load())
    blocking = [p['text'] for p in problems if p['blocks_scan']]
    if blocking:
        return JsonResponse({'error': 'Scanning can\'t start yet:\n\n• ' + '\n• '.join(blocking)}, status=400)
    run_before = ScanRun.objects.order_by('-id').values_list('id', flat=True).first() or 0
    engine.in_background(engine.tick, trigger='manual')
    return JsonResponse({'ok': True, 'after': run_before,
                         'warning': ' '.join(p['text'] for p in problems if not p['blocks_scan'])})


@staff_only
@require_GET
def run_status(request):
    """The newest run after ?after=<id>: whether it has finished, and its log."""
    try:
        after = int(request.GET.get('after', 0))
    except ValueError:
        after = 0
    r = ScanRun.objects.filter(id__gt=after).order_by('-id').first()
    if not r:
        return JsonResponse({'started': False})
    return JsonResponse({'started': True, 'finished': bool(r.finished_at), 'ok': r.ok, 'log': r.log,
                         'posts_read': r.posts_read, 'new': r.new_candidates, 'drafted': r.drafted})


# ---------------------------------------------------------------------------
# Searches and settings (forms)

@staff_only
@require_POST
def save_query(request):
    pk = request.POST.get('id')
    q = get_object_or_404(WatchQuery, pk=pk) if pk else WatchQuery()
    if request.POST.get('toggle'):
        q.active = not q.active
        q.save(update_fields=['active'])
        return redirect('/translate/outreach/?tab=searches')
    label, query = request.POST.get('label', '').strip(), request.POST.get('query', '').strip()
    if not label or not query:
        messages.error(request, 'A search needs a name and a query.')
        return redirect('/translate/outreach/?tab=searches')
    if len(query) > 512:
        messages.error(request, 'X search queries are limited to 512 characters.')
        return redirect('/translate/outreach/?tab=searches')
    if q.pk and q.query != query:
        q.since_id = ''
    q.label, q.query, q.briefing = label[:80], query, request.POST.get('briefing', '').strip()
    q.active = request.POST.get('active') == 'on' if pk else True
    q.save()
    messages.success(request, f'Saved "{q.label}".')
    return redirect('/translate/outreach/?tab=searches')


@staff_only
@require_POST
def delete_query(request, pk):
    q = get_object_or_404(WatchQuery, pk=pk)
    messages.success(request, f'Deleted "{q.label}".')
    q.delete()
    return redirect('/translate/outreach/?tab=searches')


@staff_only
@require_POST
def starter_queries(request):
    made = 0
    for label, query, briefing in STARTER_QUERIES:
        _, created = WatchQuery.objects.get_or_create(label=label, defaults={'query': query, 'briefing': briefing})
        made += created
    messages.success(request, f'Added {made} starter searches. Check each one before switching scanning on.')
    return redirect('/translate/outreach/?tab=searches')


INT_FIELDS = ('daily_draft_cap', 'daily_reply_goal', 'author_cooldown_days', 'min_author_followers',
              'max_post_age_hours', 'queries_per_tick', 'posts_per_query', 'max_reply_chars')
MONEY_FIELDS = ('monthly_x_budget_usd', 'x_post_read_price', 'x_user_read_price')


@staff_only
@require_POST
def save_settings(request):
    s = OutreachSettings.load()
    p = request.POST
    if 'toggle_scanning' in p:
        s.scanning_enabled = not s.scanning_enabled
        s.save(update_fields=['scanning_enabled', 'updated_at'])
        messages.success(request, 'Scanning switched ' + ('on.' if s.scanning_enabled else 'off.'))
        return redirect(p.get('next') or '/translate/outreach/')
    try:
        for f in INT_FIELDS:
            if p.get(f, '') != '':
                setattr(s, f, max(0, int(p[f])))
        for f in MONEY_FIELDS:
            if p.get(f, '') != '':
                setattr(s, f, max(Decimal('0'), Decimal(p[f])))
    except (ValueError, InvalidOperation):
        messages.error(request, 'Numbers only in the number fields.')
        return redirect('/translate/outreach/?tab=settings')
    s.posts_per_query = min(100, max(10, s.posts_per_query))
    handle = p.get('x_handle', '').strip().lstrip('@')
    if handle != s.x_handle:
        s.x_handle, s.x_user_id, s.own_since_id, s.last_account_check = handle, '', '', None
    if p.get('model') in drafter.PRICES:
        s.model = p['model']
    if p.get('effort') in dict(OutreachSettings.EFFORTS):
        s.effort = p['effort']
    s.voice_notes = p.get('voice_notes', '').strip()
    s.save()
    messages.success(request, 'Settings saved.')
    return redirect('/translate/outreach/?tab=settings')
