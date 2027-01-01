from django.urls import reverse
"""
Chapter display handlers for different book types (Genesis, OT, NT).

Each handler processes chapter data with translation support and renders
the appropriate template.
"""

from django.shortcuts import render
from django.db.models import Q
import re
from search.interlinear import href as interlinear_href
from search.verse_layout import verse_close

from search.models import Genesis, VerseTranslation
from search.views.footnote_views import get_footnote, build_notes_html
from translate.translator import (
    book_abbreviations,
    convert_book_name,
    old_testament_books,
    new_testament_books,
)
from search import title_translations
from search.rbt_titles import rbt_books
from search.seo_utils import generate_chapter_schema
from search.translation_utils import (
    SUPPORTED_LANGUAGES, source_fingerprint, is_translation_current, needs_retranslation,
)
from search.db_utils import execute_query, get_db_connection
from search.translation_utils import TRANSLATION_ERROR_PREFIXES
from hebrewtool.debug_utils import set_debug_context, should_emit_debug

from search.seo_utils import _book_names_i18n, book_to_slug, localized_book_name, _get_verse_url
from search.paraphrase import html_hash as paraphrase_html_hash, published_for as published_paraphrase
from search import paraphrase_translation


def _usable_translation(text):
    """False for empty text and for a stored Gemini failure, so readers get the English
    (and the retry banner) instead of an error message in place of the verse."""
    return bool(text) and not text.startswith(TRANSLATION_ERROR_PREFIXES)

import os
from django.contrib.staticfiles import finders


def _static_version(*static_paths):
    """Cache-busting token for unhashed static files: the newest mtime among them, so a
    change to any file that shares the token (e.g. a .js and its .css) busts the cache."""
    mtimes = []
    for static_path in static_paths:
        path = finders.find(static_path)
        try:
            if path:
                mtimes.append(int(os.path.getmtime(path)))
        except OSError:
            pass
    return str(max(mtimes)) if mtimes else ''


def _chapter_editor_version():
    return _static_version('chapter-editor/chapter-editor.js')


def _staff_editing(request, language):
    """Staff reading in English get the inline chapter editor (chapter-editor/)."""
    return language == 'en' and getattr(getattr(request, 'user', None), 'is_staff', False)


def _editable_verse(verse_html, verse, key=None):
    """
    A verse wrapped in a layout-neutral element (display: contents) so the inline chapter
    editor can find and swap it. key names the text when a page shows two per verse
    (Genesis: 'literal:N' for the Hebrew literal; the RBT Translation is just N).
    """
    key_attr = f' data-key="{key}"' if key else ''
    return f'<div class="rbt-verse" data-verse="{verse}"{key_attr} style="display: contents;">{verse_html}</div>'


def _paraphrase_context(request, original_book, chapter_num, language):
    """
    The "Paraphrase" reader view (NT and OT chapter pages): the published English paraphrase,
    or its translation into the page's language (search/paraphrase_translation.py). A missing
    translation is made when a reader first opens the view; a stale one (English edited since)
    shows meanwhile. Staff reading in English also get the Paraphrase Studio
    (chapter-editor/), to generate and publish one.
    """
    staff = _staff_editing(request, language)
    reader_paraphrase = published_paraphrase(original_book, chapter_num)
    translation_state = ''
    if language != 'en' and reader_paraphrase:
        reader_paraphrase, translation_state = paraphrase_translation.state(
            original_book, chapter_num, language, english=reader_paraphrase)
    offered = bool(reader_paraphrase) or translation_state == 'missing'
    return {
        'chapter_editor_enabled': staff,
        'chapter_editor_version': _chapter_editor_version() if staff else '',
        # Published AI paraphrase for the "Paraphrase" reader view.
        'reader_paraphrase': reader_paraphrase,
        'paraphrase_offered': offered,
        'paraphrase_view': offered or staff,
        # 'missing' or 'stale': reader-paraphrase.js asks for a translation when the view opens.
        'paraphrase_translation_state': translation_state if translation_state in ('missing', 'stale') else '',
        # Lets the inline editor detect edits made elsewhere (see paraphrase_api.edit_block).
        'reader_paraphrase_hash': paraphrase_html_hash(reader_paraphrase.html) if reader_paraphrase and staff else '',
        'reader_paraphrase_version': _static_version('reader-paraphrase.js', 'reader-paraphrase.css'),
    }


def _chapter_links(book, chapter_list, chapter_num, language):
    """The chapter selector's links (top and bottom of the page), the current chapter marked."""
    slug = book_to_slug(book)
    links = []
    for number in chapter_list:
        if slug:
            if language and language != 'en':
                href = reverse('chapter_seo_view_lang', kwargs={'lang_code': language, 'book_slug': slug, 'chapter': number})
            else:
                href = reverse('chapter_seo_view', kwargs={'book_slug': slug, 'chapter': number})
        else:
            href = f"?book={book}&chapter={number}&lang={language}"
        if str(number) == str(chapter_num):
            links.append(f'<a href="{href}" class="sanctum-chapter-link is-current" aria-current="page">{number}</a>')
        else:
            links.append(f'<a href="{href}" class="sanctum-chapter-link">{number}</a>')
    return ''.join(links)


