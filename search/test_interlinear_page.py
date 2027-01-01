from unittest import mock

from django.test import SimpleTestCase

from search import interlinear as il

ROWS = [
    ('Tit.2.5-01', '435', 'andrasin', 'ἀνδράσιν', 'men', 'N-DMP', 'Noun - Dative Masculine Plural'),
    ('Tit.2.5-02', '3588', 'ho', 'ὁ', 'the', 'Art-NMS', 'Article - Nominative Masculine Singular'),
    ('Tit.2.6-01', '9993', 'x', 'λόγος', 'a <b>word</b>', 'N-NMS', 'Noun - Nominative Masculine Singular'),
]
TEXTS = [(5, 'ἀνδράσιν, ὁ', '<h5>Their <i>own</i></h5><span style="color: blue;">men</span><a href="?footnote=2-5-2&amp;book=Tit"><sup>2</sup></a>'
          '<div class="tooltip-container"><img src="x.jpg"><div class="tooltip">a sign</div></div>'), (6, 'λόγος.', None)]


def chapter(rows=ROWS, texts=TEXTS, mapping=None, stamp=1):
    il._RECENT.clear()
    stamps = mock.Mock()
    stamps.objects.order_by.return_value.values_list.return_value.first.return_value = stamp
    with mock.patch.object(il, 'execute_query', side_effect=[rows, texts]), mock.patch('search.models.InterlinearConfig', stamps), \
            mock.patch('translate.translator.load_json', return_value=mapping or {}), mock.patch.object(il, 'verse_variants', return_value=None), \
            mock.patch('search.word_occurrences.strongs_counts', return_value={'435': 216, '3588': 20038}):
        return il.chapter('Titus', 2)


class TextTests(SimpleTestCase):
    def test_translation_without_its_headings_and_signs(self):
        text, headings = il.split_translation(TEXTS[0][2])
        self.assertEqual(headings, ['Their <i>own</i>'])
        self.assertNotIn('sign', text)
        self.assertNotIn('img', text)
        self.assertIn('href="/?footnote=2-5-2&amp;book=Tit"', text)      # the page is not at the reader's root
        self.assertEqual(il.split_translation(None), ('', []))

    def test_heading_inside_a_colour_span(self):
        text, headings = il.split_translation('<span style="color: blue;"><h5>"This Side"</h5>This one</span> was')
        self.assertEqual((text, headings), ('<span style="color: blue;">This one</span> was', ['"This Side"']))

    def test_punctuation_follows_its_word(self):
        self.assertEqual(il.punctuation(['ἦν', 'λόγος', 'καὶ'], 'ἦν ὁ λόγος, καὶ'), ['', ',', ''])
        self.assertEqual(il.punctuation(['λόγος'], 'λόγος [καὶ θεός].'), [''])
        self.assertEqual(il.punctuation(['ἦν', 'λόγος'], 'ἦν — λόγος;'), [' —', ';'])
        self.assertEqual(il.punctuation(['ἦν'], ''), [''])


class ChapterTests(SimpleTestCase):
    def test_words_texts_and_tables(self):
        data = chapter(mapping={'Tit.2.5-01': 'husbands', '435': 'males'})
        first, second = data['verses']
        self.assertEqual([(w['greek'], w['mark'], w['gloss'], w['gender']) for w in first['words']],
                         [('ἀνδράσιν', ',', 'husbands', 'm'), ('ὁ', '', 'the', 'm')])
        self.assertEqual((first['headings'], second['rbt']), (['Their <i>own</i>'], ''))
        self.assertEqual(data['lexicon']['435'], ['ἀνήρ', 'anēr', 216, 1])
        self.assertEqual(data['lexicon']['9993'][3], 0)                 # no lexicon page above Strong's own numbers
        self.assertEqual(data['parses']['N-DMP'], 'Noun - Dative Masculine Plural')

    def test_an_edit_shows_at_once(self):
        il._RECENT.clear()
        self.assertEqual(chapter()['verses'][0]['words'][0]['gloss'], 'men')
        kept = dict(il._RECENT)
        changed = chapter(mapping={'435': 'males'}, stamp=2)
        self.assertEqual(changed['verses'][0]['words'][0]['gloss'], 'males')
        self.assertNotEqual(kept[('Tit', 2)][0], il._RECENT[('Tit', 2)][0])

    def test_only_new_testament_chapters(self):
        with mock.patch.object(il, 'execute_query') as q:
            self.assertIsNone(il.chapter('Genesis', 1))
            self.assertIsNone(il.chapter('Titus', 4))
        q.assert_not_called()

    def test_word_html_is_escaped_and_linked(self):
        data = chapter()
        html = il.words_html(data['verses'][0], data['lexicon'])
        self.assertIn('id="v5w1" href="/lexicon/greek/g435/"', html)
        self.assertIn('<span class="p">,</span>', html)
        other = il.words_html(data['verses'][1], data['lexicon'])
        self.assertIn('a &lt;b&gt;word&lt;/b&gt;', other)
        self.assertNotIn('href', other)
        self.assertNotIn('</script', il.page_json({'lexicon': {'1': ['</script>']}, 'parses': {}}))


class PageTests(SimpleTestCase):
    def get(self, path, data=None):
        static = mock.patch('django.contrib.staticfiles.storage.staticfiles_storage.url', side_effect=lambda p: '/static/' + p)
        with static, mock.patch.object(il, 'chapter', return_value=data):
            return self.client.get(path, REMOTE_ADDR='10.18.27.1')     # its own visitor, so the other tests keep their 60 requests a minute

    def test_chapter_page(self):
        page = self.get('/interlinear/titus/2/', chapter())
        self.assertEqual(page.status_code, 200)
        html = page.content.decode()
        self.assertIn('<title>Titus 2 Interlinear', html)
        self.assertIn('href="/titus/2/5/"', html)
        self.assertIn('href="/interlinear/titus/1/"', html)
        self.assertIn('href="/interlinear/titus/3/"', html)

    def test_books_run_on(self):
        from search.views.interlinear_views import _neighbours
        self.assertEqual(_neighbours('Titus', 3)[1], {'label': 'Philemon 1', 'url': '/interlinear/philemon/1/'})
        self.assertIsNone(_neighbours('Matthew', 1)[0])
        self.assertIsNone(_neighbours('Revelation', 22)[1])

    def test_other_addresses(self):
        self.assertRedirects(self.get('/interlinear/1-peter/'), '/interlinear/1-peter/1/', fetch_redirect_response=False)
        self.assertEqual(self.get('/interlinear/genesis/').status_code, 404)
        self.assertEqual(self.get('/interlinear/genesis/1/').status_code, 404)
        self.assertEqual(self.get('/interlinear/titus/9/').status_code, 404)

    def test_every_book_is_the_readers_own(self):
        from search.seo_utils import slug_to_book
        from translate.translator import book_abbreviations
        for name, (abbrev, slug, _n) in il.BOOKS.items():
            self.assertEqual(book_abbreviations[name], abbrev)
            self.assertEqual((slug_to_book(slug) or '').replace(' ', ''), name.replace(' ', ''))

    def test_links_to_it(self):
        self.assertEqual(il.href('1 Peter', '2'), '/interlinear/1-peter/2/')
        self.assertEqual([il.href('Titus', 4), il.href('Genesis', 1), il.href('Titus', None)], ['', '', ''])
        from search.sitemaps import InterlinearSitemap
        addresses = InterlinearSitemap().items()
        self.assertEqual((len(addresses), addresses[0], addresses[-1]), (261, '/interlinear/', '/interlinear/revelation/22/'))
