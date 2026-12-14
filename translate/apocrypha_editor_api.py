"""
JSON endpoints for the inline chapter editor (chapter-editor/) on the Joseph and Aseneth
and Gospel of Judas reader pages. Same contract as translate/chapter_editor_api.py (the NT
editor), so the editor runs in its NT mode against these:

    <base>chapter/?chapter=N       → {verses: [{verse, html, hash}]}
    <base>verse/  POST {chapter, verse, html, base_hash} → {hash}; 409 if changed elsewhere
    <base>interlinear/             → {words: []} (neither work has an interlinear)

Aseneth: one record per verse (joseph_aseneth.aseneth.english). Judas: one record per codex
page (gospel_of_judas.judas_prose.content), shown as "verse" 1, which is also where its
translations are stored (search/views/judas_views.py).

Staff only. A save logs to TranslationUpdates (autosaves of the same text within ten minutes
update one row), clears the page's reader cache in every language and deletes the edited
text's translations, so they are made again from the new English, as NT saves do.
"""
import json
import logging
from datetime import datetime, timedelta

from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from search.decorators import staff_json
from search.models import TranslationUpdates, VerseTranslation
from translate.chapter_editor_api import (
    LOG_COALESCE_SECONDS, MAX_VERSE_HTML_LENGTH, _parse_int, _strip_editor_artifacts, _verse_hash,
)
from translate.db_utils import execute_query
from translate.views import _clear_storehouse_cache, _safe_save_update

logger = logging.getLogger(__name__)

ASENETH_BOOK = 'Joseph and Aseneth'
JUDAS_BOOK = 'Gospel of Judas'


def _log_update(version, reference, text):
    """One TranslationUpdates row per text per editing session (see LOG_COALESCE_SECONDS)."""
    now = datetime.now()
    recent = None
    try:
        recent = TranslationUpdates.objects.filter(
            version=version, reference=reference,
            date__gte=now - timedelta(seconds=LOG_COALESCE_SECONDS),
        ).order_by('-date').first()
    except Exception:
        logger.exception('Failed to look up recent TranslationUpdates for %s', reference)
    if recent is not None:
        TranslationUpdates.objects.filter(date=recent.date).update(update_text=text)
    else:
        _safe_save_update(TranslationUpdates(date=now, version=version, reference=reference, update_text=text))


def _drop_translations(book, chapter, verse):
    try:
        VerseTranslation.objects.filter(
            book=book, chapter=chapter, verse=verse, footnote_id__isnull=True,
        ).delete()
    except Exception:
        logger.exception('Failed to delete translations of %s %s:%s', book, chapter, verse)


# ---- Joseph and Aseneth -------------------------------------------------------------------

def _aseneth_saved(chapter, verse, html):
    _log_update('Aseneth English', f'{ASENETH_BOOK} {chapter}:{verse}', html)
    # The verse edit page's own cache entries, and the reader page in every language.
    cache.delete_many([f'aseneth_{chapter}_{verse}', f'aseneth_{chapter}_None'])
    _clear_storehouse_cache(chapter)
    _drop_translations(ASENETH_BOOK, chapter, verse)


@require_GET
@staff_json
def aseneth_chapter(request):
    chapter = _parse_int(request.GET.get('chapter'))
    if chapter is None:
        return JsonResponse({'error': 'Unknown chapter.'}, status=400)
    rows = execute_query(
        'SELECT verse, english FROM joseph_aseneth.aseneth WHERE chapter = %s ORDER BY verse',
        (chapter,), fetch='all',
    ) or []
    verses = [{'verse': str(verse), 'html': html or '', 'hash': _verse_hash(html)}
              for verse, html in rows if verse is not None]
    return JsonResponse({'book': ASENETH_BOOK, 'chapter': chapter, 'verses': verses})