def _jump_context(book, chapter_num, language, label):
    """The "go to" picker (components/bible_jump.html) that the reader toolbar puts on the chapter's title."""
    return {
        'jump_label': label,
        'jump_slug': book_to_slug(book) or '',
        'jump_chapter': chapter_num,
        'jump_verse': 0,
        'jump_prefix': f'/{language}' if language and language != 'en' else '',
        'jump_names': _book_names_i18n().get(language, {}) if language and language != 'en' else {},
    }


def _chapter_neighbours(book, chapter_num, chapter_list, language):
    """Previous/next chapter of the same book for the reader dock's arrows:
    {'prev_chapter': {'number', 'url'} or None, 'next_chapter': ...}."""
    numbers = [str(n) for n in (chapter_list or [])]
    current = str(chapter_num)
    slug = book_to_slug(book)

    def link(number):
        if slug:
            if language and language != 'en':
                url = reverse('chapter_seo_view_lang', kwargs={'lang_code': language, 'book_slug': slug, 'chapter': number})
            else:
                url = reverse('chapter_seo_view', kwargs={'book_slug': slug, 'chapter': number})
        else:
            url = f"?book={book}&chapter={number}&lang={language}"
        return {'number': number, 'url': url}

    if current not in numbers:
        return {'prev_chapter': None, 'next_chapter': None}
    i = numbers.index(current)
    return {
        'prev_chapter': link(numbers[i - 1]) if i > 0 else None,
        'next_chapter': link(numbers[i + 1]) if i + 1 < len(numbers) else None,
    }


