"""Tests for Jastrow in the library (search/library.py jastrow_for_words, lexicon_jastrow, clean_html)."""
from unittest import mock

from django.test import SimpleTestCase

from search import library as lib

ROW = ('H4908', 'מִשְׁכָּן', 'm.', '<ul class="lib-senses"><li><i>dwelling</i></li></ul>',
       'https://www.sefaria.org/Jastrow,_מִשְׁכָּן.1', 'pointed', ' ch. ', 'M01234')


class CleanTests(SimpleTestCase):
    HTML = ('<i>dwelling</i>. <a class="refLink" href="/Eruvin.2a.14" data-ref="Eruvin 2a:14">Erub. 2ᵃ</a>, '
            'v. <a dir="rtl" class="refLink" href="/Jastrow,_מִקְדָּשׁ.1" data-ref="Jastrow, מִקְדָּשׁ 1">מִקְדָּשׁ</a>; '
            '<a class="refLink" href="/Exodus.25.9" data-ref="Exodus 25:9">Ex. XXV, 9</a>')

    def test_talmud_to_sefaria_bible_to_reader(self):
        out = lib.clean_html(self.HTML, lambda h: '/word/hebrew/4720/' if h == 'מִקְדָּשׁ' else None,
                             xref='Jastrow, ', sefaria_others=True)
        self.assertIn('href="https://www.sefaria.org/Eruvin.2a.14"', out)
        self.assertIn('href="/word/hebrew/4720/"', out)
        self.assertIn('href="/exodus/25/9/"', out)

    def test_klein_defaults_drop_other_links(self):
        out = lib.clean_html(self.HTML)
        self.assertNotIn('sefaria.org', out)
        self.assertIn('Erub. 2ᵃ', out)


class LookupTests(SimpleTestCase):
    def setUp(self):
        self.cache = {}
        mock.patch('search.db_utils.safe_cache_get', side_effect=lambda k, d=None: self.cache.get(k, d)).start()
        mock.patch('search.db_utils.safe_cache_set', side_effect=lambda k, v, t=None: self.cache.__setitem__(k, v)).start()
        self.addCleanup(mock.patch.stopall)

    def test_for_words(self):
        with mock.patch.object(lib, 'execute_query', side_effect=[[ROW], [('credit',)]]) as q:
            out = lib.jastrow_for_words(['4908', 'H4908', '430'])
        self.assertEqual(q.call_args_list[0][0][1], (['H4908', 'H430'], lib.JASTROW))
        e = out['words']['4908'][0]
        self.assertEqual((e['headword'], e['morph'], e['aramaic']), ('מִשְׁכָּן', 'm.', True))
        self.assertEqual(out['credit'], 'credit')

    def test_lexicon_cached_and_missing_tables(self):
        with mock.patch.object(lib, 'execute_query', side_effect=[[ROW], [('credit',)]]):
            self.assertEqual(len(lib.lexicon_jastrow(4908)['entries']), 1)
        with mock.patch.object(lib, 'execute_query', side_effect=AssertionError('cached')):
            self.assertEqual(len(lib.lexicon_jastrow('H4908')['entries']), 1)
        with mock.patch.object(lib, 'execute_query', side_effect=Exception('relation does not exist')):
            self.assertIsNone(lib.lexicon_jastrow(1))
            self.assertEqual(lib.jastrow_for_words(['1']), {'credit': '', 'words': {}})


class EndpointTests(SimpleTestCase):
    databases = {'default'}

    def test_endpoint(self):
        with mock.patch('search.library.jastrow_for_words', return_value={'credit': '', 'words': {}}) as f:
            r = self.client.get('/word/hebrew/jastrow/?n=4908,430')
        self.assertEqual(r.status_code, 200)
        f.assert_called_once_with(['4908', '430'])
        self.assertEqual(self.client.get('/word/greek/jastrow/?n=1').status_code, 404)
