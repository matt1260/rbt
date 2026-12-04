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
        return ['search', 'storehouse', 'updates', 'signs']

    def location(self, item):
        return reverse(item)
