from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from urllib.parse import urlencode
from translate.translator import old_testament_books, new_testament_books
from search.seo_utils import book_to_slug, translated_chapters
from search.translation_utils import SUPPORTED_LANGUAGES
import datetime

class BibleChapterSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8
    protocol = "https"

    def items(self):
        # We can simulate chapters using a dictionary. 
        # For simplicity in this static map without fully probing the DB for max chapters per book:
        # We will map standard chapter counts for 66 books.
        bible_chapter_counts = {
            'Genesis': 50, 'Exodus': 40, 'Leviticus': 27, 'Numbers': 36, 'Deuteronomy': 34,
            'Joshua': 24, 'Judges': 21, 'Ruth': 4, '1 Samuel': 31, '2 Samuel': 24,
            '1 Kings': 22, '2 Kings': 25, '1 Chronicles': 29, '2 Chronicles': 36,
            'Ezra': 10, 'Nehemiah': 13, 'Esther': 10, 'Job': 42, 'Psalms': 150,
            'Proverbs': 31, 'Ecclesiastes': 12, 'Song of Solomon': 8, 'Isaiah': 66,
            'Jeremiah': 52, 'Lamentations': 5, 'Ezekiel': 48, 'Daniel': 12,
            'Hosea': 14, 'Joel': 3, 'Amos': 9, 'Obadiah': 1, 'Jonah': 4,
            'Micah': 7, 'Nahum': 3, 'Habakkuk': 3, 'Zephaniah': 3, 'Haggai': 2,
            'Zechariah': 14, 'Malachi': 4,
            'Matthew': 28, 'Mark': 16, 'Luke': 24, 'John': 21, 'Acts': 28,
            'Romans': 16, '1 Corinthians': 16, '2 Corinthians': 13, 'Galatians': 6,
            'Ephesians': 6, 'Philippians': 4, 'Colossians': 4, '1 Thessalonians': 5,
            '2 Thessalonians': 3, '1 Timothy': 6, '2 Timothy': 4, 'Titus': 3,
            'Philemon': 1, 'Hebrews': 13, 'James': 5, '1 Peter': 5, '2 Peter': 3,
            '1 John': 5, '2 John': 1, '3 John': 1, 'Jude': 1, 'Revelation': 22
        }
        
        items = []
        # English: every chapter of every book.
        for book, count in bible_chapter_counts.items():
            slug = book_to_slug(book)
            if not slug:
                continue
            for chapter in range(1, count + 1):
                items.append((slug, chapter, 'en'))

        # Translations: only chapters that actually have one, in each language
        # that has one. This shares seo_utils.translated_chapters() with the
        # hreflang cluster, so the two cannot drift -- we never submit a URL we
        # don't advertise, or advertise one we don't submit. The previous
        # behaviour emitted a fixed 10-language list for every chapter, which
        # submitted URLs that just render the English fallback.
        for (slug, chapter), languages in sorted(translated_chapters().items()):
            for lang in sorted(languages):
                if lang in SUPPORTED_LANGUAGES:
                    items.append((slug, chapter, lang))
        return items

    # Stable content date. Returning date.today() here (the previous behaviour)
    # claimed all ~13k URLs changed every single day, which makes Google discount
    # lastmod entirely and slows re-crawling.
    CONTENT_LASTMOD = datetime.date(2026, 8, 26)

    def lastmod(self, item):
        return self.CONTENT_LASTMOD

    def location(self, item):
        # items() already resolved book names to slugs and dropped anything
        # without one, so no query-string fallback is needed here.
        slug, chapter, lang = item
        if lang == 'en':
            return reverse('chapter_seo_view', kwargs={'book_slug': slug, 'chapter': chapter})
        return reverse('chapter_seo_view_lang', kwargs={'lang_code': lang, 'book_slug': slug, 'chapter': chapter})

class StaticViewSitemap(Sitemap):
    priority = 0.5
    changefreq = "daily"
    protocol = "https"

    def items(self):
        return ['search', 'storehouse', 'updates', 'signs', 'homonyms']

    def location(self, item):
        return reverse(item)


