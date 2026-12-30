from django.urls import path, re_path

from . import views
from .library_counts import library_counts
from .views.agent_api import agent_api
from .views.find_views import find_api
from .views.word_views import (greek_word_occurrences, hebrew_word_occurrences, homonyms_page, word_buhl, word_etymology,
                               word_entries, word_fuerst, word_grammar, word_jastrow, word_notes, word_parkhurst, word_qumran, word_renderings, word_scrolls)
from .views import library_views
from .views.signs_views import sign_detail, sign_thumb, signs_page, verse_card
from .views.library_views import (buhl_index, buhl_page, commentators_chapter, commentators_index, fuerst_index, fuerst_page,
                                  gkc_index, gkc_section, library_introduction, lane_index, lane_letter, lane_root, menahem_index, menahem_letter,
                                  radak_entry, radak_index, scroll_text, scrolls_index)
from .views.research_views import research_page
from translate import views as translate_views

urlpatterns = [
    path('', views.search, name='search'),
    path('search/', views.search, name='search'),
    path('search/results/', views.search_results_page, name='search_results'),
    path('aseneth/', views.storehouse_view, name='storehouse'),
    path('storehouse/', views.storehouse_view, name='storehouse'),
    # Judas legacy route is defined via SEO routes below
    path('updates/', views.updates, name='updates'),
    path('update_count/', views.update_count, name='update_count_api'),
    path('statistics/', views.update_statistics_view, name='update_statistics'),
    path('stats/', views.update_statistics_api, name='update_statistics_api'),
    path('visitor_locations/', views.visitor_locations_api, name='visitor_locations_api'),
    path('northflank/stats/', views.northflank_stats_api, name='northflank_stats_api'),
    
    # Footnote JSON API for popup display
    path('footnote/<str:footnote_id>/json/', views.footnote_json, name='footnote_json'),
    
    # Search API endpoints (note: base URL is already /api/ from main urls.py)
    path('find/', find_api, name='find_api'),
    path('live/', views.search_api, name='search_api'),
    path('suggest/', views.search_suggestions, name='search_suggestions'),
    path('translate_chapter/', views.translate_chapter_api, name='translate_chapter_api'),
    
    # Background translation job API endpoints
    path('translation/start/', views.start_translation_job, name='start_translation_job'),
    path('translation/status/', views.translation_job_status, name='translation_job_status'),
    path('translation/clear-cache/', views.clear_translation_cache, name='clear_translation_cache'),
    path('translation/retry-failed/', views.retry_failed_translations, name='retry_failed_translations'),
    path('translation/stats/', views.translation_stats_api, name='translation_stats_api'),
    path('translation/clean-failed/', views.clean_failed_translations, name='clean_failed_translations'),
    path('translation/dashboard/', views.translation_dashboard, name='translation_dashboard'),
    # Private, token-authenticated API behind the WordPress rbt/ abilities (search/views/agent_api.py).
    path('agent/', agent_api, name='agent_api'),
    path('translation/coverage/', views.translation_coverage_api, name='translation_coverage_api'),
    path('translation/prompt-config/', views.prompt_config_api, name='prompt_config_api'),
    path('translation/titles/', views.title_translations_api, name='title_translations_api'),
    path('translation/paraphrases/', views.paraphrase_coverage_api, name='paraphrase_coverage_api'),
    path('translation/paraphrase/', views.paraphrase_translation_api, name='paraphrase_translation_api'),

    # Aeon Bot API endpoints
    path('gemini/dashboard/', translate_views.gemini_dashboard_view, name='gemini_dashboard'),
    path('aeon/status/', views.aeon_status, name='aeon_status'),
    path('aeon/dashboard/', views.aeon_dashboard, name='aeon_dashboard'),
    path('aeon/dashboard/view/', views.aeon_dashboard_page, name='aeon_dashboard_page'),
    path('aeon/ingest/', views.aeon_ingest, name='aeon_ingest'),
    path('aeon/ingest-wordpress/', views.aeon_ingest_wordpress, name='aeon_ingest_wordpress'),
    path('aeon/query/', views.aeon_query, name='aeon_query'),

    # Coinbase donation wallet balances
    path('crypto/balances/', views.crypto_balances, name='crypto_balances'),

    # Monthly donation totals (PayPal + crypto)
    path('donations/totals/', views.donation_totals, name='donation_totals'),
    # The site-wide funding notice: closes and clicks (static/funding-notice.js), staff counts
    path('funding-notice/event/', views.funding_notice_event, name='funding_notice_event'),
    path('funding-notice/stats/', views.funding_notice_stats, name='funding_notice_stats'),

    # Aseneth SEO URLs
    path('aseneth/<int:chapter_num>/', views.storehouse_view, name='aseneth_seo_view'),
    path('<str:lang_code>/aseneth/<int:chapter_num>/', views.storehouse_view, name='aseneth_seo_view_lang'),

    # Judas SEO URLs
    path('judas/', views.judas_view, name='judas'),
    path('<str:lang_code>/judas/', views.judas_view, name='judas_lang'),
    path('judas/<int:codex_num>/', views.judas_view, name='judas_seo_view'),
    path('judas/<int:codex_num>/<str:panel_code>/', views.judas_view, name='judas_seo_view_panel'),
    path('<str:lang_code>/judas/<int:codex_num>/', views.judas_view, name='judas_seo_view_lang'),
    path('<str:lang_code>/judas/<int:codex_num>/<str:panel_code>/', views.judas_view, name='judas_seo_view_panel_lang'),

    # Every occurrence of a Strong's number (before the SEO patterns, which would take
    # 'word/greek/<n>' for a book, chapter and verse)
    path('word/greek/<int:strongs>/', greek_word_occurrences, name='greek_word_occurrences'),
    path('word/hebrew/<int:strongs>/', hebrew_word_occurrences, name='hebrew_word_occurrences'),
    # the verse page's word inspector: how the RBT renders each of a verse's words
    path('word/<str:language>/renderings/', word_renderings, name='word_renderings'),
    # ... and the etymology library's entries for them (search/library.py)
    path('word/<str:language>/etymology/', word_etymology, name='word_etymology'),
    path('word/<str:language>/gesenius-buhl/', word_buhl, name='word_buhl'),
    path('word/<str:language>/fuerst/', word_fuerst, name='word_fuerst'),
    path('word/<str:language>/parkhurst/', word_parkhurst, name='word_parkhurst'),
    path('word/<str:language>/jastrow/', word_jastrow, name='word_jastrow'),
    path('word/<str:language>/entries/', word_entries, name='word_entries'),
    path('word/<str:language>/scrolls/', word_scrolls, name='word_scrolls'),
    path('word/<str:language>/grammar/', word_grammar, name='word_grammar'),
    path('word/<str:language>/qumran/', word_qumran, name='word_qumran'),
    path('word/<str:language>/notes/', word_notes, name='word_notes'),

    # The signs catalogue: every picture and video in the verses (search/signs.py)
    path('signs/', signs_page, name='signs'),
    # One spelling, several words: Klein's homonyms mapped to Strong's numbers (search/library.py)
    path('homonyms/', homonyms_page, name='homonyms'),
    # The Gesenius-Buhl reading edition, page by page (search/views/library_views.py)
    path('library/gesenius-buhl/', buhl_index, name='library_buhl'),
    re_path(r'^library/gesenius-buhl/(?P<label>[0-9]{1,4}|[ivxlcIVXLC]{1,7})/$', buhl_page, name='library_buhl_page'),
    # Parkhurst's Hebrew and English Lexicon, without Points, page by page (search/parkhurst.py)
    path('library/parkhurst/', library_views.parkhurst_index, name='library_parkhurst'),
    path('library/parkhurst/introduction/', library_views.parkhurst_introduction, name='library_parkhurst_introduction'),
    re_path(r'^library/parkhurst/(?P<label>[0-9]{1,4})/$', library_views.parkhurst_page, name='library_parkhurst_page'),
    # Fürst's Hebrew & Chaldee Lexicon, page by page (search/fuerst.py)
    path('library/fuerst/', fuerst_index, name='library_fuerst'),
    re_path(r'^library/fuerst/(?P<label>[0-9]{1,4})/$', fuerst_page, name='library_fuerst_page'),
    # Lane's Arabic-English Lexicon, root by root (search/lane.py)
    # Gesenius' Hebrew Grammar, section by section (search/grammar.py)
    path('library/gkc/', gkc_index, name='library_gkc'),
    re_path(r'^library/gkc/(?P<label>[0-9]{1,3}[ab]?|[a-z-]{4,40})/$', gkc_section, name='library_gkc_section'),
    # the non-biblical Dead Sea Scrolls, scroll by scroll (search/qumran.py)
    path('library/scrolls/', scrolls_index, name='library_scrolls'),
    re_path(r'^library/scrolls/(?P<slug>[0-9A-Za-z_.-]{2,40})/$', scroll_text, name='library_scroll'),
    re_path(r'^library/scrolls/(?P<slug>[0-9A-Za-z_.-]{2,40})/(?P<page_no>[1-9][0-9]?)/$', scroll_text,
            name='library_scroll_page'),
    # Menahem ben Saruq's Mahberet, letter by letter (search/menahem.py)
    # how much each resource holds, for the tiles on the www front page
    path('library/counts/', library_counts, name='library_counts'),
    path('library/commentators/', commentators_index, name='library_commentators'),
    path('library/commentators/<slug:book>/<int:chapter>/', commentators_chapter, name='library_commentators_chapter'),
    path('library/radak/', radak_index, name='library_radak'),
    path('library/radak/introduction/', library_introduction, {'work': 'radak'}, name='library_radak_introduction'),
    path('library/radak/<str:root>/', radak_entry, name='library_radak_entry'),
    path('library/menahem/', menahem_index, name='library_menahem'),
    path('library/menahem/introduction/', library_introduction, {'work': 'menahem'}, name='library_menahem_introduction'),
    re_path(r'^library/menahem/(?P<letter>[a-z]{2,6})/$', menahem_letter, name='library_menahem_letter'),
    path('library/lane/', lane_index, name='library_lane'),
    path('library/lane/letter/<str:letter>/', lane_letter, name='library_lane_letter'),
    path('library/lane/<str:root>/', lane_root, name='library_lane_root'),
    path('research/', research_page, name='research'),
    path('signs/api/<str:sign_id>/', sign_detail, name='sign_detail'),
    path('signs/thumb/<str:sign_id>.jpg', sign_thumb, name='sign_thumb'),
    # the preview picture of a shared verse link (search/share_card.py)
    re_path(r'^signs/card/(?P<slug>[0-9a-z-]{2,40})/(?P<chapter>[0-9]{1,3})/(?P<verse>[0-9]{1,3})/'
            r'(?P<sign>verse|[0-9a-f]{12})(?P<plain>-plain)?\.jpg$', verse_card, name='verse_card'),

    # SEO URLs
    # 4 segments
    path('<str:lang_code>/<str:book_slug>/<int:chapter>/<str:verse>/', views.verse_seo_view, name='verse_seo_view_lang'),
    # 3 segments
    path('<str:book_slug>/<int:chapter>/<str:verse>/', views.verse_seo_view, name='verse_seo_view'),
    path('<str:lang_code>/<str:book_slug>/<int:chapter>/', views.chapter_seo_view, name='chapter_seo_view_lang'),
    # 2 segments
    path('<str:book_slug>/<int:chapter>/', views.chapter_seo_view, name='chapter_seo_view'),
]