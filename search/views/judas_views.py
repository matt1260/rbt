"""
Gospel of Judas (Praised One) text viewer.

Public reader for the Gospel of Judas with codex-page-based navigation, laid out like the
NT/OT chapter pages (judas.html: reader dock and toolbar, chapter strip). The prose sits
beside one of four panes, Greek, Coptic, Notes (from the interlinear table) or Commentary,
all rendered into the page and switched in the browser; /judas/<codex>/<pane>/ opens with
that pane showing. Staff reading in English get the inline chapter editor for the prose
(translate/apocrypha_editor_api.py).
"""

import re
import logging
from django.shortcuts import render, redirect
from django.urls import reverse
from django.core.cache import cache

from search.db_utils import get_db_connection
from search.translation_utils import SUPPORTED_LANGUAGES
from search import title_translations
from search.models import VerseTranslation
from search.verse_layout import verse_close

logger = logging.getLogger(__name__)

# Codex page range
CODEX_MIN = 33
CODEX_MAX = 58
CODEX_RANGE = list(range(CODEX_MIN, CODEX_MAX + 1))

# Valid right-panel modes
PANEL_MODES = {'greek', 'coptic', 'notes', 'commentary'}

CACHE_VERSION = 'v5'


def clear_judas_cache(codex_num):
    """Remove a codex page's cached English render (the old per-pane keys too)."""
    keys = [f'judas_{codex_num}_{CACHE_VERSION}']
    keys += [f'judas_{codex_num}_{panel}_v4' for panel in ('', *PANEL_MODES)]
    cache.delete_many(keys)


def _codex_url(number, language, panel=''):
    if language != 'en':
        if panel:
            return reverse('judas_seo_view_panel_lang', kwargs={'lang_code': language, 'codex_num': number, 'panel_code': panel})
        return reverse('judas_seo_view_lang', kwargs={'lang_code': language, 'codex_num': number})
    if panel:
        return reverse('judas_seo_view_panel', kwargs={'codex_num': number, 'panel_code': panel})
    return reverse('judas_seo_view', kwargs={'codex_num': number})


def _codex_navigation(codex_num, language):
    """The chapter strip's links (current page marked) and the dock's previous/next arrows."""
    links = []
    for number in CODEX_RANGE:
        href = _codex_url(number, language)
        if number == codex_num:
            links.append(f'<a href="{href}" class="sanctum-chapter-link is-current" aria-current="page">{number}</a>')
        else:
            links.append(f'<a href="{href}" class="sanctum-chapter-link">{number}</a>')
    neighbour = lambda n: {'number': n, 'url': _codex_url(n, language)} if CODEX_MIN <= n <= CODEX_MAX else None
    return {
        'chapters': ''.join(links),
        'prev_chapter': neighbour(codex_num - 1) if codex_num else None,
        'next_chapter': neighbour(codex_num + 1) if codex_num else neighbour(CODEX_MIN),
    }


def _translated_title(book, verse, language):
    """A translated heading stored as VerseTranslation chapter 0 (verse 0: book name, 3: prefix)."""
    try:
        row = VerseTranslation.objects.filter(
            book=book, chapter=0, verse=verse, language_code=language, footnote_id__isnull=True,
        ).first()
        if title_translations.current_text(row):
            return row.verse_text
    except Exception:
        logger.exception("Error looking up Judas title %s for lang %s", verse, language)
    return None


