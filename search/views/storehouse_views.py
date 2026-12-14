"""
Joseph and Aseneth text viewer.

Public reader for the Joseph and Aseneth apocryphal text, laid out like the NT/OT chapter
pages (storehouse.html: reader dock and toolbar, chapter strip, the Greek as the Literal
pane). Supports multi-language translation via Gemini API; staff reading in English get the
inline chapter editor (translate/apocrypha_editor_api.py).
"""

import logging
import re
from search.verse_layout import verse_close
from django.shortcuts import render
from django.core.cache import cache
from django.urls import reverse
from django.shortcuts import redirect

from search.db_utils import get_db_connection
from search.db_utils import INTERLINEAR_CACHE_VERSION
from search.translation_utils import SUPPORTED_LANGUAGES
from search.models import VerseTranslation


def storehouse_view(request, chapter_num=None, lang_code=None):
    """
    Public reader for Joseph and Aseneth text.
    
    Displays chapter-by-chapter view with English translation and Greek text.
    Includes chapter navigation, caching, and multi-language translation support.
    
    Query params (Legacy) or Path parameters:
    - chapter: Chapter number to display (default: 1)
    - lang: Language code for translation (default: 'en')
    
    Returns:
    - Rendered storehouse.html template with chapter content
    """
    book_name = "He Adds and Granary Storehouse"
    # Internal book name used for translation database lookups
    internal_book_name = "Joseph and Aseneth"
    
    # If this is a query parameter request, redirect to SEO route
    if request.GET.get('chapter') or request.GET.get('lang'):
        ch = request.GET.get('chapter', 1)
        la = request.GET.get('lang', 'en')
        if la and la != 'en' and la in SUPPORTED_LANGUAGES:
            return redirect('aseneth_seo_view_lang', lang_code=la, chapter_num=ch, permanent=True)
        else:
            return redirect('aseneth_seo_view', chapter_num=ch, permanent=True)

    if chapter_num is None:
        chapter_num = 1

    # Language support
    language = lang_code if lang_code else 'en'
    if language not in SUPPORTED_LANGUAGES and language != 'en':
        language = 'en'

    debug_mode = request.GET.get('_debug') is not None
    # Staff reading in English edit the verses in place (translate/apocrypha_editor_api.py);
    # their page carries the editor's verse wrappers, so it is neither read from nor saved to
    # the shared cache.
    from search.views.chapter_handlers import _chapter_editor_version, _staff_editing
    editor = _staff_editing(request, language)

    cache_key = f'storehouse_{chapter_num}_{language}_{INTERLINEAR_CACHE_VERSION}'

    # Disable cache for non-English or debug to avoid stale translations
    cached_data = None
    if language == 'en' and not debug_mode and not editor:
        try:
            from search.db_utils import safe_cache_get
            cached_data = safe_cache_get(cache_key)
        except Exception:
            logging.exception('Storehouse: cache.get failed for key %s', cache_key)
            cached_data = None

    # Entries cached before the page took the reader layout lack its navigation.
    if cached_data and 'prev_chapter' in cached_data:
        context = {
            **cached_data,
            'cache_hit': True,
            'supported_languages': SUPPORTED_LANGUAGES,
            'current_language': language,
        }
        return render(request, 'storehouse.html', context)

    chapter_list = []
    paraphrase = ''
    greek_literal = ''
    verses = []
    error_message = None

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("BEGIN")
                cursor.execute("SET LOCAL search_path TO joseph_aseneth")
                cursor.execute("SELECT DISTINCT chapter FROM aseneth ORDER BY chapter")
                chapter_list = sorted({int(c) for (c,) in cursor.fetchall() if c is not None})
                if not chapter_list:
                    raise ValueError("Joseph and Aseneth data is unavailable.")
                if chapter_num not in chapter_list:
                    chapter_num = chapter_list[0]
                cursor.execute(
                    """
                    SELECT verse, english, greek
                    FROM aseneth
                    WHERE chapter = %s
                    ORDER BY verse
                    """,
                    (chapter_num,)
                )
                rows = cursor.fetchall()
                cursor.execute("COMMIT")
    except Exception as exc:
        error_message = str(exc)
        rows = []

    def chapter_url(number):
        if language != 'en':
            return reverse('aseneth_seo_view_lang', kwargs={'lang_code': language, 'chapter_num': number})
        return reverse('aseneth_seo_view', kwargs={'chapter_num': number})

    # The chapter strip (current chapter marked) and the dock's previous/next arrows.
    chapters_markup = ''.join(
        f'<a href="{chapter_url(n)}" class="sanctum-chapter-link is-current" aria-current="page">{n}</a>'
        if n == chapter_num else f'<a href="{chapter_url(n)}" class="sanctum-chapter-link">{n}</a>'
        for n in chapter_list
    )
    position = chapter_list.index(chapter_num) if chapter_num in chapter_list else -1
    prev_chapter = next_chapter = None
    if position > 0:
        prev_chapter = {'number': chapter_list[position - 1], 'url': chapter_url(chapter_list[position - 1])}
    if 0 <= position < len(chapter_list) - 1:
        next_chapter = {'number': chapter_list[position + 1], 'url': chapter_url(chapter_list[position + 1])}

    translations = {}
    if language != 'en' and rows:
        try:
            translations = {
                t.verse: t.verse_text
                for t in VerseTranslation.objects.filter(
                    book=internal_book_name, chapter=chapter_num,
                    language_code=language, footnote_id__isnull=True,
                )
                if t.verse_text
            }
        except Exception:
            logging.exception('Storehouse: translation lookup failed for chapter %s (%s)', chapter_num, language)

    for verse_value, english_text, greek_text in rows:
        verse_label = '' if verse_value is None else str(verse_value)
        # Same verse-number markup as the NT/OT chapter pages (no link: Aseneth has no verse pages).
        verse_ref = f'<span class="verse_ref" style="display: none;"><b>{verse_label}</b></span>'

        english_fragment = translations.get(verse_value) or english_text or ''
        close_text = verse_close(english_fragment)

        if english_fragment:
            # Laid out as chapter_handlers does for NT verses and the editor after a save
            # (chapter-editor/src/verseDom.ts composeVerse).
            match = re.match(r'^(.*?</h5>)(.*)$', english_fragment, re.DOTALL) if '<h5>' in english_fragment else None
            if match:
                verse_html = f'{match.group(1)}{verse_ref}{match.group(2)}{close_text}'
            else:
                verse_html = f'{verse_ref} {english_fragment}{close_text}'
            if editor:
                verse_html = f'<div class="rbt-verse" data-verse="{verse_label}" style="display: contents;">{verse_html}</div>'
            paraphrase += verse_html

        greek_literal += f'<p>{verse_ref} {greek_text or ""}</p>'

        anchor = re.sub(r'[^0-9a-zA-Z]+', '-', verse_label).strip('-').lower() or f'verse-{len(verses) + 1}'
        verses.append({'chapter': chapter_num, 'verse': verse_label, 'anchor': anchor, 'content': english_fragment})

    # Check if translation is needed (non-English and not all verses translated)
    needs_translation = False
    translated_book_name = book_name
    if language != 'en' and paraphrase:
        book_translation = VerseTranslation.objects.filter(
            book=internal_book_name, chapter=0, verse=0,
            language_code=language, footnote_id__isnull=True,
        ).first()
        if book_translation and book_translation.verse_text:
            translated_book_name = book_translation.verse_text
        needs_translation = len(translations) < len(rows)

    context = {
        'book': translated_book_name,
        'original_book': internal_book_name,  # For translation API
        'chapter_num': chapter_num,
        'chapter_list': chapter_list,
        'chapters': chapters_markup,
        'prev_chapter': prev_chapter,
        'next_chapter': next_chapter,
        'paraphrase': paraphrase,
        'greek': greek_literal,
        'verses': verses,
        'error_message': error_message,
        'cache_hit': False,
        'page_title': f"{book_name} {chapter_num}" if not error_message else book_name,
        'supported_languages': SUPPORTED_LANGUAGES,
        'current_language': language,
        'needs_translation': needs_translation,
    }

    # Only cache English, non-debug responses to avoid stale translations
    if not error_message and language == 'en' and not debug_mode and not editor:
        try:
            from search.db_utils import safe_cache_set
            safe_cache_set(cache_key, {**context})
        except Exception:
            logging.exception('Failed to set storehouse cache key: %s', cache_key)

    context['chapter_editor_enabled'] = editor
    context['chapter_editor_version'] = _chapter_editor_version() if editor else ''
    response = render(request, 'storehouse.html', context)

    # Prevent browser caching for translated pages
    if language != 'en':
        response['Cache-Control'] = 'no-cache, no-store, must-revalidate, max-age=0'
        response['Pragma'] = 'no-cache'
        response['Expires'] = '0'

    return response
