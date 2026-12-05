from urllib.parse import urlencode
from django.conf import settings
from django.urls import reverse, NoReverseMatch
from search.seo_utils import (
    book_to_slug,
    slug_to_book,
    hreflang_for,
    translated_languages_for,
    ui_strings,
    RTL_LANGUAGES,
)
from search.translation_utils import SUPPORTED_LANGUAGES


def _alternates(route, base_kwargs, languages):
    """Build the rel=alternate hreflang cluster for one chapter/verse.

    Every page in the cluster must list every language *including itself* plus an
    x-default, otherwise Google ignores the annotations and falls back to treating
    the translations as duplicates.

    `languages` is the set of languages this chapter is actually translated into,
    so the cluster is reciprocal. Advertising a fixed list regardless of what
    exists produced non-reciprocal annotations (a page listed in the cluster that
    did not itself list the cluster), which Google discards.
    """
    alternates = []

    def add(hreflang, name, kwargs):
        try:
            alternates.append({'hreflang': hreflang, 'path': reverse(name, kwargs=kwargs)})
        except NoReverseMatch:
            pass

    add('x-default', route, dict(base_kwargs))
    add('en', route, dict(base_kwargs))
    for code in sorted(languages):
        add(hreflang_for(code), f'{route}_lang', {**base_kwargs, 'lang_code': code})
    return alternates


# The footer's "Available Languages" row: the WordPress site's language homes, in the order and
# with the names rbt-sanctum's footer uses (rbt_sanctum_get_languages in its functions.php).
FOOTER_LANGUAGES = [
    ('en', 'English'), ('es', 'Español'), ('fr', 'Français'), ('de', 'Deutsch'),
    ('it', 'Italiano'), ('pt', 'Português'), ('ru', 'Русский'), ('ar', 'العربية'),
    ('zh', '中文'), ('hi', 'हिन्दी'), ('pl', 'Polski'), ('uk', 'Українська'),
    ('ro', 'Română'), ('nl', 'Nederlands'), ('sv', 'Svenska'), ('hu', 'Magyar'),
    ('cs', 'Čeština'), ('tr', 'Türkçe'), ('ja', '日本語'), ('ko', '한국어'),
    ('vi', 'Tiếng Việt'), ('th', 'ไทย'), ('id', 'Bahasa Indonesia'), ('bn', 'বাংলা'),
    ('ur', 'اردو'), ('fa', 'فارسی'), ('pa', 'ਪੰਜਾਬੀ'), ('mr', 'मराठी'),
    ('ta', 'தமிழ்'), ('sw', 'Kiswahili'), ('ha', 'Hausa'), ('yo', 'Yorùbá'),
    ('ig', 'Igbo'), ('am', 'አማርኛ'), ('om', 'Afaan Oromoo'),
]
FOOTER_LANGUAGE_LINKS = [
    {'code': code, 'name': name,
     'url': 'https://www.realbible.tech/' + ('' if code == 'en' else f'{code}/')}
    for code, name in FOOTER_LANGUAGES
]


# Languages of the WordPress /support/ page (rbt-sanctum/assets/support-i18n.json), English excluded.
SUPPORT_PAGE_LANGUAGES = frozenset(
    'am ar bn cs de el es fa fr ha he hi hr hu id ig it ja ko mr nl om pa pl pt ro ru sr sv sw ta th tr uk ur vi yo zh'.split()
)