def judas_view(request, codex_num=None, panel_code=None, lang_code=None):
    """
    Public reader for Gospel of Judas (Praised One) text.

    Path params (SEO):
        codex_num : int   — Codex page number 33-58
        panel_code : str  — Pane open on arrival: greek|coptic|notes|commentary
    """
    book_name = "Gospel of Praised One (Judas)"
    internal_book_name = "Gospel of Judas"

    # If it is a query param request, redirect to SEO route
    if request.GET.get('codex') or request.GET.get('panel') or request.GET.get('lang'):
        cx = request.GET.get('codex')
        pl = request.GET.get('panel', '')
        la = request.GET.get('lang', 'en')
        # Also honour the path-based lang_code if query param is absent
        if la == 'en' and lang_code and lang_code in SUPPORTED_LANGUAGES:
            la = lang_code
        if pl not in PANEL_MODES:
            pl = ''
        # Fall back to the path parameter if codex is not in query string
        if not cx and codex_num is not None:
            cx = str(codex_num)
        if not cx:
            if la != 'en' and la in SUPPORTED_LANGUAGES:
                return redirect(f"/{la}/judas/", permanent=True)
            return redirect('/judas/', permanent=True)

        try:
            cx_int = int(cx)
        except ValueError:
            cx_int = CODEX_MIN
        return redirect(_codex_url(cx_int, la if la in SUPPORTED_LANGUAGES else 'en', pl), permanent=True)

    panel = panel_code if panel_code in PANEL_MODES else ''

    language = lang_code if lang_code else 'en'
    if language != 'en' and language not in SUPPORTED_LANGUAGES:
        language = 'en'

    heading_prefix = "Gospel of Praised One"
    if language != 'en':
        book_name = _translated_title(internal_book_name, 0, language) or book_name
        heading_prefix = _translated_title(internal_book_name, 3, language) or heading_prefix

    base = {
        'book': book_name,
        'original_book': internal_book_name,
        'heading_prefix': heading_prefix,
        'codex_range': CODEX_RANGE,
        'panel': panel,
        'supported_languages': SUPPORTED_LANGUAGES,
        'current_language': language,
        'needs_translation': False,
    }

    # No codex selected → show landing page
    if not codex_num:
        return render(request, 'judas.html', {
            **base, **_codex_navigation(None, language),
            'codex_num': None, 'page_title': book_name,
        })

    codex_num = min(max(int(codex_num), CODEX_MIN), CODEX_MAX)
    # Staff reading in English edit the prose in place; their page isn't cached.
    from search.views.chapter_handlers import _chapter_editor_version, _staff_editing
    editor = _staff_editing(request, language)

    texts = None
    cache_key = f'judas_{codex_num}_{CACHE_VERSION}'
    if language == 'en' and not editor:
        try:
            from search.db_utils import safe_cache_get
            texts = safe_cache_get(cache_key)
        except Exception:
            texts = None

    error_message = None
    if not texts:
        texts = {'prose': '', 'scene_title': '', 'greek_panel': '', 'coptic_panel': '', 'notes_panel': '', 'commentary': ''}
        try:
            with get_db_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("BEGIN")
                    cursor.execute("SET LOCAL search_path TO gospel_of_judas")
                    cursor.execute("SELECT scene_title, content FROM judas_prose WHERE codex = %s", (codex_num,))
                    prose_row = cursor.fetchone()
                    if prose_row:
                        texts['scene_title'] = prose_row[0] or ''
                        texts['prose'] = prose_row[1] or ''
                    cursor.execute(
                        """
                        SELECT line_num, coptic, greek, english, notes
                        FROM judas_interlinear
                        WHERE codex = %s
                        ORDER BY line_num
                        """,
                        (codex_num,),
                    )
                    rows = cursor.fetchall()
                    texts['greek_panel'] = _build_greek_panel(rows)
                    texts['coptic_panel'] = _build_coptic_panel(rows)
                    texts['notes_panel'] = _build_notes_panel(rows)
                    cursor.execute("SELECT content FROM judas_commentary LIMIT 1")
                    row = cursor.fetchone()
                    texts['commentary'] = row[0] if row else ''
                    cursor.execute("COMMIT")
        except Exception as exc:
            logger.exception("Error loading Gospel of Judas codex %s", codex_num)
            error_message = str(exc)
        if not error_message and language == 'en' and not editor:
            try:
                from search.db_utils import safe_cache_set
                safe_cache_set(cache_key, texts)
            except Exception:
                logger.exception("Failed to cache judas key %s", cache_key)

    prose = texts['prose']
    commentary = texts['commentary']
    needs_translation = False

    if language != 'en' and prose:
        try:
            translation = VerseTranslation.objects.filter(
                book=internal_book_name, chapter=codex_num, verse=1,
                language_code=language, footnote_id__isnull=True,
            ).first()
            if translation and translation.verse_text:
                prose = translation.verse_text
            else:
                needs_translation = True
        except Exception:
            logger.exception("Error looking up Judas prose translation for codex %s lang %s", codex_num, language)

    # The commentary's translation (chapter 0, verse 2); a missing one is only asked for
    # when the page opens on the Commentary pane.
    if language != 'en' and commentary:
        try:
            comm_translation = VerseTranslation.objects.filter(
                book=internal_book_name, chapter=0, verse=2,
                language_code=language, footnote_id__isnull=True,
            ).first()
            if comm_translation and comm_translation.verse_text:
                commentary = comm_translation.verse_text
            elif panel == 'commentary':
                needs_translation = True
        except Exception:
            logger.exception("Error looking up Judas commentary translation for lang %s", language)

    if editor and prose:
        # One record per codex page ("verse" 1), wrapped as chapter_handlers._editable_verse
        # does and laid out as the editor renders it after a save (verseDom.composeVerse).
        prose = (f'<div class="rbt-verse" data-verse="1" style="display: contents;"> '
                 f'{prose}{verse_close(prose)}</div>')

    return render(request, 'judas.html', {
        **base, **_codex_navigation(codex_num, language),
        'codex_num': codex_num,
        'prose': prose,
        'scene_title': texts['scene_title'],
        'greek_panel': texts['greek_panel'],
        'coptic_panel': texts['coptic_panel'],
        'notes_panel': texts['notes_panel'],
        'commentary': commentary,
        'error_message': error_message,
        'page_title': f"Gospel of Judas {codex_num}",
        'needs_translation': needs_translation,
        'chapter_editor_enabled': editor,
        'chapter_editor_version': _chapter_editor_version() if editor else '',
    })


