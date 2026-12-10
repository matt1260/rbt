"""Research flags: verses, or words in them, marked as unresolved (search.models.ResearchFlag).

Set from the verse editors through /translate/api/research/ (static/research-flags.js);
listed for editors at /translate/research/ and, when open and public, at /research/
(search/views/research_views.py).

The table is created by migration search 0018. Until it exists on a database every view
here says so instead of failing (migrations don't run on deploy in production).
"""
import json
import re
from functools import wraps
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.db import DatabaseError
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.html import escape, urlize
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_GET, require_POST

from search.models import ResearchFlag
from search.seo_utils import book_to_slug
from translate.translator import book_abbreviations, new_testament_books

NOT_READY = 'Research flags are not set up on this database yet (migration search 0018).'
LIMITS = {'question': 4000, 'resolution': 4000, 'word_text': 100, 'word_gloss': 200, 'strongs': 20, 'book': 50}

# Canonical order: Genesis … Malachi, Matthew … Revelation (first spelling of each book wins).
_ORDER = {}
for _name in book_abbreviations:
    _ORDER.setdefault(_name, len(_ORDER))


def book_order(book):
    return _ORDER.get(book, len(_ORDER))


def testament_of(book):
    return 'nt' if book in new_testament_books else 'ot'


def reader_url(flag):
    slug = book_to_slug(flag.book) or flag.book.lower().replace(' ', '-')
    return f'/{slug}/{flag.chapter}/{flag.verse}/'


def editor_url(flag):
    query = urlencode({'book': flag.book, 'chapter': flag.chapter, 'verse': flag.verse})
    return f"/translate/{'ot' if flag.testament == 'ot' else 'edit'}/?{query}"


# "Our research: Title — https://…" on a line of its own: the title becomes the link.
_TITLED_LINK = re.compile(r'^(?P<label>[^:\n]{1,40}: )?(?P<title>.+?) — (?P<url>https?://\S+)$')


def question_html(text):
    """A flag's question for the public page: escaped, titled research lines as links, other web
    addresses made clickable."""
    lines = []
    for line in (text or '').split('\n'):
        m = _TITLED_LINK.match(line.strip())
        if m:
            lines.append(escape(m.group('label') or '') + '<a href="' + escape(m.group('url')) + '">'
                         + escape(m.group('title')) + '</a>')
        else:
            lines.append(urlize(line, autoescape=True))
    return mark_safe('\n'.join(lines))


def as_dict(flag):
    return {
        'id': flag.id,
        'testament': flag.testament,
        'book': flag.book,
        'chapter': flag.chapter,
        'verse': flag.verse,
        'ref': f'{flag.book} {flag.chapter}:{flag.verse}',
        'word_position': flag.word_position,
        'word_text': flag.word_text,
        'word_gloss': flag.word_gloss,
        'strongs': flag.strongs,
        'strongs_num': (re.match(r'\d+', flag.strongs or '') or [''])[0],
        'question': flag.question,
        'question_html': question_html(flag.question),
        'status': flag.status,
        'resolution': flag.resolution,
        'is_public': flag.is_public,
        'created_by': flag.created_by,
        'created_at': flag.created_at.isoformat() if flag.created_at else None,
        'updated_at': flag.updated_at.isoformat() if flag.updated_at else None,
        'resolved_at': flag.resolved_at.isoformat() if flag.resolved_at else None,
        'reader_url': reader_url(flag),
        'editor_url': editor_url(flag),
    }


