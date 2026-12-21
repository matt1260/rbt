"""Tests for the non-biblical Dead Sea Scrolls (search/qumran.py, import_library_dss_texts)."""
from unittest import mock

from django.test import SimpleTestCase

from search import qumran
from search.management.commands.import_library_dss_texts import clean_name


class LabelTests(SimpleTestCase):
    def test_fragments(self):
        self.assertEqual(qumran.frag_label('3'), '3')
        self.assertEqual(qumran.frag_label('f2i'), '2 i')
        self.assertEqual(qumran.frag_label('f1ii+2'), '1 ii+2')
        self.assertEqual(qumran.frag_label('f3iv'), '3 iv')
        self.assertEqual(qumran.frag_label('f7a'), '7a')
        self.assertEqual(qumran.frag_label('f2+2a_c'), '2+2a–c')

    def test_cite_and_anchor(self):
        self.assertEqual(qumran.cite('1QS', '3', '13'), '1QS 3:13')
        self.assertEqual(qumran.cite('4Q266', 'f2i', '13'), '4Q266 2 i 13')
        self.assertEqual(qumran.anchor('f2+2a_c', '4'), 'l-f2-2a-c-4')

    def test_sort_and_sites(self):
        order = sorted(['11Q19', '4Q171', 'CD', '1Q20', '4Q7', '1QS', 'Mas1k', '1QHa'], key=qumran.sort_key)
        self.assertEqual(order, ['1QHa', '1QS', '1Q20', '4Q7', '4Q171', '11Q19', 'CD', 'Mas1k'])
        self.assertEqual(qumran.site_of('11Q19')[1], 'Qumran Cave 11')
        self.assertEqual(qumran.site_of('CD')[1], 'Cairo Genizah')

    def test_names(self):
        self.assertEqual(qumran.display_name('Instruction d'), 'Instruction<sup>d</sup>')
        self.assertEqual(qumran.display_name('Community Rule'), 'Community Rule')
        self.assertEqual(clean_name('4Q418', '4Q Instruction d'), 'Instruction d')
        self.assertEqual(clean_name('4Q999', '4Q999'), '')


class WordTests(SimpleTestCase):
    def test_marks(self):
        self.assertEqual(qumran.word_html('', 'g', compact=True), '…')
        self.assertEqual(qumran.word_html('עושה', 'ppur', compact=True), 'עו<u>ש</u><i>[ה]</i>')
        self.assertEqual(qumran.word_html('א?ב', 'pxp', compact=True), 'א◦ב')
        self.assertEqual(qumran.word_html('כול', 'ppp', href='/lexicon/hebrew/h3605/', compact=True),
                         '<a href="/lexicon/hebrew/h3605/">כול</a>')

    def test_full_markup(self):
        out = qumran.word_html('יחד', 'prr', hit=True)
        self.assertEqual(out, '<span class="q-w q-hit">י<span class="q-r">[חד]</span></span>')
        out = qumran.word_html('כול', 'ppp', href='/lexicon/hebrew/h3605/', title='H3605 all')
        self.assertIn('title="H3605 all"', out)


class PagingTests(SimpleTestCase):
    def test_split_keeps_columns_whole(self):
        rows = [('1', '1', 'x', 'p', None)] * 1500 + [('2', '1', 'x', 'p', None)] * 1500 + \
               [('3', '1', 'x', 'g', None)] * 10 + [('3', '1', 'x', 'p', None)] * 100
        parts, page_of, pages = qumran._split(rows)
        self.assertEqual(pages, 2)
        self.assertEqual(page_of, {'1': 1, '2': 2, '3': 2})
        self.assertEqual(parts[2], ['3', 100])            # gaps are not words

    def test_hrefs(self):
        self.assertEqual(qumran.scroll_href('1QS'), '/library/scrolls/1QS/')
        self.assertEqual(qumran.scroll_href('11Q19', '52', '11', page=4), '/library/scrolls/11Q19/4/#l-52-11')
        with mock.patch.object(qumran, 'layout', return_value={'page_of': {'52': 4}}):
            self.assertEqual(qumran.line_href('11Q19', '52', '11'), '/library/scrolls/11Q19/4/#l-52-11')

    def test_word_uses_numbers(self):
        with mock.patch.object(qumran, 'word_uses', side_effect=lambda n, samples: {'count': 1, 'n': n}):
            out = qumran.uses_for_words(['H0430', '1254a', '0', '', 'x', '430'])
        self.assertEqual(sorted(out['words']), ['1254', '430'])


class UsesTests(SimpleTestCase):
    def test_restored_words_are_not_counted(self):
        uses = [('1QS', '1', '1', 5, 'ppp', 'Community Rule', 100), ('1QS', '1', '2', 9, 'rrr', 'Community Rule', 100),
                ('4Q7', 'f1', '1', 20, 'rr', '', 10)]
        line = [(5, 'יחד', 'ppp', ['3162'])]
        with mock.patch.object(qumran, 'ready', return_value=True), \
                mock.patch.object(qumran, 'execute_query', side_effect=[uses, line]), \
                mock.patch.object(qumran, '_glosses', return_value={}), \
                mock.patch.object(qumran, 'layout', return_value=None), \
                mock.patch('search.db_utils.safe_cache_get', return_value=None), \
                mock.patch('search.db_utils.safe_cache_set'):
            out = qumran.word_uses('3162')
        self.assertEqual((out['count'], out['restored'], out['scroll_count']), (1, 2, 1))
        self.assertEqual(out['samples'][0]['cite'], '1QS 1:1')


class PageTests(SimpleTestCase):
    databases = {'default'}

    def test_missing_scroll_is_404(self):
        with mock.patch.object(qumran, 'scroll_page', return_value=None):
            self.assertEqual(self.client.get('/library/scrolls/NOPE/').status_code, 404)

    def test_page_one_redirects(self):
        r = self.client.get('/library/scrolls/1QS/1/')
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r['Location'], '/library/scrolls/1QS/')

    def test_qumran_endpoint(self):
        with mock.patch.object(qumran, 'word_uses', return_value={'count': 3}):
            r = self.client.get('/word/hebrew/qumran/?n=3162')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['words'], {'3162': {'count': 3}})
        self.assertEqual(self.client.get('/word/greek/qumran/?n=1').status_code, 404)