# ---------------------------------------------------------------------------
# Panel builders
# ---------------------------------------------------------------------------

def _build_greek_panel(rows):
    """Build HTML for the reconstructed Greek panel."""
    if not rows:
        return '<h4>Greek Reconstruction</h4><p class="panel-empty">No Greek reconstruction available for this codex page.</p>'
    lines = []
    previous_line_num = None
    for line_num, coptic, greek, english, notes in rows:
        if greek:
            try:
                current_line_num = int(line_num)
            except (TypeError, ValueError):
                current_line_num = None

            if (
                previous_line_num is not None
                and current_line_num is not None
                and current_line_num > previous_line_num + 1
            ):
                gap_start = previous_line_num + 1
                gap_end = current_line_num - 1
                if gap_start == gap_end:
                    gap_text = f'[Missing line {gap_start}]'
                else:
                    gap_text = f'[Missing lines {gap_start}-{gap_end}]'
                lines.append(f'<p class="line-gap">{gap_text}</p>')

            lines.append(
                f'<p class="interlinear-line">'
                f'<span class="line-num">{line_num}</span> '
                f'<span class="line-text">{greek}</span>'
                f'</p>'
            )

            if current_line_num is not None:
                previous_line_num = current_line_num

    if not lines:
        return '<h4>Greek Reconstruction</h4><p class="panel-empty">No Greek text for this codex page.</p>'
    return '<h4>Greek Reconstruction</h4>' + '\n'.join(lines)


def _build_coptic_panel(rows):
    """Build HTML for the Coptic text panel."""
    if not rows:
        return '<h4>Coptic</h4><p class="panel-empty">No Coptic text available for this codex page.</p>'
    lines = []
    previous_line_num = None
    for line_num, coptic, greek, english, notes in rows:
        if coptic:
            try:
                current_line_num = int(line_num)
            except (TypeError, ValueError):
                current_line_num = None

            if (
                previous_line_num is not None
                and current_line_num is not None
                and current_line_num > previous_line_num + 1
            ):
                gap_start = previous_line_num + 1
                gap_end = current_line_num - 1
                if gap_start == gap_end:
                    gap_text = f'[Missing line {gap_start}]'
                else:
                    gap_text = f'[Missing lines {gap_start}-{gap_end}]'
                lines.append(f'<p class="line-gap">{gap_text}</p>')

            lines.append(
                f'<p class="interlinear-line">'
                f'<span class="line-num">{line_num}</span> '
                f'<span class="line-text">{coptic}</span>'
                f'</p>'
            )

            if current_line_num is not None:
                previous_line_num = current_line_num

    if not lines:
        return '<h4>Coptic</h4><p class="panel-empty">No Coptic text for this codex page.</p>'
    return '<h4>Coptic</h4>' + '\n'.join(lines)


def _build_notes_panel(rows):
    """Build HTML for the scholarly Notes panel."""
    if not rows:
        return '<p class="panel-empty">No notes available for this codex page.</p>'
    lines = []
    for line_num, coptic, greek, english, notes in rows:
        if notes:
            normalized_notes = _inline_notes_html(notes)
            lines.append(
                f'<div class="note-entry">'
                f'<span class="line-num">{line_num}</span> '
                f'<span class="note-text">{normalized_notes}</span>'
                f'</div>'
            )
    if not lines:
        return '<p class="panel-empty">No notes for this codex page.</p>'
    return '\n'.join(lines)


def _inline_notes_html(notes_html):
    """Convert block div wrappers in notes to inline spans for compact line rendering."""
    text = (notes_html or '').strip()
    text = re.sub(r'<\s*/\s*div\s*>', '</span>', text, flags=re.IGNORECASE)
    text = re.sub(r'<\s*div(?:\s+[^>]*)?>', '<span>', text, flags=re.IGNORECASE)
    return text