def handle_genesis_chapter(request, book, chapter_num, results, language, source_book):
    """
    Handle Genesis chapter display with Hebrew literal and paraphrase.
    
    Genesis uses Django ORM and has its own footnote system.
    Supports multi-language translation.
    """
    set_debug_context(request)
    rbt = results['rbt']
    cached_hit = results['cached_hit']
    chapter_list = results['chapter_list']
    notes_sources = []
    
    # Translation tracking
    translation_quota_exceeded = False
    verses_to_translate = {}
    footnotes_to_translate = {}
    book_name_translation = None
    footnotes_collection = {}
    
    if language != 'en':
        # Check which verses need translation
        existing_translations = dict(VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status__in=['completed', 'processing'],
            footnote_id__isnull=True
        ).values_list('verse', 'source_hash'))
        
        for result in rbt:
            if needs_retranslation(existing_translations, int(result.verse), source_fingerprint(result.rbt_reader or '')):
                verses_to_translate[int(result.verse)] = True
        
        # Check if book name needs translation
        book_name_translation = VerseTranslation.objects.filter(
            book=book,
            chapter=0,
            verse=0,
            language_code=language,
            status__in=['completed', 'processing'],
            footnote_id__isnull=True
        ).first()
        
        if not book_name_translation:
            verses_to_translate[0] = True
        
        # Get existing translations
        translated_verses = {}
        translations_qs = VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status='completed',
            footnote_id__isnull=True
        )
        for trans in translations_qs:
            source_text = next((result.rbt_reader or '' for result in rbt if int(result.verse) == trans.verse), '')
            if _usable_translation(trans.verse_text) and is_translation_current(trans.source_hash, source_fingerprint(source_text)):
                translated_verses[trans.verse] = trans.verse_text

    hebrew_literal = ""
    paraphrase = ""
    # Staff get each verse of both texts wrapped for the inline chapter editor.
    staff_editing = _staff_editing(request, language)

    for result in rbt:
        # verse_html = Hebrew Literal (DO NOT translate - always English)
        # verse_reader = Paraphrase (translate this)
        verse_html = result.html  # Always use original English Hebrew Literal
        verse_reader = result.rbt_reader
        
        if language != 'en' and int(result.verse) in translated_verses:
            # Apply translation ONLY to paraphrase (verse_reader), NOT to Hebrew Literal (verse_html)
            verse_reader = translated_verses[int(result.verse)]
        
        # Extract footnotes for translation from both HTML and reader
        if verse_html:
            sup_texts = re.findall(r'\?footnote=([^"&\s]+)', verse_html)
            for sup_text in sup_texts:
                if sup_text not in footnotes_collection:
                    footnote_html = get_footnote(sup_text, book)
                    if footnote_html:
                        footnotes_collection[sup_text] = {
                            'verse': result.verse,
                            'content': footnote_html,
                            'id': sup_text
                        }

        if '</p><p>' in verse_html:
            parts = verse_html.split('</p><p>', 1)
            literal_html = f'{parts[0]}</p><p><span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, result.chapter, result.verse)}">{result.verse}</a> </b></span>{parts[1]}'
        elif verse_html.startswith('<p>'):
            literal_html = f'<p><span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, result.chapter, result.verse)}">{result.verse}</a> </b></span>{verse_html[3:]}'
        else:
            literal_html = f'<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, result.chapter, result.verse)}">{result.verse}</a> </b></span>{verse_html}'

        hebrew_literal += _editable_verse(literal_html, result.verse, f'literal:{result.verse}') if staff_editing else literal_html

        close_text = verse_close(verse_reader)

        if '<h5>' in verse_reader:
            # Use regex to extract everything up to the first </h5> as heading
            h5_match = re.match(r'^(.*?</h5>)(.*)', verse_reader, re.DOTALL)
            if h5_match:
                heading = h5_match.group(1)
                rest = h5_match.group(2)
                reader_html = f'{heading}<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, result.chapter, result.verse)}">{result.verse}</a> </b></span>{rest}{close_text}'
            else:
                reader_html = f'<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, result.chapter, result.verse)}">{result.verse}</a> </b></span>{verse_reader}{close_text}'
        elif not (verse_reader or '').strip():
            # No word-for-word text yet (most verses of Gen 6–50): the verse's literal stands
            # in, so the chapter reads through and the Literal panel can follow every verse.
            # Not wrapped for the chapter editor: what it shows is not the text it would save.
            reader_html = ''
            if (verse_html or '').strip():
                reader_html = (f'<div class="rbt-wfw-literal" data-verse="{result.verse}" style="display: contents;">'
                               f'{literal_html}{"" if verse_html.rstrip().endswith("</p>") else verse_close(verse_html)}</div>')
        else:
            reader_html = f'<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, result.chapter, result.verse)}">{result.verse}</a> </b></span>{verse_reader}{close_text}'
        if reader_html:
            editable = staff_editing and not reader_html.startswith('<div class="rbt-wfw-literal"')
            paraphrase += _editable_verse(reader_html, result.verse) if editable else reader_html

        if result.html:
            notes_sources.append(result.html)
        if result.rbt_reader:
            notes_sources.append(result.rbt_reader)

    # Handle footnote translations
    translated_footnotes = {}
    if language != 'en':
        # Get translated footnotes from database
        for trans in VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status='completed'
        ).exclude(footnote_text__isnull=True).exclude(footnote_text=''):
            if trans.footnote_id:
                if _usable_translation(trans.footnote_text):
                    translated_footnotes[trans.footnote_id] = trans.footnote_text
        
        if footnotes_collection:
            existing_footnote_ids = set(translated_footnotes.keys())
            
            for footnote_key, footnote_data in footnotes_collection.items():
                full_footnote_id = f"{book}-{footnote_key}"
                if full_footnote_id not in existing_footnote_ids:
                    footnotes_to_translate[footnote_key] = True
            
            for footnote_id, footnote_data in footnotes_collection.items():
                full_id = f"{book}-{footnote_id}"
                if full_id in translated_footnotes:
                    footnote_data['content'] = translated_footnotes[full_id]

    commentary = None

    # Store original book name
    original_book = book

    chapters = _chapter_links(original_book, chapter_list, chapter_num, language)
    notes_html = build_notes_html(notes_sources, source_book, chapter_num, translated_footnotes=translated_footnotes)

    # Transform book name for display
    display_book = rbt_books.get(book, book)
    
    # Apply translated book name if available
    # A title translated before the English title changed shows in English until refreshed.
    if language != 'en' and title_translations.current_text(book_name_translation):
        display_book = book_name_translation.verse_text

    standard_book = re.sub(r'(\d+)([a-zA-Z]+)', r'\1 \2', book)
    # Traditional name in the page's language, so a translated page's <title>
    # carries the term readers actually search for.
    seo_book = localized_book_name(standard_book, language)
    meta_title = f"{seo_book} {chapter_num} Hebrew Interlinear | Gospel of the Queen"
    meta_description = f"Read {seo_book} {chapter_num} in the original Hebrew with interlinear translation, BDB, Fuerst & Strong's lexicons, and complete morphological parsing."
    page_title = meta_title
    
    # Determine if translation is needed
    needs_translation = False
    has_failed_translations = False
    failed_translation_count = 0
    if language != 'en':
        if should_emit_debug(book=book, chapter=chapter_num):
            print(f"[SEARCH VIEW DEBUG Genesis] Checking translation needs for {book} ch{chapter_num} lang={language}")
            print(f"[SEARCH VIEW DEBUG Genesis] verses_to_translate count: {len(verses_to_translate)}")
            print(f"[SEARCH VIEW DEBUG Genesis] footnotes_to_translate count: {len(footnotes_to_translate)}")
        verses_missing = {v for v in verses_to_translate.keys() if v != 0}
        if verses_missing:
            needs_translation = True
            if should_emit_debug(book=book, chapter=chapter_num):
                print(f"[SEARCH VIEW DEBUG Genesis] Setting needs_translation=True")
        else:
            if should_emit_debug(book=book, chapter=chapter_num):
                print(f"[SEARCH VIEW DEBUG Genesis] All translations exist, needs_translation=False")

        failed_q = Q(verse_text__startswith='[Translation error') | Q(verse_text__startswith='[Translation parsing error')
        failed_translation_count = VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            footnote_id__isnull=True
        ).filter(failed_q).count()
        has_failed_translations = failed_translation_count > 0

    if language != 'en' and language not in SUPPORTED_LANGUAGES:
        needs_translation = False
    
    context = {
        'chapters': chapters,
        **_chapter_neighbours(original_book, chapter_num, chapter_list, language),
        **_jump_context(original_book, chapter_num, language, f'{seo_book} {chapter_num}'),
        'html': hebrew_literal,
        'paraphrase': paraphrase,
        'commentary': commentary,
        'book': display_book,
        # The traditional name in the page's language, shown beside the RBT title for search.
        'standard_book': seo_book,
        'original_book': original_book,
        'chapter_num': chapter_num,
        'chapter_list': chapter_list,
        'footnotes': footnotes_collection,
        'cache_hit': cached_hit,
        'notes_html': notes_html,
        'supported_languages': SUPPORTED_LANGUAGES,
        'current_language': language,
        'translation_quota_exceeded': translation_quota_exceeded,
        'needs_translation': needs_translation,
        'has_failed_translations': has_failed_translations,
        'failed_translation_count': failed_translation_count,
        **_paraphrase_context(request, original_book, chapter_num, language),
    }
    
    context['jsonld_schemas'] = generate_chapter_schema(
        request, display_book, chapter_num, footnotes_collection,
        url_book=original_book, language=language,
    )
    context['meta_title'] = meta_title
    context['meta_description'] = meta_description
    return render(request, 'chapter.html', {'page_title': page_title, **context})


