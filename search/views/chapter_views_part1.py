"""
Core chapter and verse display views.

Contains the central get_results() function that fetches verse data across
all Bible books (Genesis, OT, NT) and handles chapter/verse rendering.
"""

import re
import os
import json
import logging
import time
import calendar
from datetime import datetime, timedelta
from collections import OrderedDict
from urllib.parse import urlencode
from html import escape

from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect
from django.core.cache import cache
from django.db import connection
from django.db.models import Q, Max, Min
from django.views.decorators.csrf import csrf_exempt
from dateutil.relativedelta import relativedelta
import pythonbible as bible
from pythonbible.errors import InvalidBookError, InvalidChapterError, InvalidVerseError
from bs4 import BeautifulSoup

from search.models import Genesis, GenesisFootnotes, EngLXX, LITV, TranslationUpdates, VerseTranslation
from search.db_utils import INTERLINEAR_CACHE_VERSION, get_db_connection, execute_query, table_has_column
from search.views.footnote_views import get_footnote, build_notes_html
from search.brenton_versification import brenton_label, brenton_reference
from search.english_versification import english_note, english_reference
from search.translation_utils import SUPPORTED_LANGUAGES
from translate.translator import (
    book_abbreviations, convert_book_name,
    old_testament_books, new_testament_books, nt_abbrev,
    build_heb_interlinear, replace_words,
    ot_prev_next_references, extract_footnote_references, load_json
)
from search.greek_headwords import logeion_headword, logeion_url, perseus_morph_url, plain_word
from search.greek_occurrences import occurrence_link
from search.greek_variants import splice_rbt_words, variants_note_html, verse_variants
from search.seo_utils import _get_verse_url
from search.seo_utils import book_to_slug
from search.rbt_titles import rbt_books

logger = logging.getLogger(__name__)

# Cache version for interlinear data


def home(request):
    """Root home page."""
    return HttpResponse("You're at the home page.")