def login_json(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Login required.'}, status=401)
        return view(request, *args, **kwargs)
    return wrapper


def _int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _text(data, key):
    return str(data.get(key) or '').strip()[:LIMITS.get(key, 4000)]


# ---- API (editors) -----------------------------------------------------------------------

@require_GET
@login_json
def verse_flags(request):
    """Flags on one verse: ?book=&chapter=&verse=."""
    book = (request.GET.get('book') or '').strip()
    chapter, verse = _int(request.GET.get('chapter')), _int(request.GET.get('verse'))
    if not book or not chapter or not verse:
        return JsonResponse({'error': 'book, chapter and verse are required.'}, status=400)
    try:
        flags = list(ResearchFlag.objects.filter(book=book, chapter=chapter, verse=verse)
                     .order_by('status', 'word_position', 'created_at'))
    except DatabaseError:
        return JsonResponse({'error': NOT_READY, 'not_ready': True}, status=503)
    return JsonResponse({'flags': [as_dict(f) for f in flags]})


@require_POST
@login_json
def save_flag(request):
    """Create a flag, or change one ({id, ...}). Fields left out of an edit stay as they are."""
    try:
        data = json.loads(request.body or b'{}')
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'error': 'Bad JSON.'}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({'error': 'Bad JSON.'}, status=400)

    try:
        if data.get('id'):
            flag = ResearchFlag.objects.filter(pk=_int(data.get('id'))).first()
            if flag is None:
                return JsonResponse({'error': 'That flag no longer exists.'}, status=404)
        else:
            book = _text(data, 'book')
            chapter, verse = _int(data.get('chapter')), _int(data.get('verse'))
            if not book or not chapter or not verse:
                return JsonResponse({'error': 'book, chapter and verse are required.'}, status=400)
            testament = data.get('testament') if data.get('testament') in ('ot', 'nt') else testament_of(book)
            flag = ResearchFlag(testament=testament, book=book, chapter=chapter, verse=verse,
                                created_by=request.user.get_username())
            flag.word_position = _int(data.get('word_position'))
            flag.word_text = _text(data, 'word_text')
            flag.word_gloss = _text(data, 'word_gloss')
            strongs = re.search(r'\d+[a-zA-Z]?', _text(data, 'strongs'))
            flag.strongs = strongs.group(0) if strongs else ''

        if 'question' in data or not flag.pk:
            flag.question = _text(data, 'question')
        if not flag.question:
            return JsonResponse({'error': 'Say what is unresolved.'}, status=400)
        if 'resolution' in data:
            flag.resolution = _text(data, 'resolution')
        if 'is_public' in data:
            flag.is_public = bool(data.get('is_public'))
        if data.get('status') in ('open', 'resolved') and data['status'] != flag.status:
            flag.status = data['status']
            flag.resolved_at = timezone.now() if flag.status == 'resolved' else None
        flag.save()
    except DatabaseError:
        return JsonResponse({'error': NOT_READY, 'not_ready': True}, status=503)
    return JsonResponse({'flag': as_dict(flag)})


@require_POST
@login_json
def delete_flag(request):
    try:
        data = json.loads(request.body or b'{}')
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'error': 'Bad JSON.'}, status=400)
    flag_id = _int(data.get('id')) if isinstance(data, dict) else None
    if not flag_id:
        return JsonResponse({'error': 'id is required.'}, status=400)
    try:
        deleted, _ = ResearchFlag.objects.filter(pk=flag_id).delete()
    except DatabaseError:
        return JsonResponse({'error': NOT_READY, 'not_ready': True}, status=503)
    return JsonResponse({'deleted': deleted})


# ---- Editors' list ---------------------------------------------------------------------------

def filtered(params, public=False):
    """Flags for a list page, filtered by ?status=&testament=&book=&q=, in canonical order."""
    qs = ResearchFlag.objects.all()
    if public:
        qs = qs.filter(is_public=True)
    status = params.get('status', 'open')
    if status in ('open', 'resolved'):
        qs = qs.filter(status=status)
    if params.get('testament') in ('ot', 'nt'):
        qs = qs.filter(testament=params['testament'])
    if params.get('book'):
        qs = qs.filter(book=params['book'])
    q = (params.get('q') or '').strip()
    if q:
        qs = qs.filter(Q(question__icontains=q) | Q(word_text__icontains=q) | Q(word_gloss__icontains=q)
                       | Q(strongs__iexact=q.lstrip('HhGg')) | Q(strongs__iexact=q) | Q(resolution__icontains=q))
    flags = list(qs[:2000])
    flags.sort(key=lambda f: (book_order(f.book), f.chapter, f.verse, f.word_position or 0, f.created_at))
    return flags


def book_counts(public=False):
    qs = ResearchFlag.objects.filter(status='open')
    if public:
        qs = qs.filter(is_public=True)
    rows = qs.values('book').annotate(n=Count('id'))
    return sorted(({'book': r['book'], 'n': r['n']} for r in rows), key=lambda r: book_order(r['book']))


@login_required
@require_GET
def staff_page(request):
    params = request.GET
    try:
        flags = filtered(params)
        books = book_counts()
        totals = {s: ResearchFlag.objects.filter(status=s).count() for s in ('open', 'resolved')}
        not_ready = None
    except DatabaseError:
        flags, books, totals, not_ready = [], [], {'open': 0, 'resolved': 0}, NOT_READY
    return render(request, 'research_flags.html', {
        'flags': [as_dict(f) for f in flags],
        'books': books,
        'totals': totals,
        'status': params.get('status', 'open'),
        'testament': params.get('testament', ''),
        'book': params.get('book', ''),
        'q': params.get('q', ''),
        'not_ready': not_ready,
    })
