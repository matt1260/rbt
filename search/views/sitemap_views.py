import zlib
from xml.etree.ElementTree import Element, SubElement, tostring

from django.http import Http404, HttpResponse
from django.urls import reverse

from search.sitemaps import (BibleChapterSitemap, BibleVerseSitemap, InterlinearSitemap, LibraryBuhlSitemap, LibraryCommentatorsSitemap, LibraryFuerstSitemap, LibraryGkcSitemap,
                             LibraryLaneSitemap, LibraryMenahemSitemap, LibraryRadakSitemap,
                             LibraryScrollsSitemap,
                             LibraryParkhurstSitemap, StaticViewSitemap,
                             TranslatedVerseSitemap, WordOccurrenceSitemap, sitemap_languages)
from search.db_utils import safe_cache_get, safe_cache_set
from lexicon.sitemaps import GreekLexiconSitemap, LexiconWordSitemap

SITEMAP_CACHE_TTL = 60 * 60 * 12  # 12h — a verse file iterates ~23k items

# /sitemap.xml is an index of these files; each stays under Google's 50,000 URLs.
SITEMAP_FILES = {
    'pages': lambda: (BibleChapterSitemap(), InterlinearSitemap(), StaticViewSitemap(), LexiconWordSitemap(), GreekLexiconSitemap()),
    'library': lambda: (LibraryBuhlSitemap(), LibraryCommentatorsSitemap(), LibraryFuerstSitemap(), LibraryGkcSitemap(), LibraryLaneSitemap(), LibraryMenahemSitemap(),
                        LibraryParkhurstSitemap(), LibraryRadakSitemap(), LibraryScrollsSitemap()),
    'verses-ot': lambda: (BibleVerseSitemap('ot'),),
    'verses-nt': lambda: (BibleVerseSitemap('nt'),),
    'words': lambda: (WordOccurrenceSitemap(),),
}


def _sitemap_files():
    """SITEMAP_FILES plus one translated-verse file per language (verses-es, verses-fr, ...)."""
    files = dict(SITEMAP_FILES)
    for language in sitemap_languages():
        files[f'verses-{language}'] = (lambda lang=language: (TranslatedVerseSitemap(lang),))
    return files

# Bump whenever a URL set changes, so a deploy doesn't keep serving the old one for the TTL.
_VERSION = 'v14'


def _cached_xml(request, name, build):
    # stored zlib-compressed: a file of 20,000 URLs is ~2.5 MB of XML, over the cache's 1 MB limit, but ~150 KB packed
    cache_key = f'sitemap_xml_{_VERSION}_{name}_{request.scheme}_{request.get_host()}'
    packed = safe_cache_get(cache_key)
    if packed is not None:
        try:
            return HttpResponse(zlib.decompress(packed), content_type='application/xml')
        except (zlib.error, TypeError):
            pass
    xml = build()
    safe_cache_set(cache_key, zlib.compress(xml if isinstance(xml, bytes) else xml.encode('utf-8'), 6),
                   SITEMAP_CACHE_TTL)
    return HttpResponse(xml, content_type='application/xml')


def sitemap_xml(request):
    """The sitemap index: one entry per file in SITEMAP_FILES."""
    def build():
        index = Element('sitemapindex', {'xmlns': 'http://www.sitemaps.org/schemas/sitemap/0.9'})
        for name in _sitemap_files():
            entry = SubElement(index, 'sitemap')
            SubElement(entry, 'loc').text = request.build_absolute_uri(
                reverse('sitemap_section', kwargs={'section': name}))
        return tostring(index, encoding='utf-8', xml_declaration=True)
    return _cached_xml(request, 'index', build)


def sitemap_section(request, section):
    """One URL set: the chapter, static and lexicon pages, one testament's verses, one language's
    translated verses, or the word pages."""
    sources = _sitemap_files().get(section)
    if sources is None:
        raise Http404('No such sitemap')

    def build():
        urlset = Element('urlset', {'xmlns': 'http://www.sitemaps.org/schemas/sitemap/0.9'})
        for sitemap_source in sources():
            for item in sitemap_source.items():
                location = sitemap_source.location(item)
                if location.startswith('/'):
                    location = request.build_absolute_uri(location)

                url = SubElement(urlset, 'url')
                SubElement(url, 'loc').text = location
                lastmod_method = getattr(sitemap_source, 'lastmod', None)
                lastmod = lastmod_method(item) if lastmod_method else None
                if lastmod:
                    SubElement(url, 'lastmod').text = lastmod.isoformat()
                if sitemap_source.changefreq:
                    SubElement(url, 'changefreq').text = sitemap_source.changefreq
                if sitemap_source.priority is not None:
                    SubElement(url, 'priority').text = str(sitemap_source.priority)
        return tostring(urlset, encoding='utf-8', xml_declaration=True)
    return _cached_xml(request, section, build)
