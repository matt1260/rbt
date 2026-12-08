"""
The AI word-rewrite dashboard (/translate/word-occurrences/ai/?strongs=N, or ?strongs=H4872 for a
Hebrew word), its JSON endpoints, and the OT entry page that finds a Hebrew word's number
(/find_and_replace_ot). Staff only. See translate/word_rewrite.py for how a run works.
"""
import json
import logging

from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from search.decorators import staff_json
from translate import word_rewrite
from translate.word_rewrite import RewriteError

logger = logging.getLogger(__name__)


def _body(request):
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _number(source):
    return word_rewrite.normalize_number(source.get('strongs'))


def _username(request):
    return getattr(request.user, 'username', '') or 'staff'


@login_required
@user_passes_test(lambda u: u.is_staff)
def page(request):
    number = _number(request.GET)
    if not number:
        return HttpResponse("A numeric Strong's number is required.", status=400)
    from search.paraphrase import available_models, model_prices
    try:
        overview = word_rewrite.overview(number)
    except RewriteError as exc:
        return HttpResponse(str(exc), status=400)
    models = available_models()
    is_ot = word_rewrite.ot.is_ot(number)
    return render(request, 'word_rewrite.html', {
        'strongs': number,
        'label': overview['label'],
        'ot': is_ot,
        'lang': 'Hebrew' if is_ot else 'Greek',
        'digits': number.lstrip('H').rstrip('abcdefghijklmnopqrstuvwxyz'),
        'boot': {
            'strongs': number,
            'overview': overview,
            'models': models,
            'default_model': _default_model(models),
            'prices': {name: list(pair) for name, pair in model_prices().items()},
            'sample_size': word_rewrite.SAMPLE_SIZE,
            'state': word_rewrite.state(number),
            'history': word_rewrite.history(number),
        },
    })


def _default_model(models):
    from translate.views import DEFAULT_CHATGPT_MODEL
    openai = models.get('openai') or {}
    if openai.get('configured') and DEFAULT_CHATGPT_MODEL in openai.get('models', []):
        return ['openai', DEFAULT_CHATGPT_MODEL]
    for provider, info in models.items():
        if info.get('configured') and info.get('models'):
            return [provider, info['models'][0]]
    return None


@require_GET
@staff_json
def state(request):
    number = _number(request.GET)
    if not number:
        return JsonResponse({'error': "A Strong's number is required."}, status=400)
    return JsonResponse({**word_rewrite.state(number), 'history': word_rewrite.history(number)})


@require_POST
@staff_json
def start(request):
    data = _body(request)
    number = _number(data or {})
    if not data or not number:
        return JsonResponse({'error': 'Invalid request.'}, status=400)
    try:
        run = word_rewrite.start_run(
            number, data.get('provider'), data.get('model'), data.get('instruction'),
            must_contain=data.get('must_contain') or '', gloss_instruction=data.get('gloss_instruction') or '',
            scope='sample' if data.get('scope') == 'sample' else 'all', username=_username(request),
            glosses=data.get('glosses', True) is not False,
        )
    except RewriteError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse({'run': {k: v for k, v in run.items() if k != 'verse_ids'}})


@require_POST
@staff_json
def cancel(request):
    number = _number(_body(request) or {})
    if not number:
        return JsonResponse({'error': 'Invalid request.'}, status=400)
    word_rewrite.cancel_run(number)
    return JsonResponse({'ok': True})


@require_POST
@staff_json
def decide(request):
    data = _body(request) or {}
    number = _number(data)
    verse_ids = data.get('verse_ids') if isinstance(data.get('verse_ids'), list) else [data.get('verse_id')]
    if not number or not all(isinstance(v, str) for v in verse_ids):
        return JsonResponse({'error': 'Invalid request.'}, status=400)
    try:
        decisions = {
            verse_id: word_rewrite.decide(number, data.get('run'), verse_id, data.get('action'), data.get('html'))
            for verse_id in verse_ids
        }
    except RewriteError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse({'decisions': decisions})


@require_POST
@staff_json
def apply(request):
    data = _body(request) or {}
    number = _number(data)
    if not number or not isinstance(data.get('verse_ids', []), list) or not isinstance(data.get('glosses', []), list):
        return JsonResponse({'error': 'Invalid request.'}, status=400)
    try:
        record = word_rewrite.apply(
            number, data.get('run'), data.get('verse_ids') or [], data.get('glosses') or [],
            data.get('translations'), _username(request),
        )
    except RewriteError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except Exception:
        logger.exception("Applying the word rewrite for Strong's %s failed", number)
        return JsonResponse({'error': 'The changes could not be saved.'}, status=500)
    return JsonResponse({'record': record, 'history': word_rewrite.history(number)})


@require_POST
@staff_json
def undo(request):
    data = _body(request) or {}
    number = _number(data)
    if not number or not isinstance(data.get('record'), str):
        return JsonResponse({'error': 'Invalid request.'}, status=400)
    try:
        record = word_rewrite.undo(number, data['record'], _username(request))
    except RewriteError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except Exception:
        logger.exception("Undoing the word rewrite for Strong's %s failed", number)
        return JsonResponse({'error': 'The undo could not be completed.'}, status=500)
    return JsonResponse({'record': record, 'history': word_rewrite.history(number)})


@login_required
@user_passes_test(lambda u: u.is_staff)
def ot_entry(request):
    """Find a Hebrew word's Strong's number (by number, Hebrew word or English meaning) and open
    the AI rewrite for it. Replaces the old plain-text OT find and replace."""
    query = (request.GET.get('q') or request.GET.get('strongs') or '').strip()
    number = word_rewrite.ot.normalize(query if not query.isdigit() else 'H' + query)
    if number:
        return redirect(f'/translate/word-occurrences/ai/?strongs={number}')
    results = word_rewrite.ot.lookup(query) if query else []
    return render(request, 'word_rewrite_ot_entry.html', {'query': query, 'results': results})