def handle_nt_chapter(request, book, chapter_num, results, language, source_book):
    """
    Handle New Testament chapter display with Greek text and interlinear.
    
    NT books use PostgreSQL new_testament schema.
    Supports multi-language translation.
    """
    set_debug_context(request)
    chapter_rows = results['chapter_reader']
    html_rows = results['html']
    chapter_list = results['chapter_list']
    cached_hit = results['cached_hit']
    commentary = results['commentary']
    
    if should_emit_debug(book=book, chapter=chapter_num):
        print(f"[RENDER DEBUG] Book: '{book}', Has chapter_rows: {len(chapter_rows) if chapter_rows else 0}")
        print(f"[RENDER DEBUG] Is NT book: {book in new_testament_books}")
    
    if commentary is not None:
        commentary = commentary[0]

    # Translation tracking
    translation_quota_exceeded = False
    verses_to_translate = {}
    footnotes_to_translate = {}
    book_name_translation = None
    
    if language != 'en':
        # Check which verses need translation (completed OR processing)
        existing_translations = dict(VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status__in=['completed', 'processing'],
            footnote_id__isnull=True
        ).values_list('verse', 'source_hash'))
        
        verses_to_translate = {}
        for row in chapter_rows:
            bk, ch_num, vrs, html_verse = row
            if needs_retranslation(existing_translations, int(vrs), source_fingerprint(html_verse)):
                verses_to_translate[int(vrs)] = True
        
        # Check if book name needs translation (stored with verse=0)
        book_name_translation = VerseTranslation.objects.filter(
            book=book,
            chapter=0,
            verse=0,
            language_code=language,
            status__in=['completed', 'processing'],
            footnote_id__isnull=True
        ).first()
        
        if not book_name_translation:
            verses_to_translate[0] = True  # Indicate book name needs translation

        # Collect all translated verses (existing only, new ones fetched via API)
        translated_verses = {}
        translations_qs = VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status='completed',
            footnote_id__isnull=True
        )
        source_hashes = {
            int(vrs): source_fingerprint(html_verse)
            for _bk, _ch, vrs, html_verse in chapter_rows
        }
        for trans in translations_qs:
            if _usable_translation(trans.verse_text) and is_translation_current(trans.source_hash, source_hashes.get(trans.verse)):
                translated_verses[trans.verse] = trans.verse_text
        
        # Apply translations to chapter_rows
        updated_rows = []
        for row in chapter_rows:
            bk, ch_num, vrs, html_verse = row
            if int(vrs) in translated_verses:
                html_verse = translated_verses[int(vrs)]
            updated_rows.append((bk, ch_num, vrs, html_verse))
        chapter_rows = updated_rows

    # Collect footnotes
    footnotes_collection = {}
    
    def query_footnote(book, sup_text):
        """Query footnote from appropriate schema."""
        # Resolve to canonical full name for schema detection; use abbreviation for table/id
        full_book = book if book in new_testament_books or book in old_testament_books else (convert_book_name(book) or book)
        book_abbrev = book_abbreviations.get(full_book, full_book)
        schema = 'new_testament' if full_book in new_testament_books else 'old_testament'

        if should_emit_debug(book=full_book, chapter=chapter_num):
            print(f"[QUERY_FOOTNOTE DEBUG] book='{book}', full='{full_book}', abbrev='{book_abbrev}', sup_text='{sup_text}', schema={schema}")

        abbrev_lower = book_abbrev.lower() # type: ignore
        if schema == 'new_testament' and abbrev_lower[0].isdigit():
            table_name = f"table_{abbrev_lower}_footnotes"
        else:
            table_name = f"{abbrev_lower}_footnotes"

        db_footnote_id = f"{book_abbrev}-{sup_text}"
        try:
            with get_db_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("BEGIN")
                    cursor.execute(f"SET LOCAL search_path TO {schema}")
                    cursor.execute(
                        f"SELECT footnote_html FROM {schema}.{table_name} WHERE footnote_id = %s",
                        (db_footnote_id,)
                    )
                    row = cursor.fetchone()
                    return row[0] if row else None
        except Exception as e:
            print(f"[FOOTNOTE QUERY ERROR] Schema: {schema}, Table: {table_name}, ID: {db_footnote_id}, Error: {e}")
            return None

    # Staff get each verse wrapped so the inline chapter editor can swap a single verse.
    chapter_editor_enabled = _staff_editing(request, language)

    paraphrase = ""
    for row in chapter_rows:
        bk, ch_num, vrs, html_verse = row
        if html_verse:
            close_text = verse_close(html_verse)

            sup_texts = re.findall(r'<sup>(.*?)</sup>', html_verse)
            for sup_text in sup_texts:
                data = query_footnote(bk, sup_text)
                if data:
                    footnotes_collection[sup_text] = {
                        'verse': vrs,
                        'content': data,
                        'id': sup_text
                    }

            if '<h5>' in html_verse:
                # Use regex to extract everything up to the first </h5> as heading
                h5_match = re.match(r'^(.*?</h5>)(.*)', html_verse, re.DOTALL)
                if h5_match:
                    heading = h5_match.group(1)
                    rest = h5_match.group(2)
                    verse_html = f'{heading}<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, chapter_num, vrs)}">{vrs}</a> </b></span>{rest}{close_text}'
                else:
                    verse_html = f'<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, chapter_num, vrs)}">{vrs}</a> </b></span>{html_verse}{close_text}'
            else:
                verse_html = f'<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, chapter_num, vrs)}">{vrs}</a></b></span> {html_verse}{close_text}'

            if chapter_editor_enabled:
                verse_html = _editable_verse(verse_html, vrs)
            paraphrase += verse_html
    
    # Handle footnote translations
    if language != 'en' and footnotes_collection:
        existing_footnote_ids = set()
        for trans in VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status='completed'
        ).exclude(footnote_text__isnull=True).exclude(footnote_text=''):
            if trans.footnote_id:
                existing_footnote_ids.add(trans.footnote_id)
        
        footnotes_to_translate = {}
        for footnote_key, footnote_data in footnotes_collection.items():
            full_footnote_id = f"{book}-{footnote_key}"
            if full_footnote_id not in existing_footnote_ids:
                footnotes_to_translate[footnote_key] = True

        # Apply translated footnotes (existing ones only)
        translated_footnotes = {}
        for trans in VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status='completed'
        ).exclude(footnote_text__isnull=True).exclude(footnote_text=''):
            if trans.footnote_id:
                if _usable_translation(trans.footnote_text):
                    translated_footnotes[trans.footnote_id] = trans.footnote_text
        
        for footnote_id, footnote_data in footnotes_collection.items():
            full_id = f"{book}-{footnote_id}"
            if full_id in translated_footnotes:
                footnote_data['content'] = translated_footnotes[full_id]

    # Store original book name BEFORE transformation for API calls
    original_book = book
    
    chapters = _chapter_links(original_book, chapter_list, chapter_num, language)

    # Transform book name for display only
    standard_book = re.sub(r'(\d+)([a-zA-Z]+)', r'\1 \2', book)
    display_book = rbt_books.get(standard_book, standard_book)
    
    # Apply translated book name if available for page display only
    # A title translated before the English title changed shows in English until refreshed.
    if language != 'en' and title_translations.current_text(book_name_translation):
        display_book = book_name_translation.verse_text
        
    # Traditional name in the page's language, so a translated page's <title>
    # carries the term readers actually search for.
    seo_book = localized_book_name(standard_book, language)
    meta_title = f"{seo_book} {chapter_num} Greek Interlinear | Gospel of the Queen"
    meta_description = f"Read {seo_book} {chapter_num} in the original Greek with interlinear translation, Strong's lexicon, and complete morphological parsing/Logeion links."
    page_title = meta_title
    
    needs_translation = False
    has_failed_translations = False
    failed_translation_count = 0
    if language != 'en':
        if should_emit_debug(book=book, chapter=chapter_num):
            print(f"[SEARCH VIEW DEBUG] Checking translation needs for {book} ch{chapter_num} lang={language}")
            print(f"[SEARCH VIEW DEBUG] verses_to_translate count: {len(verses_to_translate)}")
            print(f"[SEARCH VIEW DEBUG] footnotes_to_translate count: {len(footnotes_to_translate)}")
            if verses_to_translate:
                print(f"[SEARCH VIEW DEBUG] Missing verse numbers: {list(verses_to_translate.keys())[:10]}")
            if footnotes_to_translate:
                print(f"[SEARCH VIEW DEBUG] Missing footnote keys: {list(footnotes_to_translate.keys())[:10]}")
        # Only auto-translate when actual verse translations are missing (ignore book-name-only and footnotes)
        verses_missing = {v for v in verses_to_translate.keys() if v != 0}

        if verses_missing:
            needs_translation = True
            if should_emit_debug(book=book, chapter=chapter_num):
                print(f"[SEARCH VIEW DEBUG] Setting needs_translation=True")
        else:
            if should_emit_debug(book=book, chapter=chapter_num):
                print(f"[SEARCH VIEW DEBUG] All translations exist, needs_translation=False")

        failed_q = Q(verse_text__startswith='[Translation error') | Q(verse_text__startswith='[Translation parsing error')
        failed_translation_count = VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            footnote_id__isnull=True
        ).filter(failed_q).count()
        has_failed_translations = failed_translation_count > 0

    if language != 'en' and language not in SUPPORTED_LANGUAGES:
        needs_translation = False
            
    context = {
        'cache_hit': cached_hit,
        'chapters': chapters,
        **_chapter_neighbours(original_book, chapter_num, chapter_list, language),
        **_jump_context(original_book, chapter_num, language, f'{seo_book} {chapter_num}'),
        'html': "",  # NT literal
        'paraphrase': paraphrase,
        'book': display_book,
        # The traditional name in the page's language, shown beside the RBT title for search.
        'standard_book': seo_book,
        'original_book': original_book,
        'chapter_num': chapter_num,
        'chapter_list': chapter_list,
        'footnotes': footnotes_collection,
        'current_language': language,
        'supported_languages': SUPPORTED_LANGUAGES,
        'translation_quota_exceeded': translation_quota_exceeded,
        'needs_translation': needs_translation,
        'has_failed_translations': has_failed_translations,
        'failed_translation_count': failed_translation_count,
        **_paraphrase_context(request, original_book, chapter_num, language),
    }

    context['jsonld_schemas'] = generate_chapter_schema(
        request, original_book, chapter_num, footnotes_collection,
        url_book=original_book, language=language,
    )
    context['meta_title'] = meta_title
    context['meta_description'] = meta_description

    context['interlinear_url'] = interlinear_href(original_book, chapter_num)

    return render(request, 'nt_chapter.html', {'page_title': page_title, **context})


