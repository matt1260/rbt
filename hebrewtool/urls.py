"""hebrewtool URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from django.contrib.auth import views as auth_views
from django.http import HttpResponse
from django.conf import settings
from search.sitemaps import BibleChapterSitemap, StaticViewSitemap
from search.views.sitemap_views import sitemap_section, sitemap_xml

from translate import views, word_rewrite_api
from search.views import update_count
from .human_verification import human_challenge, human_verify

def health_check(request):
    return HttpResponse("OK", content_type="text/plain")

def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /accounts/",
        # Every login-gated editor route. These answer with a redirect to the login
        # page, which Google was crawling and filing under "Page with redirect" /
        # "Not found (404)" -- pure crawl-budget waste on pages no bot should see.
        "Disallow: /edit/",
        "Disallow: /edit_footnote/",
        "Disallow: /edit_search/",
        "Disallow: /edit_nt_chapter/",
        "Disallow: /edit_aseneth/",
        "Disallow: /edit_judas/",
        "Disallow: /chapter_editor/",
        "Disallow: /find_and_replace_nt/",
        "Disallow: /find_and_replace_ot",
        "Disallow: /search_footnotes/",
        "Disallow: /update-hebrew-data/",
        "Disallow: /update_count/",
        "Disallow: /translate/",
        # Internal search results: infinite URL space, no unique indexable content.
        "Disallow: /search/results/",
        "Disallow: /*?q=",
        "Sitemap: https://read.realbible.tech/sitemap.xml"
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")

sitemaps_dict = {
    'chapters': BibleChapterSitemap,
    'static': StaticViewSitemap,
}

urlpatterns = [
    path('health', health_check, name='health_check'),
    path('sitemap.xml', sitemap_xml, name='sitemap_xml'),
    path('sitemap-<slug:section>.xml', sitemap_section, name='sitemap_section'),
    path('robots.txt', robots_txt, name='robots_txt'),
    path('admin/', admin.site.urls),
    # The single auth URL root. Do not re-include this under other prefixes:
    # each copy re-registers the 'login' name (last one wins in reverse()) and
    # creates another duplicate login page for crawlers. LOGIN_URL is absolute.
    path('accounts/', include('django.contrib.auth.urls')),
    path('api/', include('search.urls')),
    path('update_count/', update_count, name='update_count'),
    path('update-hebrew-data/', views.update_hebrew_data, name='update_hebrew_data'),
    path('find_and_replace_nt/', views.find_and_replace_nt, name='find_and_replace_nt'),
    # The OT find and replace is now the AI word rewrite (pick a Hebrew word); the old
    # plain-text tool (which also does footnotes) stays at /find_and_replace_ot/text/.
    path('find_and_replace_ot', word_rewrite_api.ot_entry, name='find_and_replace_ot'),
    path('find_and_replace_ot/text/', views.find_and_replace_ot, name='find_and_replace_ot_text'),
    path('lexicon/', include('lexicon.urls')),
    path('lexicon/<str:lexicon_type>/<str:page>', views.lexicon_viewer, name='lexicon_viewer'),
    # The New Testament word by word, a chapter at a time (before search.urls, which would take 'interlinear' for a language)
    path('interlinear/', include('search.interlinear_urls')),
    path('translate/', include('translate.urls')),
    path('search_footnotes/', views.search_footnotes, name='search_footnotes'),
    path('edit_footnote/', views.edit_footnote, name='edit_footnote'),
    path('edit_search/', views.edit_search, name='edit_search'),
    path('edit/', views.edit, name='edit'),
    path('edit_nt_chapter/', views.edit_nt_chapter, name='edit_nt_chapter'),
    path('word-occurrences/', views.word_occurrences, name='editor_word_occurrences'),
    path('paraphrase/', include('search.urls')),
    path("edit_nt_chapter/", views.edit_nt_chapter, name="edit_nt_chapter"),
    path('RBT/', include('search.urls')),
    path('', include('search.urls')),
    path('chapter_editor/', views.chapter_editor, name='chapter_editor'),
    # Human verification endpoints used for lightweight bot challenge flow
    path('__human_challenge/', human_challenge, name='human_challenge'),
    path('__human_verify/', human_verify, name='human_verify'),
    path('edit_aseneth/', views.edit_aseneth, name='edit_aseneth'),
    path('edit_judas/', views.edit_judas, name='edit_judas'),

]

# urlpatterns = [
#     path('', include('search.urls')),
#     path('RBT/', include('search.urls')),
#     path('translate/', include('translate.urls')),
#     path('RBT/translate/', include('translate.urls')),
#     path('RBT/paraphrase/', include('search.urls')),
#     path('edit/', views.edit, name='edit'),
#     path('RBT/edit/', views.edit, name='edit'),
#     path('edit_footnote/', views.edit_footnote, name='edit_footnote'),
#     path('RBT/edit_footnote/', views.edit_footnote, name='edit_footnote'),
#     path('RBT/edit_search/', views.edit_search, name='edit_search'),
#     path('admin/', admin.site.urls),
#     path('accounts/', include('django.contrib.auth.urls')),
#     path('RBT/edit/accounts/', include('django.contrib.auth.urls')),
#     path('edit/accounts/', include('django.contrib.auth.urls')),
#     path('RBT/translate/accounts/', include('django.contrib.auth.urls')),

# ]