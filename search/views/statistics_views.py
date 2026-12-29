"""
Statistics and analytics views for translation updates and usage tracking.
"""

import logging
import re
from collections import defaultdict
from datetime import datetime, timedelta

from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.db.models import Count
from django.db.models.functions import TruncDate, TruncWeek, TruncMonth, TruncHour
from dateutil.relativedelta import relativedelta

logger = logging.getLogger(__name__)

from search.models import TranslationUpdates
from search.db_utils import execute_query
from search.seo_utils import _get_verse_url
from search.statistics_page import progress
from translate.translator import convert_book_name


def _cors_json(data, status=200):
    """Return a JsonResponse with CORS headers always set."""
    response = JsonResponse(data, status=status)
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    response["Access-Control-Allow-Headers"] = "Content-Type"
    return response


# A note counts when it has visible text: empty rows and bare tags/&nbsp; are left out.
_VISIBLE_TEXT = "coalesce(btrim(regexp_replace({col}, '<[^>]*>|&nbsp;', '', 'g')), '') <> ''"
FOOTNOTE_COUNTS_CACHE_KEY = 'landing_footnote_counts_v1'


def footnote_counts():
    """(Hebrew, Greek) footnote counts for the statistics summary and the landing page.

    Hebrew = Genesis notes (their own table) + word notes in the other OT books
    (old_testament.hebrewdata.footnote; its Gen rows are an old unused copy).
    Greek = every NT book's <book>_footnotes table, one per footnote id.
    Cached for 10 minutes: the landing page asks for these on every visit.
    """
    cached = cache.get(FOOTNOTE_COUNTS_CACHE_KEY)
    if cached:
        return tuple(cached)

    genesis = execute_query(
        "SELECT COUNT(DISTINCT footnote_id) FROM public.genesis_footnotes "
        "WHERE footnote_id IS NOT NULL AND " + _VISIBLE_TEXT.format(col='footnote_html'),
        fetch='one',
    )
    other_ot = execute_query(
        "SELECT COUNT(*) FROM old_testament.hebrewdata "
        "WHERE footnote IS NOT NULL AND footnote <> '' AND Ref NOT LIKE 'Gen.%' AND "
        + _VISIBLE_TEXT.format(col='footnote'),
        fetch='one',
    )
    ot_count = (genesis[0] if genesis else 0) + (other_ot[0] if other_ot else 0)

    tables = execute_query(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'new_testament' AND table_name LIKE '%\\_footnotes'",
        fetch='all',
    ) or []
    nt_count = 0
    for (table_name,) in tables:
        if not re.fullmatch(r'[a-z0-9_]+', table_name):
            continue
        row = execute_query(
            f"SELECT COUNT(DISTINCT footnote_id) FROM new_testament.{table_name} "
            "WHERE footnote_id IS NOT NULL AND " + _VISIBLE_TEXT.format(col='footnote_html'),
            fetch='one',
        )
        nt_count += row[0] if row else 0

    cache.set(FOOTNOTE_COUNTS_CACHE_KEY, [ot_count, nt_count], 600)
    return ot_count, nt_count


@csrf_exempt
def update_count(request):
    """Get count of translation updates for today."""
    if request.method == 'OPTIONS':
        return _cors_json({}, status=204)
    if request.method == 'GET':
        try:
            today = datetime.now()
            start_date = today.replace(hour=0, minute=0, second=0, microsecond=0)
            end_date = today.replace(hour=23, minute=59, second=59, microsecond=999999)
            count = TranslationUpdates.objects.filter(
                date__range=[start_date, end_date]
            ).count()
            return _cors_json({'updateCount': count})
        except Exception:
            return _cors_json({'updateCount': 0})


def update_statistics_view(request):
    """The statistics page: what is translated, the work by month, the verses gone back to."""
    from search import statistics_page
    from search.updates_page import work_rhythm

    context = {'bulk_per_minute': statistics_page.BULK_PER_MINUTE}
    for name, load in (('progress', statistics_page.progress), ('work', statistics_page.work),
                       ('rhythm', work_rhythm), ('footnotes', footnote_counts)):
        try:
            context[name] = load()
        except Exception:
            logger.exception('statistics page: %s unavailable', name)
            context[name] = None  # that part is left out; the rest of the page still shows
    if context['footnotes']:
        context['footnote_total'] = sum(context['footnotes'])
    return render(request, 'statistics.html', context)