@csrf_exempt
def update_count(request):
    """Get count of translation updates for today."""
    if request.method in ('GET', 'HEAD'):
        today = datetime.now()

        start_date = today.replace(hour=0, minute=0, second=0, microsecond=0)
        end_date = today.replace(hour=23, minute=59, second=59, microsecond=999999)

        update_count = TranslationUpdates.objects.filter(
            date__range=[start_date, end_date]
        ).count()

        response = JsonResponse({'updateCount': update_count})
        response["Access-Control-Allow-Origin"] = "*"
        response["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        response["Access-Control-Allow-Headers"] = "Content-Type"

        return response


def _parse_ref_to_chapter(ref_str):
    """Parse a reference string to (book_abbreviation, chapter_number) or None."""
    ref_str = re.sub(r'\s*-\s*\S+$', '', ref_str.strip())
    # Dot format: 'Job.1.21', '1Ki.18.16', 'Act.16.3'
    dot_match = re.match(r'^([A-Za-z0-9]+)\.(\d+)\.', ref_str)
    if dot_match:
        return dot_match.group(1), int(dot_match.group(2))
    # Space:colon format: 'Acts 16:3', '1 John 1:5', 'Genesis 10:22'
    space_match = re.match(r'^(.+?)\s+(\d+):', ref_str)
    if space_match:
        book_name = space_match.group(1).strip()
        chapter = int(space_match.group(2))
        abbrev = book_abbreviations.get(book_name, book_name)
        return abbrev, chapter
    return None


def _parse_ref_verse_num(ref_str):
    """Extract the verse number from a reference string, or None."""
    ref_str = re.sub(r'\s*-\s*\S+$', '', ref_str.strip())
    dot_match = re.match(r'^[A-Za-z0-9]+\.\d+\.(\d+)', ref_str)
    if dot_match:
        return int(dot_match.group(1))
    space_match = re.match(r'^.+?\s+\d+:(\d+)', ref_str)
    if space_match:
        return int(space_match.group(1))
    return None


def _get_recently_completed_chapters(days=365, limit=5):
    """Return the most recently completed chapters across OT and NT.

    A chapter is "recently completed" if its last verse was *first* saved
    within the lookback window.  This prevents re-editing old chapters from
    surfacing them as newly completed.

    Qualification:
    - NT: all verses filled in DB AND completion_date within lookback window
          AND at least 50% of verses have an audit record
    - OT: same criteria, but audit coverage threshold is 30% due to the []
          bulk-edit bug that caused some OT refs to be lost
    """
    abbrev_to_name = {}
    for name, abbrev in book_abbreviations.items():
        if abbrev not in abbrev_to_name:
            abbrev_to_name[abbrev] = name

    cutoff = datetime.now() - timedelta(days=days)

    def _naive(dt):
        """Strip timezone so naive/aware comparisons don't raise."""
        if hasattr(dt, 'tzinfo') and dt.tzinfo is not None:
            return dt.replace(tzinfo=None)
        return dt

    try:
        # -- Batch-fetch ALL entries (for first-save dating) --
        all_entries = list(
            TranslationUpdates.objects
            .exclude(reference='[]')
            .values_list('reference', 'date')
        )
        # Build per-chapter per-verse first-save dates
        verse_first_save = {}   # (abbrev, chapter) -> {verse_num: earliest_date}
        for ref_str, dt in all_entries:
            parsed = _parse_ref_to_chapter(ref_str)
            if not parsed:
                continue
            v = _parse_ref_verse_num(ref_str)
            if v is None:
                continue
            key = parsed
            if key not in verse_first_save:
                verse_first_save[key] = {}
            if v not in verse_first_save[key] or dt < verse_first_save[key][v]:
                verse_first_save[key][v] = dt

        def _completion_dt(first_saves, total):
            """Return the datetime when a chapter was effectively completed.

            Chapters are worked sequentially, so the completion date is the
            first-save date of the highest-numbered verse that has an audit
            record.  Using max(values()) would be wrong because a later spot-
            edit to an early verse (e.g. Acts 21:7 on Apr 8 when the chapter
            was really done Mar 23) would incorrectly push the date forward.
            """
            if not first_saves:
                return None
            highest_verse = max(first_saves.keys())
            return first_saves[highest_verse]

        recently_completed = []

        # -- NT completed chapters --
        nt_rows = execute_query(
            """SELECT book, chapter, COUNT(*) AS total,
                      COUNT(CASE WHEN rbt IS NOT NULL AND TRIM(rbt) != '' THEN 1 END) AS filled
               FROM new_testament.nt GROUP BY book, chapter""",
            fetch='all',
        )
        for book_abbrev, chapter, total, filled in (nt_rows or []):
            if total == 0 or filled < total:
                continue
            chapter = int(chapter)
            first_saves = verse_first_save.get((book_abbrev, chapter), {})
            if not first_saves:
                continue
            # Completion date = first-save of highest-numbered verse in chapter
            completion_dt = _completion_dt(first_saves, total)
            if _naive(completion_dt) < cutoff:
                continue  # Completed too long ago; skip
            # Require at least 50% of verses to have an audit record so we
            # don't surface chapters that only have a handful of spot-edits
            if len(first_saves) < total * 0.50:
                continue
            display_name = abbrev_to_name.get(book_abbrev, book_abbrev)
            recently_completed.append({
                'book': display_name,
                'chapter': chapter,
                'total_verses': total,
                'last_updated': _naive(completion_dt).date(),
                '_sort_dt': _naive(completion_dt),
                'testament': 'NT',
                'url': f'?book={display_name.replace(" ", "_")}&chapter={chapter}&verse=1',
            })

        # -- OT completed chapters --
        ot_rows = execute_query(
            """SELECT book, chapter, COUNT(*) AS total,
                      COUNT(CASE WHEN html IS NOT NULL AND TRIM(html) != '' THEN 1 END) AS filled
               FROM old_testament.ot GROUP BY book, chapter""",
            fetch='all',
        )
        for book_abbrev, chapter, total, filled in (ot_rows or []):
            if total == 0 or filled < total:
                continue
            chapter = int(chapter)
            first_saves = verse_first_save.get((book_abbrev, chapter), {})
            if not first_saves:
                continue
            completion_dt = _completion_dt(first_saves, total)
            if _naive(completion_dt) < cutoff:
                continue
            # Lower audit-coverage threshold for OT due to [] bulk-edit data loss
            if len(first_saves) < total * 0.30:
                continue
            display_name = abbrev_to_name.get(book_abbrev, book_abbrev)
            recently_completed.append({
                'book': display_name,
                'chapter': chapter,
                'total_verses': total,
                'last_updated': _naive(completion_dt).date(),
                '_sort_dt': _naive(completion_dt),
                'testament': 'OT',
                'url': f'?book={display_name.replace(" ", "_")}&chapter={chapter}&verse=1',
            })

        def _sort_key(x):
            dt = x['_sort_dt']
            # Strip timezone if present so comparison is always naive
            if hasattr(dt, 'tzinfo') and dt.tzinfo is not None:
                dt = dt.replace(tzinfo=None)
            return dt

        recently_completed.sort(key=_sort_key, reverse=True)
        return recently_completed[:limit]

    except Exception as e:
        import logging
        logging.getLogger(__name__).exception('Error fetching recently completed chapters: %s', e)
        return []


def updates(request):
    """
    Translation updates page showing changes by date or month.
    Entire page is cached for 12 hours, keyed by query params.
    
    Query params:
    - date: Show updates for specific date (YYYY-MM-DD)
    - month: Show updates for specific month number
    """
    date_param = request.GET.get('date', '')
    month_param = request.GET.get('month', '')

    cache_key = f'updates_page_v5_{date_param}_{month_param}'
    cached_response = cache.get(cache_key)
    if cached_response is not None:
        return cached_response

    today = datetime.now()

    if date_param:
        try:
            date = datetime.strptime(date_param, '%Y-%m-%d')
            start_date = datetime.combine(date, datetime.min.time())
            end_date = datetime.combine(date, datetime.max.time())
            results = TranslationUpdates.objects.filter(date__range=[start_date, end_date])
            previous_month = (date - relativedelta(months=1)).strftime('%m')
        except ValueError:
            results = TranslationUpdates.objects.none()
            previous_month = None

    elif month_param:
        try:
            current_year = datetime.now().year
            results = TranslationUpdates.objects.filter(
                date__month=int(month_param),
                date__year=current_year
            )
            
            current_month = int(month_param)
            previous_month = (current_month - 2) % 12 + 1
            month_param = calendar.month_name[int(month_param)]
        except (ValueError, IndexError) as e:
            print(f'Error: {e}')
            results = TranslationUpdates.objects.none()
            previous_month = None
    else:
        start_date = today.replace(day=1)
        end_date = (today + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        results = TranslationUpdates.objects.filter(date__range=[start_date, end_date])
        current_month = today.strftime('%m')
        previous_month = (datetime.now() - relativedelta(months=1)).strftime('%m')

    current_month = today.strftime('%m')
    current_day = today.strftime('%Y-%m-%d')

    def parse_and_construct_url(reference):
        if '.' in reference:
            ref = reference.split('.')
            
            if len(ref) == 3:
                bookref_raw = ref[0]
                converted_bookref = convert_book_name(bookref_raw)
                bookref = converted_bookref if converted_bookref else bookref_raw
                if bookref:
                    bookref = bookref.capitalize()
                    bookref = bookref.replace(' ', '_')
                else:
                    return None

                chapter = ref[1]
                verse = ref[2]
                if '-' in verse:
                    verse = verse.split('-')[0]
                url = f'?book={bookref}&chapter={chapter}&verse={verse}'
            else:
                url = 'None'
        else:
            parts = reference.split()
            book = parts[0]
            chapter, verse = map(int, parts[1].split(':'))
            url = f'?book={book}&chapter={chapter}&verse={verse}'

        return url
    
    update_entries = []
    for result in results:
        reference_value = result.reference
        if result.version == 'Hebrew Footnote':
            reference_value = re.sub(r'\s*-\s*\d+\s*$', '', reference_value)

        try:
            url = parse_and_construct_url(reference_value)
        except Exception:
            url = None

        raw_date = result.date
        if isinstance(raw_date, datetime):
            display_date = raw_date.date()
        else:
            display_date = raw_date

        update_entries.append({
            'date': display_date,
            'reference': reference_value,
            'version': result.version,
            'url': url,
        })

    completion_data = cache.get('recently_completed_chapters_v4')
    if completion_data is None:
        completion_data = _get_recently_completed_chapters()
        cache.set('recently_completed_chapters_v4', completion_data, 12 * 60 * 60)

    context = {
        'month': month_param if month_param else date_param if date_param else datetime.now().strftime('%B %Y'),
        'updates': update_entries,
        'update_count': len(update_entries),
        'previous_month': previous_month,
        'current_month': current_month,
        'current_day': current_day,
        'recently_completed': completion_data,
    }

    response = render(request, 'updates.html', context)
    cache.set(cache_key, response, 12 * 60 * 60)  # 12 hours
    return response


def fetch_greek_interlinear_rows(book, chapter_num, verse_num):
    """
    Return the Greek interlinear words for one NT verse as the Greek text the RBT translates
    (Westcott-Hort) reads them: rbt_greek.strongs_greek's words, with the RBT text's own words
    put in where the interlinear has another reading (search/greek_variants.py).

    strongs/lemma/english have the interlinear replacements applied; raw_lemma and
    raw_english keep the stored values. logeion is the word's dictionary headword (the stored
    lemma is the inflected word). kind is 'text', 'rbt' (an RBT-text word the interlinear
    lacks, e.g. ἕλιγμα in John 19:39) or 'variant' (a word the RBT text lacks: μίγμα, kept
    beside the word that replaced it); variant is the note for a 'variant' word, else None;
    note explains an 'rbt' or 'variant' word, edition names a variant's edition, and group
    joins a reading to the words it replaces.
    """
    book_abbrev = book_abbreviations.get(book, book)
    verse_ref = f'{book_abbrev}.{chapter_num}.{verse_num}'
    sql_query = """
        SELECT verse, strongs, translit, lemma, english, morph, morph_desc
        FROM rbt_greek.strongs_greek
        WHERE verse LIKE %s
        ORDER BY id ASC;
    """
    rows = execute_query(sql_query, (f'{verse_ref}-%',), fetch='all') or []

    words = []
    for row in rows:
        try:
            token_key, strongs, translit, lemma, english, morph, morph_desc = row
            shown_strongs, shown_lemma, shown_english = replace_words(strongs, lemma, english)
        except Exception as e:
            print(f"[ERROR] Exception reading interlinear row: {e}, row data: {row}")
            continue
        words.append({
            'seq': token_key.rsplit('-', 1)[-1],
            'logeion': logeion_headword(token_key, strongs, lemma),
            'strongs': shown_strongs,
            'translit': translit,
            'lemma': shown_lemma,
            'english': shown_english,
            'morph': morph,
            'morph_desc': morph_desc,
            'raw_lemma': lemma,
            'raw_english': english,
        })

    column = splice_rbt_words(words, verse_variants(verse_ref)) if words else []
    for n, word in enumerate(column):
        if word['kind'] == 'rbt':
            shown_strongs, shown_lemma, shown_english = replace_words(
                word['strongs'], word['lemma'], word['english'])
            word.update({
                'seq': None,
                'logeion': logeion_headword(f'{verse_ref}-rbt{n}', word['strongs'], word['lemma']),
                'strongs': shown_strongs,
                'lemma': shown_lemma,
                'english': shown_english,
                'raw_lemma': word['lemma'],
                'raw_english': word['english'],
            })
    return column


STRONGS_GREEK_MAX = 5624     # Strong's own numbers; TAGNT's extended ones (ἕλιγμα 9993) have no page


def greek_word_cell(word):
    """One word of the NT interlinear column (fetch_greek_interlinear_rows) as HTML."""
    strongs, lemma, english = word['strongs'], word['lemma'], word['english']
    translit, morph, morph_desc = word['translit'] or '', word['morph'] or '', word['morph_desc'] or ''
    classes = 'tablefloat'
    tag = ''
    if word['kind'] == 'variant':
        classes += ' nt-variant-absent'
        tag = (f'<span class="nt-variant-tag" title="Not in the Greek text the RBT translates">'
               f'{escape(word["edition"] or "variant")}</span>')
    elif word.get('na27'):
        # A word NA27/UBS4 add to Westcott-Hort, which the RBT keeps ([Ἰησοῦν] in Mat 27:16)
        classes += ' nt-variant-na27' + (' nt-variant-rbt' if word['kind'] == 'rbt' else '')
        tag = ('<span class="nt-variant-tag" title="Not in Westcott-Hort; NA27 and UBS4 have it '
               'from the earliest witnesses, and the RBT keeps it">NA27 · UBS4</span>')
    elif word['kind'] == 'rbt':
        classes += ' nt-variant-rbt'
        tag = ('<span class="nt-variant-tag" title="The Greek text the RBT translates: Westcott-Hort, '
               'with the words NA27 and UBS4 add">Westcott-Hort</span>')
    title = f' title="{escape(word["note"])}"' if word.get('note') else ''
    html = f'<table class="{classes}"{title}>\n<tbody>\n'
    html += '<tr>\n<td class="interlinear" height="160" valign="middle" align="left">\n'
    html += tag
    number = re.sub(r'[^0-9]', '', str(strongs or ''))
    if number and int(number) <= STRONGS_GREEK_MAX:
        html += (f'<span class="pos"><a href="https://biblehub.com/greek/{strongs}.htm" '
                 f'target="_blank">Strongs {strongs}</a></span>&nbsp;')
        html += occurrence_link(number)     # count + bar -> /word/greek/<n>/
    else:
        html += '<span class="pos">&nbsp;</span>'
    html += '<br>\n'
    html += (f'<div class="strongsnt2"> <a href="{logeion_url(word["logeion"])}" target="_blank" '
             f'title="{word["logeion"]}">Λογεῖον</a></div>\n')
    html += (f'<span class="strongsnt2"> <a href="{perseus_morph_url(plain_word(lemma))}" '
             'target="_blank">Perseus</a></span><br>\n')
    html += f'<span class="translit">{translit}</span><br>\n'
    html += f'<span class="greek">{plain_word(lemma)}</span><br>\n'
    html += (f'<span class="eng" data-strongs="{strongs}" data-lemma="{lemma}" '
             f'contenteditable="false">{english}</span><br>\n')
    color = "#000"
    if "Feminine" in morph_desc:
        color = "#FF1493"
    elif "Masculine" in morph_desc:
        color = "blue"
    html += (f'<a href="https://www.realbible.tech/greek-parsing/"><span class="morph" '
             f'title="{morph_desc}" style="color: {color};">{morph}</span></a>\n')
    html += '</td>\n</tr>\n</tbody>\n</table>\n'
    return html


def get_results(book, chapter_num, verse_num=None, language='en'):
    """
    Central function for fetching verse/chapter data from all Bible sources.
    
    Handles:
    - Genesis (Django ORM)
    - Old Testament books (old_testament schema)
    - New Testament books (new_testament schema)
    - Hebrew interlinear data (old_testament.hebrewdata)
    - Greek interlinear data (rbt_greek.strongs_greek)
    - Footnotes across all sources
    - Smith Literal Translation and Brenton LXX
    - Caching for performance
    
    Args:
        book: Book name (e.g., 'Genesis', '1 John')
        chapter_num: Chapter number
        verse_num: Verse number (None for whole chapter)
        language: Language code for translations (default: 'en')
    
    Returns:
        dict: Comprehensive verse/chapter data including:
            - rbt: RBT translation HTML
            - hebrew/greek: Original language text
            - interlinear: Word-by-word analysis
            - footnotes: Footnote content
            - chapter_list: Available chapters
            - cached_hit: Whether data came from cache
    """
    # Initialize all return variables
    rbt_nt = None
    rbt_greek = None
    rbt_text = None
    rbt_html = None
    rbt_heb = None
    eng_lxx = None
    replacements = None
    footnote_contents = None
    next_ref = None
    prev_ref = None
    previous_footnote = None
    next_footnote = None
    chapter_footnotes = None
    current_verse_footnotes = []
    record_id = None
    verse_id = None
    chapter_list = None
    rbt_paraphrase = None
    interlinear = None
    linear_english = None
    cached_hit = False
    strong_row = None
    english_row = None
    hebrew_row = None
    morph_row = None
    hebrew_clean = None
    commentary = None
    entries = None
    hebrew_cards = None
    hebrewdata_rows: list[dict[str, object]] = []

    def build_empty_result():
        return {
            "chapter_list": [],
            "rbt_greek": None,
            "interlinear": '',
            "slt": None,
            "litv": None,
            "eng_lxx": None,
            "rbt_text": None,
            "rbt": None,
            "rbt_paraphrase": None,
            "hebrew": None,
            "footnote_content": [],
            "current_verse_footnotes": [],
            "previous_footnote": None,
            "next_footnote": None,
            "next_ref": None,
            "prev_ref": None,
            "record_id": None,
            "verse_id": None,
            "html": None,
            "linear_english": '',
            "entries": [],
            "replacements": [],
            "cached_hit": cached_hit,
            "strong_row": None,
            "english_row": None,
            "hebrew_row": None,
            "morph_row": None,
            "hebrew_clean": None,
            "hebrew_interlinear_cards": [],
            "hebrewdata_rows": [],
        }

    def _serialize_hebrew_rows(rows: list | tuple | None) -> list[dict[str, object]]:
        """Convert Hebrew data rows to serializable dict format."""
        if not rows:
            return []

        serialized: list[dict[str, object]] = []
        for raw in rows:
            row = tuple(raw)
            padded = list(row)
            if len(padded) < 25:
                padded += [None] * (25 - len(padded))

            (
                row_id, ref, eng, heb1, heb2, heb3, heb4, heb5, heb6,
                morph, unique, strongs, color, html_value,
                heb1_n, heb2_n, heb3_n, heb4_n, heb5_n, heb6_n,
                combined_heb, combined_heb_niqqud, footnote, morphology, *_
            ) = padded

            clean_token = ''.join(filter(None, [heb1_n, heb2_n, heb3_n, heb4_n, heb5_n, heb6_n]))
            token_ordinal = None
            if ref:
                try:
                    token_ordinal = ref.split('-')[-1]
                except Exception:
                    token_ordinal = None

            serialized.append({
                'id': row_id,
                'ref': ref,
                'token': token_ordinal,
                'english': eng or '',
                'english_original': eng or '',
                'morph_code': morph or '',
                'morphology': morphology or '',
                'morphology_original': morphology or '',
                'hebrew': combined_heb or clean_token or '',
                'hebrew_niqqud': combined_heb_niqqud or ''.join(filter(None, [heb1, heb2, heb3, heb4, heb5, heb6])) or '',
                'strongs': strongs or '',
                'unique': unique or '0',
                'color': color or '',
                'footnote': footnote or '',
                'footnote_original': footnote or '',
                'html': html_value or '',
            })

        return serialized

    # Normalize book name and cache key setup
    # Strip whitespace to avoid mismatches when request parameters include extra spaces
    book = book.strip()
    sanitized_book = book.replace(':', '_').replace(' ', '')
    cache_key_base = f'{sanitized_book}_{chapter_num}_{verse_num}_{language}_{INTERLINEAR_CACHE_VERSION}'
    # Taken before any data is read, so a translation that finishes mid-render
    # invalidates this render instead of being overwritten by it. See
    # safe_cache_set_if_fresh() in search/db_utils.py.
    _render_started_at = time.time()
    print(f"[CACHE] Looking for key: {cache_key_base}")
    try:
        from search.db_utils import safe_cache_get
        cached_data = safe_cache_get(cache_key_base)
    except Exception:
        try:
            cached_data = cache.get(cache_key_base)
        except Exception as e:
            logging.exception('Cache get failed for key %s: %s', cache_key_base, e)
            try:
                connection.rollback()
            except Exception:
                pass
            cached_data = None
    print(f"[CACHE] Cache hit: {bool(cached_data)}")

    if not cached_data:

        ## Get Genesis from django database ##
        if book == 'Genesis' and verse_num is None:
            
            rbt_book_model_map = {
                'Genesis': Genesis,
            }

            rbt_table = rbt_book_model_map.get(book)
            if rbt_table is None:
                data = {
                    'rbt': [],
                    'chapter_list': [],
                    'cached_hit': cached_hit,
                    'html': rbt_html
                }
                try:
                    from search.db_utils import safe_cache_set_if_fresh
                    safe_cache_set_if_fresh(cache_key_base, data, _render_started_at)
                except Exception:
                    try:
                        cache.set(cache_key_base, data)
                    except Exception:
                        logging.exception('Failed to set cache for key %s', cache_key_base)
                return data

            rbt = rbt_table.objects.filter(chapter=chapter_num).order_by("verse")
            chapter_list = [str(i) for i in range(1, 51)]

            data = {
                'rbt': rbt,
                'chapter_list': chapter_list,
                'cached_hit': cached_hit,
                'html': rbt_html
            }
            
            try:
                from search.db_utils import safe_cache_set_if_fresh
                safe_cache_set_if_fresh(cache_key_base, data, _render_started_at)
            except Exception:
                try:
                    cache.set(cache_key_base, data)
                except Exception:
                    logging.exception('Failed to set cache for key %s', cache_key_base)
            return data

        if verse_num is not None:
            ## FETCH COMPLETED RBT VERSE IF AVAILABLE ##
            if book == 'Genesis':
                print("[QUERY] Fetching Genesis RBT verse")
                rbt_book_model_map = {
                    'Genesis': Genesis,
                }
                rbt_table = rbt_book_model_map.get(book)
                
                if rbt_table is None:
                    return build_empty_result()
                rbt = rbt_table.objects.filter(chapter=chapter_num, verse=verse_num)
                rbt_text = rbt.values_list('text', flat=True).first()
                rbt_html = rbt.values_list('html', flat=True).first() or ''
                rbt_paraphrase = rbt.values_list('rbt_reader', flat=True).first()
                rbt_heb = rbt.values_list('hebrew', flat=True).first()
                record_id_tuple = rbt.values_list('id').first()
                record_id = record_id_tuple[0] if record_id_tuple else None
                rbt_html = rbt_html.replace('</p><p>', '')
                
                footnote_references = re.findall(r'\?footnote=(\d+-\d+-\d+[a-zA-Z]?)', rbt_html) if rbt_html else []
                footnote_list = footnote_references

                # Track footnotes present in the current verse
                current_verse_footnotes = footnote_list.copy() if footnote_list else []

                footnote_contents = []
                for footnote_id in footnote_list:
                    footnote_content = get_footnote(footnote_id, book)
                    footnote_contents.append(footnote_content)
                # Get previous and next verse references
                prev_ref = _get_verse_url(language, book, chapter_num, verse_num)
                next_ref = prev_ref

                if record_id is not None:
                    prev_row_id = rbt_table.objects.filter(id__lt=record_id).aggregate(max_id=Max('id'))['max_id']
                    if prev_row_id is not None:
                        prev_ref_qs = rbt_table.objects.filter(id=prev_row_id)
                        prev_chapter = prev_ref_qs.values_list('chapter', flat=True).first()
                        prev_verse = prev_ref_qs.values_list('verse', flat=True).first()
                        if prev_chapter is not None and prev_verse is not None:
                            prev_ref = _get_verse_url(language, book, prev_chapter, prev_verse)

                    next_row_id = rbt_table.objects.filter(id__gt=record_id).aggregate(min_id=Min('id'))['min_id']
                    if next_row_id is not None:
                        next_ref_qs = rbt_table.objects.filter(id=next_row_id)
                        next_chapter = next_ref_qs.values_list('chapter', flat=True).first()
                        next_verse = next_ref_qs.values_list('verse', flat=True).first()
                        if next_chapter is not None and next_verse is not None:
                            next_ref = _get_verse_url(language, book, next_chapter, next_verse)
                
                # Fetch Hebrew interlinear data
                book_abbrev = book_abbreviations.get(book, book)
                rbt_heb_ref2 = f'{book_abbrev}.{chapter_num}.{verse_num}-'

                has_lxx_column = table_has_column('old_testament', 'hebrewdata', 'lxx')
                base_columns = (
                    "id, Ref, Eng, Heb1, Heb2, Heb3, Heb4, Heb5, Heb6, Morph, uniq, Strongs, color, html, "
                    "heb1_n, heb2_n, heb3_n, heb4_n, heb5_n, heb6_n, combined_heb, combined_heb_niqqud, footnote, morphology"
                )
                select_columns = base_columns + ", lxx" if has_lxx_column else base_columns
                sql_query_hebrew = f"""
                    SELECT {select_columns}
                    FROM old_testament.hebrewdata
                    WHERE ref LIKE %s
                    ORDER BY ref;
                """
                rows_data = execute_query(sql_query_hebrew, (f'{rbt_heb_ref2}%',), fetch='all') or []
                hebrewdata_rows = _serialize_hebrew_rows(rows_data)
                
                if rows_data:
                    strong_row, english_row, hebrew_row, morph_row, hebrew_clean, hebrew_cards = build_heb_interlinear(rows_data, show_edit_buttons=False)
                    hebrewdata_rows = _serialize_hebrew_rows(rows_data)
                    strong_row.reverse()
                    english_row.reverse()
                    hebrew_row.reverse()

                    strong_row = '<tr class="strongs">' + ''.join(strong_row) + '</tr>'
                    english_row = '<tr class="eng_reader">' + ''.join(english_row) + '</tr>'
                    hebrew_row = '<tr class="hebrew_reader">' + ''.join(hebrew_row) + '</tr>'
                    hebrew_clean = '<font style="font-size: 26px;">' + ''.join(hebrew_clean) + '</font>'

                    niqqud_pattern = '[\u0591-\u05BD\u05BF\u05C1-\u05C5\u05C7]'
                    dash_pattern = '־'
                    hebrew_row = re.sub(niqqud_pattern + '|' + dash_pattern, '', hebrew_row)

                    raw_cards = hebrew_cards or []
                    hebrew_cards = []
                    for card in raw_cards:
                        hebrew_no_niqqud = re.sub(niqqud_pattern + '|' + dash_pattern, '', card['hebrew']).strip()
                        hebrew_cards.append({
                            'id': card.get('id'),
                            'hebrew': hebrew_no_niqqud,
                            'hebrew_niqqud': card['hebrew'],
                            'english': card['english'],
                            'strongs': card['strongs'],
                            'strongs_list': card.get('strongs_list', []),
                            'morph': card['morph'],
                            'lxx': card.get('lxx', ''),
                            'lxx_words': card.get('lxx_words', []),
                            'lxx_data': card.get('lxx_data', []),
                        })

                    hebrew_cards.sort(
                        key=lambda c: (c['id'] is None, c['id'] if c['id'] is not None else -1)
                    )
                else:
                    strong_row = None
                    english_row = None
                    hebrew_row = None
                    morph_row = None
                    hebrew_clean = None
                    hebrew_cards = []
                    hebrewdata_rows = []

                chapter_list = [str(i) for i in range(1, 51)]
            
  
                
            # Old Testament books
            elif book in old_testament_books:
                
                book_abbrev = book_abbreviations.get(book, book)
                rbt_heb_ref = f'{book_abbrev}.{chapter_num}.{verse_num}'
                rbt_heb_chapter = f'{book_abbrev}.{chapter_num}.'
                rbt_heb_ref2 = f'{book_abbrev}.{chapter_num}.{verse_num}-'

                sql_query_ot = """
                    SELECT id, Ref, html, hebrew, footnote, literal
                    FROM old_testament.ot
                    WHERE Ref = %s;
                """

                row_data = execute_query(sql_query_ot, (rbt_heb_ref,), fetch='one')
                if row_data is None:
                    # Fallback: some DBs use a different abbreviation prefix in the Ref column
                    # e.g., book column may be 'Jol' while Ref uses 'Joe'. Try to discover a sample prefix.
                    sample_ref_row = execute_query(
                        "SELECT Ref FROM old_testament.ot WHERE book = %s LIMIT 1",
                        (book_abbrev,),
                        fetch='one'
                    )
                    if sample_ref_row and sample_ref_row[0]:
                        sample_prefix = (sample_ref_row[0] or '').split('.')[0]
                        alt_ref = f"{sample_prefix}.{chapter_num}.{verse_num}"
                        alt_row = execute_query(sql_query_ot, (alt_ref,), fetch='one')
                        if alt_row:
                            row_data = alt_row
                            # Log the mismatch for debugging
                            try:
                                import logging
                                logging.getLogger(__name__).warning(
                                    'Ref prefix mismatch for book %s: tried %s, used %s',
                                    book, book_abbrev, sample_prefix
                                )
                            except Exception:
                                pass
                    # Additional fallback: try using the passed `book` as-is (it may already be an abbreviation)
                    if row_data is None:
                        alt_row2 = execute_query(sql_query_ot, (f"{book}.{chapter_num}.{verse_num}",), fetch='one')
                        if alt_row2:
                            row_data = alt_row2

                if row_data is None:
                    data = build_empty_result()
                    try:
                        from search.db_utils import safe_cache_set_if_fresh
                        safe_cache_set_if_fresh(cache_key_base, data, _render_started_at)
                    except Exception:
                        try:
                            cache.set(cache_key_base, data)
                        except Exception:
                            logging.exception('Failed to set cache for key %s', cache_key_base)
                    return data

                has_lxx_column = table_has_column('old_testament', 'hebrewdata', 'lxx')
                base_columns = (
                    "id, Ref, Eng, Heb1, Heb2, Heb3, Heb4, Heb5, Heb6, Morph, uniq, Strongs, color, html, "
                    "heb1_n, heb2_n, heb3_n, heb4_n, heb5_n, heb6_n, combined_heb, combined_heb_niqqud, footnote, morphology"
                )
                select_columns = base_columns + ", lxx" if has_lxx_column else base_columns

                sql_query_hebrew = f"""
                    SELECT {select_columns}
                    FROM old_testament.hebrewdata
                    WHERE ref LIKE %s
                    ORDER BY ref;
                """
                rows_data = execute_query(sql_query_hebrew, (f'{rbt_heb_ref2}%',), fetch='all') or []
                hebrewdata_rows = _serialize_hebrew_rows(rows_data)
  
                ref = row_data[1]
                prev_ref, next_ref = ot_prev_next_references(ref)
                if prev_ref:
                    p_match = re.search(r'\?book=(.*?)&chapter=(\d+)&verse=(\d+)', prev_ref)
                    if p_match:
                        prev_ref = _get_verse_url(language, p_match.group(1), p_match.group(2), p_match.group(3))
                if next_ref:
                    n_match = re.search(r'\?book=(.*?)&chapter=(\d+)&verse=(\d+)', next_ref)
                    if n_match:
                        next_ref = _get_verse_url(language, n_match.group(1), n_match.group(2), n_match.group(3))
    
                if row_data[2] is not None:
                    rbt_paraphrase = row_data[2]
                    rbt_html = row_data[5]
                else:
                    rbt_paraphrase = "No verse found"
                    rbt_html = 'No verse found'
                
                rbt_heb = row_data[3]
                    
                strong_row, english_row, hebrew_row, morph_row, hebrew_clean, hebrew_cards = build_heb_interlinear(rows_data, show_edit_buttons=False)
                
                strong_row.reverse()
                english_row.reverse()
                hebrew_row.reverse()

                strong_row = '<tr class="strongs">' + ''.join(strong_row) + '</tr>'
                english_row = '<tr class="eng_reader">' + ''.join(english_row) + '</tr>'
                hebrew_row = '<tr class="hebrew_reader">' + ''.join(hebrew_row) + '</tr>'
                hebrew_clean = '<font style="font-size: 26px;">' + ''.join(hebrew_clean) + '</font>'

                niqqud_pattern = '[\u0591-\u05BD\u05BF\u05C1-\u05C5\u05C7]'
                dash_pattern = '־'
                hebrew_row = re.sub(niqqud_pattern + '|' + dash_pattern, '', hebrew_row)

                raw_cards = hebrew_cards or []
                hebrew_cards = []
                for card in raw_cards:
                    hebrew_no_niqqud = re.sub(niqqud_pattern + '|' + dash_pattern, '', card['hebrew']).strip()
                    hebrew_cards.append({
                        'id': card.get('id'),
                        'hebrew': hebrew_no_niqqud,
                        'hebrew_niqqud': card['hebrew'],
                        'english': card['english'],
                        'strongs': card['strongs'],
                        'strongs_list': card.get('strongs_list', []),
                        'morph': card['morph'],
                        'lxx': card.get('lxx', ''),
                        'lxx_words': card.get('lxx_words', []),
                        'lxx_data': card.get('lxx_data', []),
                    })

                hebrew_cards.sort(
                    key=lambda c: (c['id'] is None, c['id'] if c['id'] is not None else -1)
                )

                footnote_list = re.findall(r'\?footnote=([^&"]+)', rbt_paraphrase)

                # Get all footnotes in current verse (same as footnote_list for OT)
                current_verse_footnotes = footnote_list.copy() if footnote_list else []
                
                # For OT, previous/next footnotes are not currently tracked
                # Set them to None for consistency
                previous_footnote = None
                next_footnote = None

                footnote_contents = []
                for footnote_id in footnote_list:
                    footnote_content = get_footnote(footnote_id, book)
                    footnote_contents.append(footnote_content)

            elif book in new_testament_books:
                
                book_abbrev = book_abbreviations.get(book, book)

                sql_query = """
                    SELECT verseText, rbt, verseID, nt_id
                    FROM new_testament.nt
                    WHERE book = %s AND chapter = %s AND startVerse = %s
                """

                result = execute_query(sql_query, (book_abbrev, chapter_num, verse_num), fetch='one')

                if result:
                    sql_next = """
                        SELECT book, chapter, startVerse
                        FROM new_testament.nt
                        WHERE nt_id > %s
                        ORDER BY nt_id ASC
                        LIMIT 1
                    """
                    next_record = execute_query(sql_next, (result[3],), fetch='one')
 
                    sql_prev = """
                        SELECT book, chapter, startVerse
                        FROM new_testament.nt
                        WHERE nt_id < %s
                        ORDER BY nt_id DESC
                        LIMIT 1
                    """
                    prev_record = execute_query(sql_prev, (result[3],), fetch='one')

                    # Get all footnotes in current verse - extract from result[1] which is the rbt column
                    current_verse_footnotes = []
                    if result and len(result) > 1 and result[1]:
                        # Extract footnote IDs from ?footnote= links in the rbt HTML
                        current_footnote_matches = re.findall(r'\?footnote=(\d+-\d+-\d+[a-zA-Z]?)', result[1])
                        current_verse_footnotes = current_footnote_matches
                    
                    # Get previous footnotes (search backwards across chapters using nt_id)
                    sql_footnotes = """
                        SELECT rbt
                        FROM new_testament.nt
                        WHERE nt_id < %s
                        ORDER BY nt_id DESC
                        LIMIT 100
                    """
                    prev_verses = execute_query(sql_footnotes, (result[3],), fetch='all')
                    
                    previous_footnote = None
                    for prev_verse in prev_verses:
                        if prev_verse and prev_verse[0]:
                            prev_footnote_matches = re.findall(r'\?footnote=(\d+-\d+-\d+[a-zA-Z]?)', prev_verse[0])
                            if prev_footnote_matches:
                                # Take the LAST footnote from this verse (most recent in the verse)
                                previous_footnote = prev_footnote_matches[-1]
                                break

                    # Get next footnotes (search forwards across chapters using nt_id)
                    next_footnotes_sql = """
                        SELECT rbt
                        FROM new_testament.nt
                        WHERE nt_id > %s
                        ORDER BY nt_id ASC
                        LIMIT 100
                    """
                    next_verses = execute_query(next_footnotes_sql, (result[3],), fetch='all')
                    
                    next_footnote = None
                    for next_verse in next_verses:
                        if next_verse and next_verse[0]:
                            next_footnote_matches = re.findall(r'\?footnote=(\d+-\d+-\d+[a-zA-Z]?)', next_verse[0])
                            if next_footnote_matches:
                                # Take the FIRST footnote from this verse (earliest in the verse)
                                next_footnote = next_footnote_matches[0]
                                break

                if result:
                    rbt_greek = result[0]
                    rbt_html = result[1]
                    verse_id = result[2]
                else:
                    rbt_greek = ''
                    rbt_html = "No verse found"
                
                sql_query = """
                    SELECT chapter
                    FROM new_testament.nt
                    WHERE book LIKE %s;
                """
                chapters = execute_query(sql_query, (f'{book_abbrev}%',), fetch='all') or []

                unique_chapters = set(int(row[0]) for row in chapters)
                chapter_list = sorted(map(str, unique_chapters), key=lambda x: int(x))

                if prev_record is not None:
                    abbreviation = prev_record[0]
                    if abbreviation[0].isdigit():
                        abbreviation = abbreviation[0] + abbreviation[1:].capitalize()
                    else:
                        abbreviation = abbreviation.capitalize()
                    
                    prev_book = convert_book_name(abbreviation) if abbreviation in nt_abbrev else None
                    if not prev_book:
                        prev_book = abbreviation
                    prev_ref = _get_verse_url(language, prev_book, prev_record[1], prev_record[2])
                
                if next_record is not None:
                    abbreviation = next_record[0]
                    if abbreviation[0].isdigit():
                        abbreviation = abbreviation[0] + abbreviation[1:].capitalize()
                    else:
                        abbreviation = abbreviation.capitalize()
                    
                    next_book = convert_book_name(abbreviation) if abbreviation in nt_abbrev else None
                    if not next_book:
                        next_book = abbreviation
                    next_ref = _get_verse_url(language, next_book, next_record[1], next_record[2])

                # GET GREEK INTERLINEAR
                interlinear = ''
                linear_english = ''
                entries = []

                column = fetch_greek_interlinear_rows(book, chapter_num, verse_num)
                interlinear += '<div class="nt-interlinear-line">\n'
                open_group = None
                for i, word in enumerate(column, start=1):
                    try:
                        # A reading and the words it replaces stand together: the RBT text's
                        # word first, the other edition's faded beside it.
                        if word['group'] != open_group:
                            if open_group is not None:
                                interlinear += '</div>\n'
                            open_group = word['group']
                            if open_group is not None:
                                interlinear += (f'<div class="nt-variant-group" '
                                                f'title="{escape(word["note"] or "")}">\n')
                        interlinear += greek_word_cell(word)
                        if word['kind'] == 'variant':
                            continue
                        entries.append({
                            "seq": len(entries) + 1,
                            "lemma": word['raw_lemma'],
                            "english": word['raw_english'],
                            "morph": word['morph'],
                            "morph_description": word['morph_desc'],
                        })
                        linear_english += f"{word['english']} "
                    except Exception as e:
                        print(f"[ERROR] Exception on row {i}: {e}, row data: {word}")
                if open_group is not None:
                    interlinear += '</div>\n'
                interlinear += '</div>\n'

                interlinear += variants_note_html(
                    verse_variants(f'{book_abbrev}.{chapter_num}.{verse_num}'), book, chapter_num, verse_num)

                if rbt_html is not None:
                    footnote_references = re.findall(r'\?footnote=(\d+-\d+-\d+[a-zA-Z]?)', rbt_html)
                    footnote_list = footnote_references
                  
                    footnote_contents = []
                    for footnote_id in footnote_list:
                        footnote_content = get_footnote(footnote_id, book_abbrev, chapter_num, verse_num)
                        footnote_contents.append(footnote_content)

            ##### Fetch Smith Literal Translation Verse ##############
            # Smith and LITV number verses the English way; the reader follows the Hebrew
            # (Psalm titles are verses), so look the verse up by its English number.
            eng_chapter, eng_verse = english_reference(book, chapter_num, verse_num)
            eng_note = english_note(book, chapter_num, verse_num)
            try:
                slt_reference = bible.get_references(f'{book} {eng_chapter}:{eng_verse}')
                slt_ref = slt_reference[0]
                slt_book = slt_ref.book.name
                slt_book = slt_book.title()

                sql_query = """
                    SELECT content
                    FROM smith_translation.verses
                    WHERE book = %s AND chapter = %s AND verse = %s
                """
                result = execute_query(sql_query, (slt_book, eng_chapter, eng_verse), fetch='one')

                slt = result[0] if result else None
                slt = f'<div class="single_verse"><strong>Julia Smith Literal 1876 Translation:</strong><br> {slt}{eng_note if slt else ""}</div>'
            except:
                slt = '<div class="single_verse"><strong>Julia Smith Literal 1876 Translation:</strong><br>None</div>'
            
            # BRENTON SEPTUAGINT in English Updated
            englxx_dict = {'Genesis': 'GEN', 'Exodus': 'EXO', 'Leviticus': 'LEV', 'Numbers': 'NUM', 'Deuteronomy': 'DEU', 'Joshua': 'JOS', 'Judges': 'JDG', 'Ruth': 'RUT', '1 Samuel': '1SA', '2 Samuel': '2SA', '1 Kings': '1KI', '2 Kings': '2KI', '1 Chronicles': '1CH', '2 Chronicles': '2CH', 'Ezra': 'EZR', 'Job': 'JOB', 'Psalms': 'PSA', 'Proverbs': 'PRO', 'Ecclesiastes': 'ECC', 'Song of Solomon': 'SNG', 'Isaiah': 'ISA', 'Jeremiah': 'JER', 'Lamentations': 'LAM', 'Ezekiel': 'EZK', 'Hosea': 'HOS', 'Joel': 'JOL',
                'Amos': 'AMO', 'Obadiah': 'OBA', 'Jonah': 'JON', 'Micah': 'MIC', 'Nahum': 'NAM', 'Habakkuk': 'HAB', 'Zephaniah': 'ZEP', 'Haggai': 'HAG', 'Zechariah': 'ZEC', 'Malachi': 'MAL', 'Tobit': 'TOB', 'Judith': 'JDT', 'Esther': 'ESG', 'Wisdom': 'WIS', 'Sirach': 'SIR', 'Baruch': 'BAR', 'Letter of Jeremiah': 'LJE', 'Susanna': 'SUS', 'Bel and the Dragon': 'BEL', '1 Maccabees': '1MA', '2 Maccabees': '2MA', '1 Esdras': '1ES', 'Prayer of Manasseh': 'MAN', '3 Maccabees': '3MA', '4 Maccabees': '4MA', 'Daniel': 'DAG'}
            englxx_book = englxx_dict.get(book)
            # Brenton follows the Septuagint's numbering (Psalm 82 is its Psalm 81), so the verse
            # is looked up by its Septuagint reference, and left out where the Greek lacks it.
            eng_lxx = ''
            brenton_ref = brenton_reference(book, chapter_num, verse_num, englxx_book)
            if brenton_ref:
                lxx_book, lxx_chapter, lxx_verse = brenton_ref
                brenton_text = EngLXX.objects.filter(
                    book=lxx_book, chapter=lxx_chapter, startVerse=lxx_verse,
                ).values_list('verseText', flat=True).first()
                if brenton_text:
                    lxx_label = brenton_label(book, brenton_ref, englxx_book, chapter_num, verse_num)
                    lxx_note = f' <span class="lxx-ref">(LXX {lxx_label})</span>' if lxx_label else ''
                    eng_lxx = (f'<div class="single_verse"><strong>Brenton Septuagint Translation:</strong>'
                               f'<br> {brenton_text}{lxx_note}</div>')

            # LITV Translation
            litv = LITV.objects.filter(book=book)
            litv = litv.filter(chapter=eng_chapter)
            litv = litv.filter(verse=eng_verse)
            litv = litv.values_list('text', flat=True).first()
            litv = f'<div class="single_verse"><strong>LITV Translation:</strong><br> {litv}{eng_note if litv else ""}</div>'

            try:
                from search.models import InterlinearConfig
                cfg = InterlinearConfig.objects.order_by('-updated_at').first()
                replacements = cfg.mapping if (cfg and isinstance(cfg.mapping, dict)) else {}
            except Exception:
                replacements = {}

            hebrew_cards = hebrew_cards or []

            data = {
                "chapter_list": chapter_list,
                "rbt_greek": rbt_greek,
                "interlinear": interlinear,
                "slt": slt,
                "litv": litv,
                "eng_lxx": eng_lxx,
                "rbt_text": rbt_text,
                "rbt": rbt_html,
                "rbt_paraphrase": rbt_paraphrase,
                "hebrew": rbt_heb,
                "footnote_content": footnote_contents,
                "previous_footnote": previous_footnote,
                "next_footnote": next_footnote,
                "current_verse_footnotes": current_verse_footnotes,
                "next_ref": next_ref,
                "prev_ref": prev_ref,
                "record_id": record_id,
                "verse_id": verse_id,
                "html": rbt_html,
                "linear_english": linear_english,
                "entries": entries,
                "replacements": replacements,
                "cached_hit": cached_hit,
                "strong_row": strong_row, 
                "english_row": english_row,
                "hebrew_row": hebrew_row,
                "morph_row": morph_row,
                "hebrew_clean": hebrew_clean,
                "hebrew_interlinear_cards": hebrew_cards,
                "hebrewdata_rows": hebrewdata_rows,
            }

            try:
                from search.db_utils import safe_cache_set_if_fresh
                safe_cache_set_if_fresh(cache_key_base, data, _render_started_at)
            except Exception:
                try:
                    cache.set(cache_key_base, data)
                except Exception:
                    logging.exception('Failed to set cache for key %s', cache_key_base)
            return data

        # Get whole chapter
        elif book in old_testament_books:
            # Primary abbreviation from mapping
            if book in book_abbreviations:
                book_abbrev = book_abbreviations[book]
            else:
                book_abbrev = book

            # Build prefix using abbreviation
            rbt_heb_chapter = f'{book_abbrev}.{chapter_num}.'

            # Try to fetch chapter rows using the expected prefix
            chapter_reader = execute_query(
                "SELECT Ref, html FROM old_testament.hebrewdata WHERE ref LIKE %s ORDER BY ref;",
                (f'{rbt_heb_chapter}%',),
                fetch='all'
            )

            data = execute_query(
                "SELECT id, Ref, Eng, html, footnote FROM old_testament.hebrewdata WHERE Ref LIKE %s ORDER BY ref;",
                (f'{rbt_heb_chapter}%',),
                fetch='all'
            )

            rbt_ref = rbt_heb_chapter[:4]
            chapter_references = execute_query(
                "SELECT Ref FROM old_testament.hebrewdata WHERE Ref LIKE %s;",
                (f'{rbt_ref}%',),
                fetch='all'
            )

            ref_prefix = book_abbrev

            # If we found nothing, attempt to discover the actual Ref prefix used in the OT table
            if not data:
                try:
                    sample = execute_query(
                        "SELECT Ref FROM old_testament.ot WHERE book = %s LIMIT 1",
                        (book_abbrev,),
                        fetch='one'
                    )
                    sample_ref = sample[0] if sample else None
                    if sample_ref:
                        sample_prefix = sample_ref.split('.')[0]
                        if sample_prefix and sample_prefix != book_abbrev:
                            alt_rbt_heb_chapter = f'{sample_prefix}.{chapter_num}.'
                            alt_chapter_reader = execute_query(
                                "SELECT Ref, html FROM old_testament.hebrewdata WHERE ref LIKE %s ORDER BY ref;",
                                (f'{alt_rbt_heb_chapter}%',),
                                fetch='all'
                            )
                            alt_data = execute_query(
                                "SELECT id, Ref, Eng, html, footnote FROM old_testament.hebrewdata WHERE Ref LIKE %s ORDER BY ref;",
                                (f'{alt_rbt_heb_chapter}%',),
                                fetch='all'
                            )
                            if alt_data:
                                # Use the alternative prefix
                                chapter_reader = alt_chapter_reader
                                data = alt_data
                                ref_prefix = sample_prefix
                                rbt_ref = alt_rbt_heb_chapter[:4]
                                chapter_references = execute_query(
                                    "SELECT Ref FROM old_testament.hebrewdata WHERE Ref LIKE %s;",
                                    (f'{rbt_ref}%',),
                                    fetch='all'
                                )
                                try:
                                    logger.warning(
                                        'Ref prefix mismatch for chapter %s: tried %s, used %s',
                                        book, book_abbrev, sample_prefix
                                    )
                                except Exception:
                                    pass
                except Exception:
                    # Ignore and continue with empty results
                    pass

            commentary = None

            regex_pattern = re.compile(fr'{re.escape(ref_prefix)}\.{chapter_num}\.(\d+)')
            
            verse_groups = {}
            
            for item in data:
                ref = item[1]
                eng = item[2]
                html_content = item[3]
   
                match = regex_pattern.search(ref)
                if match:
                    verse_num = int(match.group(1))

                    if verse_num not in verse_groups:
                        verse_groups[verse_num] = []
                    
                    verse_groups[verse_num].append((eng, html_content))

            html = {}
            sorted_verse_nums = sorted(verse_groups.keys())

            for verse_num in sorted(verse_groups.keys()):
                verse_key = f"{verse_num:02d}"
                
                eng_parts = []
                first_html = None  # Only use first non-empty html (verse HTML is verse-level, not word-level)
                
                for eng, html_content in verse_groups[verse_num]:
                    if eng:
                        eng_parts.append(eng)
                    if html_content and first_html is None:
                        first_html = html_content
                
                html[verse_key] = (' '.join(eng_parts), first_html or '')

            unique_chapters = set(int(reference[0].split('.')[1]) for reference in chapter_references)
            chapter_list = sorted(map(str, unique_chapters), key=lambda x: int(x))
            
            data = {
                'chapter_reader': chapter_reader,
                'html': html,
                'rbt': rbt_html,
                'commentary': commentary,
                'chapter_list': chapter_list,
                'cached_hit': cached_hit
            }

            try:
                from search.db_utils import safe_cache_set_if_fresh
                safe_cache_set_if_fresh(cache_key_base, data, _render_started_at)
            except Exception:
                try:
                    cache.set(cache_key_base, data)
                except Exception:
                    logging.exception('Failed to set cache for key %s', cache_key_base)
            return data
           
        elif book in new_testament_books:
            
            # Use mapping when available, otherwise fall back to the passed book value
            book_abbrev = book_abbreviations.get(book, book)

            data = execute_query(
                """
                SELECT book, chapter, startVerse, rbt
                FROM new_testament.nt
                WHERE book = %s AND chapter = %s
                ORDER BY startVerse
                """,
                (book_abbrev, chapter_num),
                fetch='all'
            )

            html = data
            chapter_reader = data

            chapters = execute_query(
                "SELECT chapter FROM new_testament.nt WHERE book LIKE %s;",
                (f'{book_abbrev}%',),
                fetch='all'
            )

            unique_chapters = set(int(reference[0]) for reference in chapters)
            chapter_list = sorted(map(str, unique_chapters), key=lambda x: int(x))
            
            rbt = ''
            data = {
                'chapter_reader': chapter_reader,
                'html': html,
                'chapter_list': chapter_list,
                'rbt': rbt,
                'cached_hit': cached_hit,
                'commentary': None
            }
            
            try:
                from search.db_utils import safe_cache_set_if_fresh
                safe_cache_set_if_fresh(cache_key_base, data, _render_started_at)
            except Exception:
                try:
                    cache.set(cache_key_base, data)
                except Exception:
                    logging.exception('Failed to set cache for key %s', cache_key_base)
            return data   

        else:
            rbt = 'Error: Nothing found'
            rbt_html = 'Error'
            chapter_list = 'Error'
            chapter_reader = 'Error'
            return {
                'rbt': rbt,
                'chapter_reader': chapter_reader,
                'html': rbt_html,
                'chapter_list': chapter_list,
                'cached_hit': cached_hit
            }
    else:
        cached_data['cached_hit'] = True
        return cached_data