def handle_ot_chapter(request, book, chapter_num, results, language, source_book):
    """
    Handle Old Testament chapter display (excluding Genesis).
    
    OT books use PostgreSQL old_testament schema.
    Supports Hebrew literal and paraphrase with multi-language translation.
    """
    set_debug_context(request)
    chapter_rows = results['chapter_reader']
    html_rows = results['html']
    chapter_list = results['chapter_list']
    cached_hit = results['cached_hit']
    commentary = results['commentary']
    
    if should_emit_debug(book=book, chapter=chapter_num):
        print(f"[RENDER DEBUG] Book: '{book}', Has chapter_rows: {len(chapter_rows) if chapter_rows else 0}")
        print(f"[RENDER DEBUG] Is OT book: {book in old_testament_books}")
    
    if commentary is not None:
        commentary = commentary[0]

    # Translation tracking
    translation_quota_exceeded = False
    verses_to_translate = {}
    footnotes_to_translate = {}
    book_name_translation = None
    translated_footnotes = {}
    
    # Build verse_data from html_rows (already grouped by verse) - NOT chapter_rows (word-level)
    sorted_verse_keys = sorted(html_rows.keys(), key=lambda x: int(x) if x.isdigit() else float('inf'))
    
    if language != 'en':
        # Check which verses need translation
        existing_translations = dict(VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status__in=['completed', 'processing'],
            footnote_id__isnull=True
        ).values_list('verse', 'source_hash'))
        
        # Build verse_data from html_rows (one entry per verse)
        verse_data = []
        for vrs_key in sorted_verse_keys:
            eng_literal, html_paraphrase = html_rows[vrs_key]
            verse_num_int = int(vrs_key) if vrs_key.isdigit() else float('inf')
            verse_data.append((verse_num_int, vrs_key, html_paraphrase))
        
        # Check which verses need translation
        for verse_num_int, vrs, html_verse in verse_data:
            if needs_retranslation(existing_translations, verse_num_int, source_fingerprint(html_verse)):
                verses_to_translate[verse_num_int] = True
        
        # Check if book name needs translation
        book_name_translation = VerseTranslation.objects.filter(
            book=book,
            chapter=0,
            verse=0,
            language_code=language,
            status__in=['completed', 'processing'],
            footnote_id__isnull=True
        ).first()
        
        if not book_name_translation:
            verses_to_translate[0] = True
        
        # Get existing translations
        translated_verses = {}
        translations_qs = VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status='completed',
            footnote_id__isnull=True
        )
        for trans in translations_qs:
            source_text = next((item[2] for item in verse_data if item[0] == trans.verse), '')
            if _usable_translation(trans.verse_text) and is_translation_current(trans.source_hash, source_fingerprint(source_text)):
                translated_verses[trans.verse] = trans.verse_text
        
        # Apply translations to verses
        updated_verse_data = []
        for verse_num_int, vrs, html_verse in verse_data:
            if verse_num_int in translated_verses:
                html_verse = translated_verses[verse_num_int]
            updated_verse_data.append((verse_num_int, vrs, html_verse))
        verse_data = updated_verse_data
    else:
        # For English, build verse_data from html_rows
        verse_data = []
        for vrs_key in sorted_verse_keys:
            eng_literal, html_paraphrase = html_rows[vrs_key]
            verse_num_int = int(vrs_key) if vrs_key.isdigit() else float('inf')
            verse_data.append((verse_num_int, vrs_key, html_paraphrase))
    
    # Collect footnotes from verse HTML
    footnotes_collection = {}
    paraphrase = ""
    # Staff get each verse wrapped for the inline chapter editor.
    staff_editing = _staff_editing(request, language)

    # Process sorted verses
    for verse_num, vrs, html_verse in verse_data:
        # Strip leading zeros for display and links
        display_vrs = vrs.lstrip('0') or '0'
        if html_verse:
            # Extract footnote references from verse HTML
            sup_texts = re.findall(r'\?footnote=([^"&\s]+)', html_verse)
            for sup_text in sup_texts:
                if sup_text not in footnotes_collection:
                    footnote_html = get_footnote(sup_text, source_book)
                    if footnote_html:
                        footnotes_collection[sup_text] = {
                            'verse': display_vrs,
                            'content': footnote_html,
                            'id': sup_text
                        }
            
            close_text = verse_close(html_verse)
            if '<h5>' in html_verse:
                # Use regex to extract everything up to the first </h5> as heading
                h5_match = re.match(r'^(.*?</h5>)(.*)', html_verse, re.DOTALL)
                if h5_match:
                    heading = h5_match.group(1)
                    rest = h5_match.group(2)
                    verse_html = f'{heading}<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, chapter_num, display_vrs)}">{display_vrs}</a> </b></span>{rest}{close_text}'
                else:
                    verse_html = f'<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, chapter_num, display_vrs)}">{display_vrs}</a> </b></span>{html_verse}{close_text}'
            else:
                verse_html = f'<span class="verse_ref" style="display: none;"><b><a href="{_get_verse_url(language, book, chapter_num, display_vrs)}">{display_vrs}</a></b></span> {html_verse}'
                verse_html += close_text
            paraphrase += _editable_verse(verse_html, display_vrs) if staff_editing else verse_html

    # Handle footnote translations
    if language != 'en' and footnotes_collection:
        existing_footnote_ids = set()
        for trans in VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status='completed'
        ).exclude(footnote_text__isnull=True).exclude(footnote_text=''):
            if trans.footnote_id:
                existing_footnote_ids.add(trans.footnote_id)
        
        for footnote_key, footnote_data in footnotes_collection.items():
            full_footnote_id = f"{book}-{footnote_key}"
            if full_footnote_id not in existing_footnote_ids:
                footnotes_to_translate[footnote_key] = True
        
        # Apply translated footnotes
        translated_footnotes = {}
        for trans in VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            status='completed'
        ).exclude(footnote_text__isnull=True).exclude(footnote_text=''):
            if trans.footnote_id:
                if _usable_translation(trans.footnote_text):
                    translated_footnotes[trans.footnote_id] = trans.footnote_text
        
        for footnote_id, footnote_data in footnotes_collection.items():
            full_id = f"{book}-{footnote_id}"
            if full_id in translated_footnotes:
                footnote_data['content'] = translated_footnotes[full_id]

    # Compile the Hebrew Literal
    hebrew_literal = ""
    sorted_keys = sorted(html_rows.keys(), key=lambda x: int(x) if x.isdigit() else float('inf'))

    for key in sorted_keys:
        english_literal = html_rows[key][0]
        words_str = english_literal if english_literal is not None else ''

        display_key = key.lstrip('0') or '0'
        hebrew_literal += (
            f'<span class="verse_ref" style="display: none;">'
            f'<b><a href="{_get_verse_url(language, book, chapter_num, display_key)}">{display_key}</a> </b></span>'
            f'{words_str}<br>'
        )
    
    # Store original book name BEFORE transformation
    original_book = book
    
    chapters = _chapter_links(original_book, chapter_list, chapter_num, language)

    # Transform book name for display
    standard_book = re.sub(r'(\d+)([a-zA-Z]+)', r'\1 \2', book)
    display_book = rbt_books.get(standard_book, standard_book)
    
    # Apply translated book name if available for page display only
    # A title translated before the English title changed shows in English until refreshed.
    if language != 'en' and title_translations.current_text(book_name_translation):
        display_book = book_name_translation.verse_text
    
    # Traditional name in the page's language, so a translated page's <title>
    # carries the term readers actually search for.
    seo_book = localized_book_name(standard_book, language)
    meta_title = f"{seo_book} {chapter_num} Hebrew Interlinear | Gospel of the Queen"
    meta_description = f"Read {seo_book} {chapter_num} in the original Hebrew with interlinear translation, BDB, Fuerst & Strong's lexicons, and complete morphological parsing."
    page_title = meta_title
    
    notes_html = build_notes_html([paraphrase, hebrew_literal], source_book, chapter_num, translated_footnotes=translated_footnotes)
    
    # Determine if translation is needed
    needs_translation = False
    has_failed_translations = False
    failed_translation_count = 0
    if language != 'en':
        if should_emit_debug(book=book, chapter=chapter_num):
            print(f"[SEARCH VIEW DEBUG OT] Checking translation needs for {book} ch{chapter_num} lang={language}")
            print(f"[SEARCH VIEW DEBUG OT] verses_to_translate count: {len(verses_to_translate)}")
            print(f"[SEARCH VIEW DEBUG OT] footnotes_to_translate count: {len(footnotes_to_translate)}")
        # Only auto-translate when actual verse translations are missing (ignore book-name-only and footnotes)
        verses_missing = {v for v in verses_to_translate.keys() if v != 0}

        if verses_missing:
            needs_translation = True
            if should_emit_debug(book=book, chapter=chapter_num):
                print(f"[SEARCH VIEW DEBUG OT] Setting needs_translation=True")
        else:
            if should_emit_debug(book=book, chapter=chapter_num):
                print(f"[SEARCH VIEW DEBUG OT] All translations exist, needs_translation=False")

        failed_q = Q(verse_text__startswith='[Translation error') | Q(verse_text__startswith='[Translation parsing error')
        failed_translation_count = VerseTranslation.objects.filter(
            book=book,
            chapter=chapter_num,
            language_code=language,
            footnote_id__isnull=True
        ).filter(failed_q).count()
        has_failed_translations = failed_translation_count > 0

    if language != 'en' and language not in SUPPORTED_LANGUAGES:
        needs_translation = False
    
    context = {
        'chapters': chapters,
        **_chapter_neighbours(original_book, chapter_num, chapter_list, language),
        **_jump_context(original_book, chapter_num, language, f'{seo_book} {chapter_num}'),
        'html': hebrew_literal,
        'paraphrase': paraphrase,
        'commentary': commentary,
        'book': display_book,
        # The traditional name in the page's language, shown beside the RBT title for search.
        'standard_book': seo_book,
        'original_book': original_book,
        'chapter_num': chapter_num,
        'chapter_list': chapter_list,
        'footnotes': footnotes_collection,
        'notes_html': notes_html,
        'supported_languages': SUPPORTED_LANGUAGES,
        'current_language': language,
        'translation_quota_exceeded': translation_quota_exceeded,
        'needs_translation': needs_translation,
        'has_failed_translations': has_failed_translations,
        'failed_translation_count': failed_translation_count,
        'cache_hit': cached_hit,
        **_paraphrase_context(request, original_book, chapter_num, language),
    }
    
    context['jsonld_schemas'] = generate_chapter_schema(
        request, original_book, chapter_num, footnotes_collection,
        url_book=original_book, language=language,
    )
    context['meta_title'] = meta_title
    context['meta_description'] = meta_description
    
    return render(request, 'chapter.html', {'page_title': page_title, **context})