STATISTICS_API_CACHE_KEY = 'statistics_api_v2'


@csrf_exempt
@require_http_methods(["GET"])
def update_statistics_api(request):
    """
    API endpoint for fetching update statistics.
    
    Query params:
    - days: Number of days to look back (default: 30, supports 'all')
    
    Returns comprehensive statistics including:
    - Daily/weekly/monthly aggregations
    - Top 100 most updated references
    - Hourly and weekday patterns
    - Bible completion, counted from the translated texts (the front page shows it)
    - OT and NT footnote counts
    """
    try:
        days_param = request.GET.get('days', '30')
        # The front page asks for days=all on every visit and it reads the whole log.
        if days_param == 'all':
            cached = cache.get(STATISTICS_API_CACHE_KEY)
            if cached:
                return JsonResponse(cached)
        end_date = datetime.now()

        # Handle "all" case for days parameter
        if days_param == 'all':
            start_date = datetime(2024, 1, 1)
            days_back = (end_date - start_date).days
        else:
            try:
                days_back = max(0, int(days_param))
                start_date = end_date - timedelta(days=days_back)
            except (ValueError, TypeError):
                days_back = 30
                start_date = end_date - timedelta(days=30)

        # Base queryset filtered by date range
        base_queryset = TranslationUpdates.objects.filter(
            date__gte=start_date,
            date__lte=end_date
        )

        # 1. Daily updates
        daily_updates = list(
            base_queryset
            .annotate(day=TruncDate('date'))
            .values('day')
            .annotate(count=Count('date'))
            .order_by('day')
        )

        daily_data = {}
        for item in daily_updates:
            daily_data[item['day'].strftime('%Y-%m-%d')] = item['count']

        complete_daily_data = []
        current_date = start_date.date()
        while current_date <= end_date.date():
            date_str = current_date.strftime('%Y-%m-%d')
            complete_daily_data.append({
                'date': date_str,
                'count': daily_data.get(date_str, 0)
            })
            current_date += timedelta(days=1)

        # 2. Top 100 references
        top_references = list(
            base_queryset
            .exclude(reference__isnull=True)
            .exclude(reference__exact='')
            .exclude(reference='[]')
            .values('reference')
            .annotate(count=Count('date'))
            .order_by('-count')[:100]
        )

        # Generate links for each reference.
        # Build canonical /<book>/<chapter>/<verse>/ URLs on the requesting host.
        # This previously hardcoded the Railway subdomain and emitted the
        # ?book=&chapter=&verse= form, so every link pointed at the wrong site
        # AND took a 301 to reach the real page.
        for item in top_references:
            reference = item['reference']
            item['link'] = None
            try:
                # Footnote-scoped refs arrive as "Matthew 19:5 - Mat-37b"; the
                # verse half is still a valid target, so drop the suffix.
                ref_text = reference.strip().split(' - ', 1)[0].strip()
                # rsplit so multi-word books ("1 Samuel 3:4") keep their name intact.
                parts = ref_text.rsplit(None, 1)
                if len(parts) != 2 or ':' not in parts[1]:
                    continue
                book, chapter_verse = parts
                chapter, verse = chapter_verse.split(':', 1)
                if not (chapter.strip().isdigit() and verse.strip()):
                    continue
                path = _get_verse_url('en', book, chapter.strip(), verse.strip())
                if not path.startswith('/'):
                    # book_to_slug could not resolve the name; skip rather than
                    # emit the legacy query-string form.
                    continue
                item['link'] = request.build_absolute_uri(path)
            except Exception:
                item['link'] = None

        # 3. Weekly aggregation
        weekly_updates = list(
            base_queryset
            .annotate(week=TruncWeek('date'))
            .values('week')
            .annotate(count=Count('date'))
            .order_by('week')
        )

        # 4. Monthly aggregation
        monthly_updates = list(
            base_queryset
            .annotate(month=TruncMonth('date'))
            .values('month')
            .annotate(count=Count('date'))
            .order_by('month')
        )

        # 5. Hourly pattern
        hourly_updates = (
            base_queryset
            .annotate(hour=TruncHour('date'))
            .values('hour')
            .annotate(count=Count('date'))
            .order_by('hour')
        )

        hourly_pattern = []
        hour_counts = defaultdict(int)
        for item in hourly_updates:
            hour_counts[item['hour'].hour] += item['count']

        for hour in range(24):
            hourly_pattern.append({'hour': hour, 'count': hour_counts.get(hour, 0)})

        # 6. Weekday pattern (last 4 weeks)
        four_weeks_ago = end_date - timedelta(weeks=4)
        weekday_stats = defaultdict(int)
        weekday_data = TranslationUpdates.objects.filter(
            date__gte=four_weeks_ago,
            date__lte=end_date
        ).values('date')

        for item in weekday_data:
            weekday = item['date'].strftime('%A')
            weekday_stats[weekday] += 1

        weekday_pattern = [
            {'day': day, 'count': weekday_stats[day]}
            for day in ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        ]

        # 7. Summary statistics
        total_updates = base_queryset.count()
        avg_daily = total_updates / max(days_back, 1)

        # Verses that hold a translation. Counting the references in the log, as this once
        # did, also counted footnotes and other books.
        translated = progress()

        # 8. Most active day
        most_active_day = max(complete_daily_data, key=lambda x: x['count']) if complete_daily_data else None

        # 9. Footnote counts (counted from the notes themselves, cached briefly)
        ot_footnote_count, nt_footnote_count = footnote_counts()

        data = {
            'summary': {
                'total_updates': total_updates,
                'unique_references': translated['done'],
                'ot_footnote_count': ot_footnote_count,
                'nt_footnote_count': nt_footnote_count,
                'average_daily': round(avg_daily, 0),
                'date_range': {
                    'start': start_date.strftime('%Y-%m-%d'),
                    'end': end_date.strftime('%Y-%m-%d'),
                    'days': 'all' if days_param == 'all' else days_back
                },
                'most_active_day': most_active_day
            },
            'daily_updates': complete_daily_data,
            'weekly_updates': [
                {
                    'week': item['week'].strftime('%Y-%m-%d'),
                    'count': item['count']
                } for item in weekly_updates
            ],
            'monthly_updates': [
                {
                    'month': item['month'].strftime('%Y-%m'),
                    'count': item['count']
                } for item in monthly_updates
            ],
            'top_references': top_references,
            'hourly_pattern': hourly_pattern,
            'weekday_pattern': weekday_pattern,
            'bible_completion': {
                'unique_verses': translated['done'],
                'total_verses': translated['total'],
                'percentage_complete': translated['percent']
            }
        }
        if days_param == 'all':
            cache.set(STATISTICS_API_CACHE_KEY, data, 10 * 60)
        return JsonResponse(data)

    except Exception:
        logger.exception('statistics API failed')
        return JsonResponse({'error': 'Internal server error'}, status=500)