@require_POST
@staff_json
def aseneth_verse(request):
    payload, error = _payload(request)
    if error:
        return error
    chapter, verse, html, base_hash = payload
    row = execute_query(
        'SELECT id, english FROM joseph_aseneth.aseneth WHERE chapter = %s AND verse = %s ORDER BY id LIMIT 1',
        (chapter, verse), fetch='one',
    )
    if not row:
        return JsonResponse({'error': 'Verse not found.'}, status=404)
    record_id, current = row
    response = _check(current, html, base_hash)
    if response:
        return response
    html = _strip_editor_artifacts(html)
    execute_query('UPDATE joseph_aseneth.aseneth SET english = %s WHERE id = %s', (html, record_id))
    _aseneth_saved(chapter, verse, html)
    logger.info('[CHAPTER EDITOR] %s saved %s %s:%s', request.user.username, ASENETH_BOOK, chapter, verse)
    return JsonResponse({'hash': _verse_hash(html), 'saved': True})


# ---- Gospel of Judas ------------------------------------------------------------------------

@require_GET
@staff_json
def judas_chapter(request):
    codex = _parse_int(request.GET.get('chapter'))
    if codex is None:
        return JsonResponse({'error': 'Unknown codex page.'}, status=400)
    row = execute_query(
        'SELECT content FROM gospel_of_judas.judas_prose WHERE codex = %s', (codex,), fetch='one',
    )
    verses = [{'verse': '1', 'html': row[0] or '', 'hash': _verse_hash(row[0])}] if row else []
    return JsonResponse({'book': JUDAS_BOOK, 'chapter': codex, 'verses': verses})


@require_POST
@staff_json
def judas_verse(request):
    payload, error = _payload(request)
    if error:
        return error
    codex, verse, html, base_hash = payload
    if verse != 1:
        return JsonResponse({'error': 'A codex page is one text (verse 1).'}, status=400)
    row = execute_query(
        'SELECT content FROM gospel_of_judas.judas_prose WHERE codex = %s', (codex,), fetch='one',
    )
    if not row:
        return JsonResponse({'error': 'Codex page not found.'}, status=404)
    response = _check(row[0], html, base_hash)
    if response:
        return response
    html = _strip_editor_artifacts(html)
    execute_query('UPDATE gospel_of_judas.judas_prose SET content = %s WHERE codex = %s', (html, codex))
    from search.views.judas_views import clear_judas_cache
    _log_update('Judas Prose', f'{JUDAS_BOOK} Codex {codex}', html)
    clear_judas_cache(codex)
    _drop_translations(JUDAS_BOOK, codex, 1)
    logger.info('[CHAPTER EDITOR] %s saved %s codex %s', request.user.username, JUDAS_BOOK, codex)
    return JsonResponse({'hash': _verse_hash(html), 'saved': True})


# ---- Shared ---------------------------------------------------------------------------------

@require_GET
@staff_json
def no_interlinear(request):
    """The editor asks for one when a verse number is hovered; these works have none."""
    return JsonResponse({'words': []})


def _payload(request):
    """(chapter, verse, html, base_hash), or an error response."""
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return None, JsonResponse({'error': 'Invalid JSON.'}, status=400)
    chapter, verse = _parse_int(data.get('chapter')), _parse_int(data.get('verse'))
    html, base_hash = data.get('html'), data.get('base_hash')
    if chapter is None or verse is None:
        return None, JsonResponse({'error': 'Unknown chapter or verse.'}, status=400)
    if not isinstance(html, str) or not isinstance(base_hash, str):
        return None, JsonResponse({'error': 'html and base_hash are required.'}, status=400)
    if len(html) > MAX_VERSE_HTML_LENGTH:
        return None, JsonResponse({'error': 'The text is too long.'}, status=400)
    return (chapter, verse, html, base_hash), None


def _check(current, html, base_hash):
    """A 409 if the stored text changed since the editor loaded it; {saved: False} if unchanged."""
    if _verse_hash(current) != base_hash:
        return JsonResponse(
            {'error': 'This text was changed elsewhere.', 'html': current or '', 'hash': _verse_hash(current)},
            status=409,
        )
    if _strip_editor_artifacts(html) == (current or ''):
        return JsonResponse({'hash': base_hash, 'saved': False})
    return None