def seo_context(request):
    """
    Context processor to inject dynamic SEO metadata based on the current page 
    and query parameters (book, chapter, verse) to maximize search visibility.
    """
    context = {
        'canonical_url': request.build_absolute_uri(request.path),
        'meta_title': 'Real Bible Translation Project',
        'meta_description': 'The Real Bible Translation Project focuses on precise, trustworthy translations of scripture using extensive tools and comprehensive linguistic workflows.',
        'meta_keywords': 'Bible, Translation, Hebrew, Greek, RBT, Real Bible Translation',
        'hreflang_alternates': [],
        'footer_languages': FOOTER_LANGUAGE_LINKS,
    }

    book_slug = None
    book = None
    chapter = None
    verse = None
    lang_code = None
    q = request.GET.get('q')

    if request.resolver_match and request.resolver_match.kwargs:
        book_slug = request.resolver_match.kwargs.get('book_slug')
        lang_code = request.resolver_match.kwargs.get('lang_code')
        chapter = request.resolver_match.kwargs.get('chapter')
        verse = request.resolver_match.kwargs.get('verse')

    # The page's real content language drives <html lang>/<dir>; without this every
    # translated page declared itself as en-US and read as an English duplicate.
    # Gated on SUPPORTED_LANGUAGES (every language the site can serve) rather than
    # a shorter promotion list: falling back to 'en' here also built the canonical
    # URL from the English route, so those pages told Google they were duplicates
    # of the English page and were never indexed.
    page_lang = lang_code if lang_code in SUPPORTED_LANGUAGES else 'en'
    context['page_lang'] = page_lang
    context['page_dir'] = 'rtl' if page_lang in RTL_LANGUAGES else 'ltr'
    # Translated nav/footer labels; empty for English so templates keep their
    # literal wording via |default.
    context['ui'] = ui_strings(page_lang)
    # The nav's Help link: the WordPress support page in the reader's language where it has one.
    context['support_url'] = ('https://www.realbible.tech/support/' if page_lang not in SUPPORT_PAGE_LANGUAGES
                              else f'https://www.realbible.tech/{page_lang}/support/')

    if not book and book_slug:
        book = slug_to_book(book_slug) or book_slug.replace('-', ' ').title()

    if not book and request.GET:
        book = request.GET.get('book')
        chapter = request.GET.get('chapter')
        verse = request.GET.get('verse')

    if book and chapter:
        slug = book_slug or book_to_slug(book)
        if verse:
            context['meta_title'] = f"{book} {chapter}:{verse} | Original Translation & Context | RBT"
            context['meta_description'] = f"Read and study {book} {chapter}:{verse} with our deep original-language interlinear, rich footnotes, and accurate word-for-word translation."

            if slug:
                base_kwargs = {'book_slug': slug, 'chapter': chapter, 'verse': verse}
                route_name = 'verse_seo_view_lang' if page_lang != 'en' else 'verse_seo_view'
                kwargs = dict(base_kwargs)
                if route_name.endswith('_lang'):
                    kwargs['lang_code'] = page_lang
                path = reverse(route_name, kwargs=kwargs)
                context['canonical_url'] = request.build_absolute_uri(path)
                context['hreflang_alternates'] = _alternates(
                    'verse_seo_view', base_kwargs, translated_languages_for(slug, chapter)
                )
            else:
                params = urlencode({'book': book, 'chapter': chapter, 'verse': verse})
                context['canonical_url'] = f"{request.build_absolute_uri('/')}?{params}"
        else:
            context['meta_title'] = f"{book} {chapter} | Original Hebrew & Greek Interlinear | RBT"
            context['meta_description'] = f"Dive deep into {book} {chapter} through the Real Bible Translation project. Access literal Greek and Hebrew analysis with extensive context and footnotes."

            if slug:
                base_kwargs = {'book_slug': slug, 'chapter': chapter}
                route_name = 'chapter_seo_view_lang' if page_lang != 'en' else 'chapter_seo_view'
                kwargs = dict(base_kwargs)
                if route_name.endswith('_lang'):
                    kwargs['lang_code'] = page_lang
                path = reverse(route_name, kwargs=kwargs)
                context['canonical_url'] = request.build_absolute_uri(path)
                context['hreflang_alternates'] = _alternates(
                    'chapter_seo_view', base_kwargs, translated_languages_for(slug, chapter)
                )
            else:
                params = urlencode({'book': book, 'chapter': chapter})
                context['canonical_url'] = f"{request.build_absolute_uri('/')}?{params}"

    elif q:
        context['meta_title'] = f"Search Results for '{q}' | RBT"
        context['meta_description'] = f"Search results for '{q}' in the Real Bible Translation project database."

    if request.path.startswith('/edit') or request.path.startswith('/translate'):
         context['meta_robots'] = "noindex, nofollow"
    else:
         context['meta_robots'] = "index, follow, max-image-preview:large"

    return context