@csrf_exempt
@require_http_methods(["GET"])
def visitor_locations_api(request):
    """
    API endpoint for fetching visitor locations for the heatmap.
    """
    try:
        from search.models import VisitorLocation
        
        # Get locations from the last 30 days
        thirty_days_ago = datetime.now() - timedelta(days=30)
        
        # Filter out extreme bot anomalies that skew analytics
        excluded_countries = ['Vietnam', 'China', 'Singapore', 'Bangladesh', 'Hong Kong', 'Russia']

        locations = VisitorLocation.objects.filter(
            timestamp__gte=thirty_days_ago,
            is_bot=False,
            latitude__isnull=False,
            longitude__isnull=False
        ).exclude(country__in=excluded_countries).values('latitude', 'longitude').annotate(count=Count('id'))
        
        data = [
            [loc['latitude'], loc['longitude'], loc['count']]
            for loc in locations
        ]
        
        # Get top countries
        top_countries = list(VisitorLocation.objects.filter(
            timestamp__gte=thirty_days_ago,
            is_bot=False,
            country__isnull=False
        ).exclude(country__in=excluded_countries).values('country').annotate(count=Count('id')).order_by('-count')[:10])
        
        return JsonResponse({
            'locations': data,
            'top_countries': top_countries
        })
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)