class InterlinearSitemap(Sitemap):
    """The New Testament interlinear: its front page and its 260 chapters (search/interlinear.py)."""
    changefreq = "monthly"
    priority = 0.6
    protocol = "https"

    def items(self):
        from search.interlinear import BOOKS
        return ['/interlinear/'] + [f'/interlinear/{slug}/{n}/' for _abbrev, slug, chapters in BOOKS.values() for n in range(1, chapters + 1)]

    def location(self, item):
        return item


class BibleVerseSitemap(Sitemap):
    """Every English verse page of one testament ('ot' or 'nt'), from static/data/bible-index.json,
    the same verse counts the reader's jump box and search use. One testament per file keeps each
    sitemap under Google's 50,000-URL limit."""
    changefreq = "monthly"
    priority = 0.6
    protocol = "https"

    # The verse page's current shape (heading, canonical, untranslated-verse text) dates from here.
    CONTENT_LASTMOD = datetime.date(2026, 12, 17)

    def __init__(self, testament):
        self.testament = testament

    def items(self):
        from search.search_index import BOOKS
        return [(book['slug'], chapter, verse)
                for book in BOOKS if book['t'] == self.testament
                for chapter, count in enumerate(book['v'], start=1)
                for verse in range(1, count + 1)]

    def lastmod(self, item):
        return self.CONTENT_LASTMOD

    def location(self, item):
        slug, chapter, verse = item
        return f'/{slug}/{chapter}/{verse}/'


def sitemap_languages():
    """Languages with at least one translated chapter (seo_utils.translated_chapters), in code order:
    one translated-verse sitemap file each."""
    languages = set()
    for codes in translated_chapters().values():
        languages |= codes
    return sorted(lang for lang in languages if lang in SUPPORTED_LANGUAGES and lang != 'en')


class TranslatedVerseSitemap(Sitemap):
    """The verse pages of one language (/es/john/3/16/) that have that language's text: a real,
    non-failed translation row, in a chapter the verse page's own hreflang advertises for the
    language. Any other verse under the language's URL would show English, so it is left out."""
    changefreq = "monthly"
    priority = 0.5
    protocol = "https"
    CONTENT_LASTMOD = datetime.date(2026, 12, 17)

    def __init__(self, language):
        self.language = language

    def items(self):
        from search.db_utils import execute_query
        from search.search_index import BOOKS

        rows = execute_query(
            """
            SELECT DISTINCT book, chapter, verse FROM verse_translations
            WHERE language_code = %s
              AND footnote_id IS NULL
              AND verse > 0
              AND COALESCE(TRIM(verse_text), '') <> ''
              AND verse_text NOT LIKE '[Translation%%'
            """,
            (self.language,),
            fetch='all',
        ) or []
        order = {book['slug']: (i, book['v']) for i, book in enumerate(BOOKS)}
        chapters = translated_chapters()
        items = set()
        for book, chapter, verse in rows:
            slug = book_to_slug(book)
            if slug not in order or self.language not in chapters.get((slug, chapter), ()):
                continue
            counts = order[slug][1]
            if 1 <= chapter <= len(counts) and 1 <= verse <= counts[chapter - 1]:
                items.add((slug, chapter, verse))
        return sorted(items, key=lambda item: (order[item[0]][0], item[1], item[2]))

    def lastmod(self, item):
        return self.CONTENT_LASTMOD

    def location(self, item):
        slug, chapter, verse = item
        return f'/{self.language}/{slug}/{chapter}/{verse}/'


class WordOccurrenceSitemap(Sitemap):
    """/word/greek/<N>/ and /word/hebrew/<N>/: every Strong's number that has occurrences (the same
    counts the interlinear's occurrence bars link from)."""
    changefreq = "monthly"
    priority = 0.5
    protocol = "https"
    CONTENT_LASTMOD = datetime.date(2026, 12, 17)

    def items(self):
        from search.word_occurrences import strongs_counts
        return [(language, number)
                for language in ('greek', 'hebrew')
                for number in sorted(strongs_counts(language), key=int)]

    def lastmod(self, item):
        return self.CONTENT_LASTMOD

    def location(self, item):
        language, number = item
        return f'/word/{language}/{number}/'


