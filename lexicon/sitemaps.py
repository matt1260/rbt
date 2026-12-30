from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from lexicon.greek import greek_words
from lexicon.views import _all_dictionary_words


class LexiconWordSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.6
    protocol = "https"

    def items(self):
        return _all_dictionary_words()

    def location(self, item):
        return reverse('lexicon_word_detail', kwargs={'strongs': item['slug']})


class GreekLexiconSitemap(Sitemap):
    """/lexicon/greek/ and one page for every word of the Greek New Testament."""
    changefreq = "monthly"
    priority = 0.6
    protocol = "https"

    def items(self):
        return [None] + [w['slug'] for w in greek_words()]

    def location(self, item):
        return reverse('lexicon_greek_word', kwargs={'strongs': item}) if item else reverse('lexicon_greek_index')