class LibraryBuhlSitemap(Sitemap):
    """The Gesenius-Buhl edition: its front page and every printed page (search/views/library_views.py)."""
    changefreq = "monthly"
    priority = 0.5
    protocol = "https"

    def items(self):
        from search.library import buhl_page_list
        pages = buhl_page_list()
        return [''] + [p['label'] for p in pages] if pages else []

    def location(self, item):
        return reverse('library_buhl_page', kwargs={'label': item}) if item else reverse('library_buhl')


class LibraryFuerstSitemap(Sitemap):
    """Fürst's lexicon: its front page and every printed page (search/fuerst.py)."""
    changefreq = "monthly"
    priority = 0.5
    protocol = "https"

    def items(self):
        from search.fuerst import page_href, pages
        every = pages()
        return ['/library/fuerst/'] + [page_href(p['label']) for p in every] if every else []

    def location(self, item):
        return item


class LibraryParkhurstSitemap(Sitemap):
    """Parkhurst's lexicon: its front page, the introduction and every printed page (search/parkhurst.py)."""
    changefreq = "monthly"
    priority = 0.4
    protocol = "https"

    def items(self):
        from search.parkhurst import page_href, pages
        every = pages()
        return ['/library/parkhurst/', '/library/parkhurst/introduction/'] + [page_href(p['label']) for p in every] if every else []

    def location(self, item):
        return item


class LibraryLaneSitemap(Sitemap):
    """Lane's Arabic-English Lexicon: its front page, the letters and every root (search/lane.py)."""
    changefreq = "monthly"
    priority = 0.4
    protocol = "https"

    def items(self):
        from search.lane import letters
        idx = letters()
        if not idx:
            return []
        return ['/library/lane/'] + [l['href'] for l in idx] + [r['href'] for l in idx for r in l['roots']]

    def location(self, item):
        return item


class LibraryGkcSitemap(Sitemap):
    """Gesenius' Hebrew Grammar: the contents and every section (search/grammar.py)."""
    changefreq = "monthly"
    priority = 0.5
    protocol = "https"

    def items(self):
        from search.grammar import contents
        parts = contents()
        return ['/library/gkc/'] + [s['href'] for p in parts for s in p['sections']] if parts else []

    def location(self, item):
        return item


class LibraryScrollsSitemap(Sitemap):
    """The non-biblical Dead Sea Scrolls: the list and every scroll's text (search/qumran.py)."""
    changefreq = "monthly"
    priority = 0.5
    protocol = "https"

    def items(self):
        from search.qumran import PAGE_WORDS, layout, scroll_href, scroll_slug, scrolls
        groups = scrolls()
        if not groups:
            return []
        out = ['/library/scrolls/']
        for g in groups:
            for s in g['scrolls']:
                # only a scroll longer than one page needs its layout read (a query each)
                pages = ((layout(scroll_slug(s['scroll'])) or {}).get('pages', 1)
                         if s['words'] > PAGE_WORDS else 1)
                out += [scroll_href(s['scroll'], page=n) for n in range(1, pages + 1)]
        return out

    def location(self, item):
        return item


class LibraryMenahemSitemap(Sitemap):
    """Menahem ben Saruq's Mahberet: its front page and the letters (search/menahem.py)."""
    changefreq = "monthly"
    priority = 0.5
    protocol = "https"

    def items(self):
        from search import introductions
        from search.menahem import letters
        idx = letters()
        return ['/library/menahem/'] + introductions.hrefs('menahem') + [l['href'] for l in idx] if idx else []

    def location(self, item):
        return item


class LibraryCommentatorsSitemap(Sitemap):
    """Rashi, Ibn Ezra and Radak on words: the front page and every chapter done so far (search/commentators.py)."""
    changefreq = "monthly"
    priority = 0.5
    protocol = "https"

    def items(self):
        from search.commentators import chapter_href, chapters
        done = chapters()
        return ['/library/commentators/'] + [chapter_href(b, c) for b, cs in done.items() for c in cs] if done else []

    def location(self, item):
        return item


class LibraryRadakSitemap(Sitemap):
    """Radak's Sefer HaShorashim: its front page and every root translated so far (search/radak.py)."""
    changefreq = "monthly"
    priority = 0.5
    protocol = "https"

    def items(self):
        from search import introductions
        from search.radak import letters
        idx = letters()
        return ['/library/radak/'] + introductions.hrefs('radak') + [e['href'] for l in idx for e in l['entries']] if idx else []

    def location(self, item):
        return item
