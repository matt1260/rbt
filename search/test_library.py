"""The etymology library (search/library.py): Klein's HTML, homonym keys, and the word endpoint."""
import json
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, TestCase

from search import library as lib
from search.views import word_views


class HomonymKeyTests(SimpleTestCase):
    def test_numeral_is_split_off(self):
        self.assertEqual(lib.split_homonym('נקב ᴵᴵᴵ'), ('נקב', 3))
        self.assertEqual(lib.split_homonym('בַּר ⱽᴵᴵ'), ('בַּר', 7))
        self.assertEqual(lib.split_homonym('נֶֽפֶשׁ'), ('נֶֽפֶשׁ', None))

    def test_base_drops_meteg_and_numeral_but_keeps_pointing(self):
        self.assertEqual(lib.base_key('חֶֽסֶד ᴵᴵ'), lib.base_key('חֶסֶד'))
        self.assertNotEqual(lib.base_key('בַּר ᴵ'), lib.base_key('בֹּר ᴵ'))

    def test_consonants(self):
        self.assertEqual(lib.consonants('נֶֽפֶשׁ'), 'נפש')


class CleanHtmlTests(SimpleTestCase):
    def test_verse_links_go_to_the_reader(self):
        html = '<a class="refLink" href="/Jeremiah.52.15" data-ref="Jeremiah 52:15">Jer. 52:15</a>'
        out = lib.clean_html(html)
        self.assertIn('href="/jeremiah/52/15/"', out)
        self.assertIn('class="lib-verse"', out)
        self.assertNotIn('data-ref', out)

    def test_numbered_books(self):
        self.assertEqual(lib.verse_href('I Samuel 1:15'), '/1-samuel/1/15/')
        self.assertEqual(lib.verse_href('Song of Songs 2:1'), '/song-of-solomon/2/1/')
        self.assertIsNone(lib.verse_href('Berakhot 5a'))

    def test_klein_cross_reference_becomes_word_link_or_hebrew_span(self):
        html = ('<a dir="rtl" class="refLink" href="/Klein Dictionary,_נפשׁ.1" data-ref="Klein Dictionary, נפשׁ 1">נפשׁ</a> '
                '<a dir="rtl" class="refLink" href="/Klein Dictionary,_xyz.1" data-ref="Klein Dictionary, xyz 1">xyz</a>')
        out = lib.clean_html(html, lambda hw: '/word/hebrew/5314/' if hw == 'נפשׁ' else None)
        self.assertIn('href="/word/hebrew/5314/"', out)
        self.assertRegex(out, r'<span (dir="rtl" lang="he"|lang="he" dir="rtl")>xyz</span>')
        self.assertNotIn('Klein Dictionary', out)

    def test_other_links_keep_only_their_text(self):
        out = lib.clean_html('see <a href="/Berakhot.5a" data-ref="Berakhot 5a">Ber. 5a</a>')
        self.assertEqual(out, 'see Ber. 5a')

    def test_unsafe_markup_is_removed(self):
        out = lib.clean_html('<i>nafs</i><script>alert(1)</script><a href="javascript:x" data-ref="Genesis 1:1">G</a>'
                             '<img src=x onerror=alert(1)>')
        self.assertNotIn('script', out)
        self.assertNotIn('onerror', out)
        self.assertNotIn('javascript', out)
        self.assertIn('<i>nafs</i>', out)

    def test_brackets_around_notes_are_dropped(self):
        self.assertEqual(lib.strip_brackets('[From נפשׁ.]'), 'From נפשׁ.')


class SensesTests(SimpleTestCase):
    def test_numbered_senses_and_later_hebrew_marked(self):
        html = lib.senses_html([{}, {'definition': 'breath.', 'number': '1'},
                                {'definition': 'tomb stone.', 'number': '7', 'language_code': 'PBH'}])
        self.assertIn('<b class="lib-n">1</b> breath.', html)
        self.assertIn('class="is-later"', html)
        self.assertIn('title="Post-Biblical Hebrew', html)

    def test_verb_stems_are_labelled(self):
        html = lib.senses_html([{'senses': [{'definition': 'he rested.'}],
                                 'grammar': {'binyan_form': ['נָפַשׁ'], 'verbal_stem': '— Qal'}}])
        self.assertIn('<span class="lib-stem">Qal</span>', html)
        self.assertIn('נָפַשׁ', html)
        self.assertIn('he rested.', html)

    def test_first_gloss_skips_empty_senses(self):
        self.assertEqual(lib.first_gloss([{}, {'senses': [{'definition': 'to <i>be</i> fat.'}]}]), 'to be fat.')


class EtymologyLookupTests(SimpleTestCase):
    def test_greek_and_empty_requests_do_not_query(self):
        with mock.patch.object(lib, 'execute_query') as q:
            self.assertEqual(lib.etymology(['3056'], 'greek'), {'credit': None, 'words': {}})
            self.assertEqual(lib.etymology(['', 'x']), {'credit': None, 'words': {}})
        q.assert_not_called()

    def test_missing_schema_means_no_section(self):
        with mock.patch.object(lib, 'execute_query', side_effect=Exception('relation "library.entry" does not exist')):
            self.assertEqual(lib.etymology(['5315']), {'credit': None, 'words': {}})

    def test_entries_with_homonym_map(self):
        rows = [('H5344', 1, 'נקב ᴵᴵᴵ', 'נקב', 3, None, None, '<ul></ul>', 'Arab.', '', 'https://s', 'consonantal+gloss'),
                ('H5344', 2, 'נקב ᴵ', 'נקב', 1, None, None, '<ul></ul>', 'cp. Aram.', '', 'https://s', 'pointed')]
        sibs = [('נקב', 1, 'נקב ᴵ', 'to pierce.', ['H5344']), ('נקב', 2, 'נקב ᴵᴵ', 'to designate.', ['H5344']),
                ('נקב', 3, 'נקב ᴵᴵᴵ', 'to curse.', ['H5344']), ('נקב', 4, 'נקב ᴵⱽ', 'feminine.', [])]
        credit = [('Title', 'Ernest Klein', '1987', 'CC BY-NC', 'credit', 'https://www.sefaria.org/Klein_Dictionary')]
        with mock.patch.object(lib, 'execute_query', side_effect=[rows, sibs, credit]) as q:
            out = lib.etymology(['5344', '5344'])
        self.assertEqual(q.call_args_list[0].args[1][0], ['H5344'])          # numbers deduplicated
        entries = out['words']['5344']
        self.assertEqual([e['homonym'] for e in entries], ['I', 'III'])        # exact spelling first
        self.assertEqual(entries[0]['headword'], 'נקב')
        self.assertEqual([h['n'] for h in entries[0]['homonyms']], ['I', 'II', 'III', 'IV'])
        self.assertEqual(entries[0]['homonyms'][3]['strongs'], [])
        self.assertEqual(out['credit']['licence'], 'CC BY-NC')


class EtymologyEndpointTests(SimpleTestCase):
    def test_json_and_cache_header(self):
        req = RequestFactory().get('/word/hebrew/etymology/', {'n': '5315,1254'})
        with mock.patch('search.library.etymology', return_value={'credit': None, 'words': {}}) as e:
            resp = word_views.word_etymology(req, 'hebrew')
        e.assert_called_once_with(['5315', '1254'], 'hebrew')
        self.assertEqual(json.loads(resp.content), {'credit': None, 'words': {}})
        self.assertIn('public', resp['Cache-Control'])

    def test_unknown_language_is_404(self):
        from django.http import Http404
        with self.assertRaises(Http404):
            word_views.word_etymology(RequestFactory().get('/'), 'latin')


class BuhlForWordsTests(SimpleTestCase):
    ROW = ('H430', 'אֱלֹהִים', None, 'English <span lang="he">x</span>', 'Deutsch', '[{"printed": "39", "scan": 60}]',
           'pointed', 'b3001')

    def test_one_query_grouped_by_number_without_german(self):
        with mock.patch.object(lib, 'execute_query', side_effect=[[self.ROW], [('credit html',)]]) as q:
            data = lib.buhl_for_words(['430', 'H430', 'x', '7965'])
        keys = q.call_args_list[0][0][1][0]
        self.assertEqual(keys, ['H430', 'H7965'])
        self.assertEqual(data['credit'], 'credit html')
        entry = data['words']['430'][0]
        self.assertEqual(entry['headword'], 'אֱלֹהִים')
        self.assertNotIn('original', entry)
        self.assertEqual(entry['pages'][0]['href'], '/library/gesenius-buhl/39/#b3001')

    def test_missing_tables_and_empty_input(self):
        self.assertEqual(lib.buhl_for_words([]), {'credit': '', 'words': {}})
        with mock.patch.object(lib, 'execute_query', side_effect=Exception('relation "library.entry" does not exist')):
            self.assertEqual(lib.buhl_for_words(['430']), {'credit': '', 'words': {}})

    def test_endpoint(self):
        req = RequestFactory().get('/word/hebrew/gesenius-buhl/', {'n': '430,7965'})
        with mock.patch('search.library.buhl_for_words', return_value={'credit': '', 'words': {}}) as f:
            resp = word_views.word_buhl(req, 'hebrew')
        f.assert_called_once_with(['430', '7965'])
        self.assertEqual(resp.status_code, 200)
        self.assertIn('max-age=86400', resp['Cache-Control'])
        from django.http import Http404
        with self.assertRaises(Http404):
            word_views.word_buhl(RequestFactory().get('/'), 'greek')


class HomonymSetsTests(SimpleTestCase):
    ROWS = [  # base, homonym, headword, gloss, lang_code, links
        ('בַּר', 1, 'בַּר ᴵ', 'son', None, ['H1248 pointed']),
        ('בַּר', 2, 'בַּר ᴵᴵ', 'grain', None, ['H1250 pointed+gloss']),
        ('בַּר', 7, 'בַּר ⱽᴵᴵ', 'bar.', 'NH', []),
        ('נקב', 1, 'נקב ᴵ', 'to pierce.', None, ['H5344 pointed']),
        ('נקב', 3, 'נקב ᴵᴵᴵ', 'to curse.', None, ['H5344 consonantal+gloss']),
        ('קוֹם', 1, 'קוֹם ᴵ', 'curdled milk', 'PBH', []),      # no biblical word: left out
        ('קוֹם', 2, 'קוֹם ᴵᴵ', 'other', 'PBH', []),
    ]

    def build(self):
        from django.core.cache import cache
        with mock.patch.object(cache, 'get', return_value=None), \
                mock.patch('search.db_utils.safe_cache_set') as store, \
                mock.patch('search.word_occurrences.strongs_counts', return_value={'1248': 1, '1250': 14, '5344': 25}), \
                mock.patch.object(lib, 'strongs_glosses', return_value={'5344': 'to pierce'}), \
                mock.patch.object(lib, 'execute_query', return_value=self.ROWS):
            data = lib.homonym_sets()
        store.assert_called_once()
        return data

    def test_sets_merges_and_order(self):
        data = self.build()
        self.assertEqual([s['k'] for s in data['sets']], ['נקב', 'בר'])        # most frequent first
        nqb, bar = data['sets']
        self.assertEqual(nqb['x'], 1)                                         # H5344 holds two of Klein's words
        self.assertEqual(bar['x'], 0)
        self.assertEqual(nqb['S'], [{'n': 5344, 'g': 'to pierce', 'c': 25}])
        self.assertEqual(nqb['m'][1], {'n': 'III', 'g': 'to curse.', 'l': '', 's': [5344], 'e': []})
        self.assertEqual(bar['m'][1]['e'], [1250])                            # pointed+gloss is the same spelling
        self.assertEqual(bar['m'][2]['l'], 'NH')
        self.assertEqual(data['stats'], {'sets': 2, 'merged': 1, 'merged_occurrences': 25, 'words': 5})


class HomonymsPageTests(SimpleTestCase):
    def test_page_renders_with_data(self):
        data = {'sets': [], 'stats': {'sets': 907, 'merged': 261, 'merged_occurrences': 31841, 'words': 2000}}
        req = RequestFactory().get('/homonyms/', {'q': 'בר'})
        with mock.patch('search.library.homonym_sets', return_value=data), \
                mock.patch('django.shortcuts.render') as render:
            word_views.homonyms_page(req)
        ctx = render.call_args.args[2]
        self.assertEqual(render.call_args.args[1], 'homonyms.html')
        self.assertEqual(ctx['shown']['merged_occurrences'], '31,841')
        self.assertEqual(ctx['query'], 'בר')

    def test_missing_tables_is_404(self):
        from django.http import Http404
        with mock.patch('search.library.homonym_sets', side_effect=Exception('no relation')):
            with self.assertRaises(Http404):
                word_views.homonyms_page(RequestFactory().get('/homonyms/'))


class LexiconPageEtymologyTests(SimpleTestCase):
    """Klein's entries on /lexicon/hebrew/h<N>/."""

    def _found(self):
        sibs = [{'n': 'I', 'headword': 'ברא', 'gloss': 'to create.', 'strongs': [1254]},
                {'n': 'II', 'headword': 'ברא', 'gloss': 'to be fat.', 'strongs': []},
                {'n': 'III', 'headword': 'ברא', 'gloss': 'to cut down.', 'strongs': [1254]}]
        entry = {'morph': '', 'later': False, 'senses': '<ul class="lib-senses"><li>to create.</li></ul>',
                 'derivatives': '', 'link': 'https://www.sefaria.org/x', 'homonyms': sibs}
        return {'credit': {'html': 'Ernest Klein'}, 'words': {'1254': [
            {**entry, 'headword': 'ברא', 'homonym': 'I', 'method': 'pointed',
             'etymology': 'cp. <a class="lib-xref" href="/word/hebrew/4/">אב</a>'},
            {**entry, 'headword': 'ברא', 'homonym': 'III', 'method': 'consonantal+gloss', 'etymology': 'Arab.'},
        ]}}

    def setUp(self):
        self.cache = {}
        get = mock.patch('search.db_utils.safe_cache_get', side_effect=lambda k, d=None: self.cache.get(k, d))
        put = mock.patch('search.db_utils.safe_cache_set', side_effect=lambda k, v, t=None: self.cache.__setitem__(k, v))
        get.start(), put.start()
        self.addCleanup(mock.patch.stopall)

    def test_one_map_per_homonym_set_and_lexicon_links(self):
        with mock.patch.object(lib, 'etymology', return_value=self._found()) as e:
            out = lib.lexicon_etymology('H1254')
        e.assert_called_once_with(['1254'])
        first, last = out['entries']
        self.assertIsNone(first['map'])                         # the map sits under the last entry of the set
        self.assertEqual([r['cur'] for r in last['map']['rows']], [True, False, True])
        self.assertEqual(last['map']['q'], 'ברא')
        self.assertIn('href="/lexicon/hebrew/h4/"', first['etymology'])
        self.assertIsNone(first['match'])
        self.assertEqual(last['match'][0], 'matched by meaning')

    def test_cached_and_empty_answers(self):
        with mock.patch.object(lib, 'etymology', return_value=self._found()) as e:
            lib.lexicon_etymology('H1254')
            lib.lexicon_etymology('h1254')
        self.assertEqual(e.call_count, 1)
        with mock.patch.object(lib, 'etymology', return_value={'credit': None, 'words': {}}):
            self.assertIsNone(lib.lexicon_etymology('H3068'))
        self.assertEqual(self.cache[lib.LEXICON_CACHE_PREFIX + '3068'], {})
        self.assertIsNone(lib.lexicon_etymology('nothing'))

    def test_section_template(self):
        from django.template.loader import render_to_string
        with mock.patch.object(lib, 'etymology', return_value=self._found()):
            klein = lib.lexicon_etymology('H1254')
        html = render_to_string('_lexicon_klein.html', {'klein': klein})
        self.assertIn('id="etymology"', html)
        self.assertEqual(html.count('class="lex-klein-entry"'), 2)
        self.assertEqual(html.count('class="lex-klein-hmap"'), 1)
        self.assertIn('href="/lexicon/hebrew/h1254/"', html)
        self.assertIn('/homonyms/?q=%D7%91%D7%A8%D7%90', html)
        self.assertIn('Ernest Klein', html)

    def test_word_page_title_and_context(self):
        from lexicon import views as lex_views
        word = {'strong_number': 'H1254', 'lemma': 'בָּרָא', 'strongs_def': 'to create', 'kjv_def': '',
                'occurrence_count': 54, 'verse_occurrences': [], 'slug': 'h1254'}
        req = RequestFactory().get('/lexicon/hebrew/h1254/')
        for klein, title in (({'entries': [1]}, 'Meaning & Etymology'), (None, 'Hebrew Lexicon')):
            with mock.patch.object(lex_views, 'is_lexicon_excluded', return_value=False), \
                    mock.patch.object(lex_views, 'safe_cache_get', return_value=word), \
                    mock.patch.object(lex_views, '_all_dictionary_words', return_value=[word]), \
                    mock.patch.object(lex_views, 'lexicon_etymology', return_value=klein), \
                    mock.patch.object(lex_views, 'lexicon_buhl', return_value=None), \
                    mock.patch.object(lex_views, 'rbt_entry', return_value=None), \
                    mock.patch('search.qumran.word_uses', return_value=None), \
                    mock.patch('search.cognates.cognates', return_value=None), \
                    mock.patch.object(lex_views, 'render', return_value='ok') as r:
                lex_views.lexicon_word_detail(req, 'h1254')
            ctx = r.call_args.args[2]
            self.assertIs(ctx['klein'], klein)
            self.assertIn(title, ctx['meta_title'])
            self.assertIn('Klein' if klein else 'Gesenius Hebrew', ctx['meta_description'])


class BuhlHtmlTests(SimpleTestCase):
    def test_reference_chains_link_each_verse(self):
        html = lib.buhl_html('belt Exod 28:4, 39; 29:9; Judg 14:8; 2 Kgs 9:18, cf. Sir 14:4')
        self.assertIn('<a class="lib-ref" href="/exodus/28/4/">Exod 28:4</a>', html)
        self.assertIn('<a class="lib-ref" href="/exodus/28/39/">39</a>', html)
        self.assertIn('<a class="lib-ref" href="/exodus/29/9/">29:9</a>', html)
        self.assertIn('href="/2-kings/9/18/">2 Kgs 9:18</a>', html)      # not verse 2 of Judges 14
        self.assertNotIn('Sir 14:4</a>', html)                           # not in the reader

    def test_scripts_marked_and_text_escaped(self):
        html = lib.buhl_html('אַבְנֵט <b>x</b> Syriac ܒܘܥܒ̈ܥܐ, Greek Ὀζίας\nnext line', link_refs=False)
        self.assertIn('<span lang="he" dir="rtl">אַבְנֵט</span>', html)
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', html)
        self.assertIn('<span lang="syc" dir="rtl">ܒܘܥܒ̈ܥܐ</span>', html)  # the combining mark stays inside
        self.assertIn('<span lang="grc">Ὀζίας</span>', html)
        self.assertIn('<br>next line', html)

    def test_gloss(self):
        self.assertEqual(lib.buhl_gloss('אַבְנֵט (cf. Exod 28:39) masculine — belt of the priests Exod 28:4.'),
                         'belt of the priests')
        self.assertEqual(lib.buhl_gloss('no dash here'), '')


class LexiconBuhlTests(SimpleTestCase):
    def setUp(self):
        self.cache = {}
        mock.patch('search.db_utils.safe_cache_get', side_effect=lambda k, d=None: self.cache.get(k, d)).start()
        mock.patch('search.db_utils.safe_cache_set', side_effect=lambda k, v, t=None: self.cache.__setitem__(k, v)).start()
        self.addCleanup(mock.patch.stopall)

    def test_entries_ordered_with_pages(self):
        pages = '[{"image": "n30", "printed": "7", "scan": "https://archive.org/x"}]'
        rows = [('H1254', 'בָּרָא', 3, '<p>III</p>', '<p>DE</p>', pages, 'root+gloss', 'n0123-002'),
                ('H1254', 'בָּרָא', 1, '<p>I</p>', '', pages, 'root', 'n0123-001'),
                ('H1254', 'בְּרִיא', None, '<p>x</p>', '', pages, 'inside', 'n0124-001')]
        with mock.patch.object(lib, 'execute_query', side_effect=[rows, [('credit html',)]]) as q:
            out = lib.lexicon_buhl('H1254')
            lib.lexicon_buhl('h1254')                         # second call from the cache
        self.assertEqual(q.call_count, 2)
        self.assertEqual(q.call_args_list[0].args[1], (['H1254'], lib.BUHL))
        self.assertEqual([e['homonym'] for e in out['entries']], ['I', 'III', None])
        self.assertEqual(out['entries'][0]['pages'], [{'printed': '7', 'scan': 'https://archive.org/x',
                                                        'href': '/library/gesenius-buhl/7/#n0123-001'}])
        self.assertIn('inside', out['entries'][2]['note'])
        self.assertEqual(out['credit'], 'credit html')

    def test_missing_tables_and_no_entries(self):
        with mock.patch.object(lib, 'execute_query', side_effect=Exception('no library schema')):
            self.assertIsNone(lib.lexicon_buhl('H1'))
        with mock.patch.object(lib, 'execute_query', return_value=[]):
            self.assertIsNone(lib.lexicon_buhl('H2'))
        self.assertEqual(self.cache[lib.BUHL_CACHE_PREFIX + 'H2'], {})

    def test_section_template(self):
        from django.template.loader import render_to_string
        buhl = {'credit': 'Wilhelm Gesenius', 'entries': [
            {'headword': 'אָח', 'homonym': 'I', 'body': 'x' * 3000, 'original': 'Bruder', 'note': None,
             'pages': [{'printed': '22', 'scan': 'https://archive.org/details/b/page/n45/mode/1up',
                        'href': '/library/gesenius-buhl/22/#n0045-003'}]}]}
        html = render_to_string('_lexicon_buhl.html', {'buhl': buhl})
        self.assertIn('id="gesenius-buhl"', html)
        self.assertIn('href="/library/gesenius-buhl/22/#n0045-003"', html)
        self.assertIn('href="/library/gesenius-buhl/">Read Gesenius–Buhl page by page', html)
        self.assertIn('is-long', html)
        self.assertIn('Buhl’s German', html)
        self.assertIn('Wilhelm Gesenius', html)


class ReaderVerseTests(SimpleTestCase):
    """Hebrew-numbered references (Gesenius-Buhl) -> the reader's numbering."""

    def test_reader_follows_hebrew_except_four_places(self):
        self.assertEqual(lib.reader_verse('Hosea', 12, 11), (12, 11))      # reader = Hebrew here
        self.assertEqual(lib.reader_verse('Exodus', 21, 37), (22, 1))
        self.assertEqual(lib.reader_verse('Exodus', 22, 1), (22, 2))
        self.assertEqual(lib.reader_verse('Isaiah', 8, 23), (9, 1))
        self.assertEqual(lib.reader_verse('Isaiah', 9, 5), (9, 6))
        self.assertEqual(lib.reader_verse('Joel', 3, 1), (2, 28))
        self.assertEqual(lib.reader_verse('Joel', 4, 21), (3, 21))
        self.assertEqual(lib.reader_verse('Malachi', 3, 19), (4, 1))
        self.assertEqual(lib.reader_verse('Malachi', 3, 18), (3, 18))

    def test_buhl_chronicles_12(self):
        self.assertEqual(lib.buhl_reader_verse('1 Chronicles', 12, 4), (12, 4))
        self.assertEqual(lib.buhl_reader_verse('1 Chronicles', 12, 5), (12, 6))
        self.assertIn('href="/isaiah/9/6/"', lib.buhl_html('Isa 9:5'))
        self.assertIn('href="/joel/2/28/"', lib.buhl_html('Joel 3:1'))



class BuhlEditionTests(TestCase):
    """The page-by-page edition: /library/gesenius-buhl/ and /library/gesenius-buhl/<label>/."""
    PAGES = [{'seq': 1, 'label': 'v', 'section': 'preface', 'first': 'Vorwort', 'last': '', 'head': ''},
             {'seq': 2, 'label': '1', 'section': 'hebrew', 'first': 'א', 'last': 'אָב', 'head': 'א'},
             {'seq': 3, 'label': '2', 'section': 'hebrew', 'first': 'אֵב', 'last': 'אבד', 'head': 'אב'}]

    def chunk(self, entry, en, continued=False, strongs=(), frm=''):
        return {'id': entry, 'entry': entry, 'headword': 'אָב', 'homonym': None, 'continued': continued,
                'from': frm, 'section': 'hebrew', 'en': en, 'de': en.upper(), 'strongs': list(strongs)}

    def page(self, label='1'):
        pos = [p['label'] for p in self.PAGES].index(label)
        return {**self.PAGES[pos], 'image': 24, 'scan': 'https://archive.org/details/x/page/n24/mode/1up',
                'scan_image': lib.buhl_scan_image(24), 'section_name': 'Hebrew dictionary',
                'chunks': [self.chunk('n0023-009', 'rest of an entry', True, frm='/library/gesenius-buhl/v/#n0023-009'),
                           self.chunk('n0024-004', 'father <a class="lib-ref" href="/genesis/2/24/">Gen 2:24</a>',
                                      strongs=[{'n': 1, 'g': 'father'}]),
                           self.chunk('n0024-004', 'second sense')],
                'uncertain': ['The stress mark is unclear.'],
                'prev': self.PAGES[pos - 1] if pos else None,
                'next': self.PAGES[pos + 1] if pos + 1 < len(self.PAGES) else None, 'number': pos + 1, 'total': 3}

    def test_alphabetical_run_drops_misplaced_words(self):
        seq = list('אאבהבגגדה')
        self.assertEqual([seq[i] for i in lib._alphabetical_run(seq)], list('אאבבגגדה'))
        self.assertEqual(lib._alphabetical_run([]), [])

    def test_blocks_group_an_entry_with_unique_ids(self):
        blocks = lib.buhl_blocks(self.page()['chunks'])
        self.assertEqual([b['id'] for b in blocks], ['n0023-009-c', 'n0024-004'])
        self.assertEqual(blocks[0]['from_label'], 'v')
        self.assertEqual(len(blocks[1]['paras']), 2)
        self.assertEqual(blocks[1]['strongs'], [{'n': 1, 'g': 'father'}])
        again = lib.buhl_blocks([self.chunk('n1', 'a'), self.chunk('n2', 'b'), self.chunk('n1', 'c')])
        self.assertEqual([b['id'] for b in again], ['n1', 'n2', 'n1-2'])

    def test_page_renders(self):
        with mock.patch.object(lib, 'buhl_page', return_value=self.page()):
            r = self.client.get('/library/gesenius-buhl/1/')
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        self.assertIn('public', r['Cache-Control'])
        self.assertIn('<title>Gesenius-Buhl p. 1: א – אָב (in English)</title>', html)
        self.assertIn('page 1 of the Hebrew dictionary, in English beside Buhl’s German: אָב (father).', html)
        self.assertIn('<h1>Gesenius–Buhl, page 1 ', html)
        self.assertIn('<h2 class="gb-hw" lang="he" dir="rtl">אָב</h2>', html)
        self.assertIn(f'<meta property="og:image" content="{lib.buhl_scan_image(24)}">', html)
        self.assertIn('id="n0024-004"', html)
        self.assertEqual(html.count('id="n0024-004"'), 1)
        self.assertIn('href="/lexicon/hebrew/h1/"', html)
        self.assertIn('href="/genesis/2/24/"', html)
        self.assertIn('continued from p. v', html)
        self.assertIn('rel="prev" href="/library/gesenius-buhl/v/"', html)
        self.assertIn('rel="next" href="/library/gesenius-buhl/2/"', html)
        self.assertIn(lib.buhl_scan_image(24), html)
        self.assertIn('The stress mark is unclear.', html)
        self.assertIn('"@type": "BreadcrumbList"', html)
        self.assertNotIn('noindex', html)

    def test_unknown_page_is_404_and_capitals_redirect(self):
        with mock.patch.object(lib, 'buhl_page', return_value=None):
            self.assertEqual(self.client.get('/library/gesenius-buhl/1014/').status_code, 404)
        r = self.client.get('/library/gesenius-buhl/XIII/')
        self.assertEqual((r.status_code, r['Location']), (301, '/library/gesenius-buhl/xiii/'))
        self.assertEqual(self.client.get('/library/gesenius-buhl/abc/').status_code, 404)

    def test_index_lists_pages_letters_and_searches(self):
        letters = [('Hebrew dictionary', [('א', '1', 'n0024-001'), ('ב', '2', 'n0025-001')])]
        found = [{'headword': 'אָב', 'homonym': None, 'gloss': 'father', 'label': '1', 'anchor': 'n0024-004',
                  'section': 'Hebrew dictionary'}]
        with mock.patch.object(lib, 'buhl_page_list', return_value=self.PAGES), \
                mock.patch.object(lib, 'buhl_letters', return_value=letters), \
                mock.patch.object(lib, 'buhl_stats', return_value={'entries': 10238, 'linked_numbers': 7647}), \
                mock.patch.object(lib, 'buhl_search', return_value=found) as search:
            html = self.client.get('/library/gesenius-buhl/').content.decode()
            self.assertIn('href="/library/gesenius-buhl/2/"', html)
            self.assertIn('href="/library/gesenius-buhl/2/#n0025-001"', html)
            self.assertIn('10,238', html)
            self.assertNotIn('noindex', html)
            search.assert_not_called()
            html = self.client.get('/library/gesenius-buhl/?q=father').content.decode()
            self.assertIn('href="/library/gesenius-buhl/1/#n0024-004"', html)
            self.assertIn('noindex, follow', html)
            r = self.client.get('/library/gesenius-buhl/?p=2')
            self.assertEqual((r.status_code, r['Location']), (302, '/library/gesenius-buhl/2/'))
            self.assertIn('there is no page “99”', self.client.get('/library/gesenius-buhl/?p=99').content.decode())

    def test_index_without_data_is_404(self):
        with mock.patch.object(lib, 'buhl_page_list', return_value=[]):
            self.assertEqual(self.client.get('/library/gesenius-buhl/').status_code, 404)

    def test_search_queries(self):
        with mock.patch('search.db_utils.safe_cache_get', return_value=None), \
                mock.patch('search.db_utils.safe_cache_set'), \
                mock.patch.object(lib, 'execute_query', return_value=[('שָׁלוֹם', None, 'peace', '830', 'n0853-001', 'hebrew')]) as q:
            self.assertEqual(lib.buhl_search('H7965')[0]['label'], '830')
            self.assertEqual(q.call_args.args[1][1], 'H7965')
            lib.buhl_search('peace')
            self.assertIn('body_html ILIKE', q.call_args.args[0])
            lib.buhl_search('שָׁלוֹם')
            self.assertIn('cons_key LIKE', q.call_args.args[0])
            self.assertEqual(q.call_args.args[1][1], 'שלום%')
        self.assertEqual(lib.buhl_search('  '), [])

    def test_sitemap_lists_every_page(self):
        from search.sitemaps import LibraryBuhlSitemap
        with mock.patch.object(lib, 'buhl_page_list', return_value=self.PAGES):
            sm = LibraryBuhlSitemap()
            self.assertEqual([sm.location(i) for i in sm.items()],
                             ['/library/gesenius-buhl/', '/library/gesenius-buhl/v/', '/library/gesenius-buhl/1/',
                              '/library/gesenius-buhl/2/'])
        with mock.patch.object(lib, 'buhl_page_list', return_value=[]):
            self.assertEqual(LibraryBuhlSitemap().items(), [])


class SeoHeadingTests(SimpleTestCase):
    def test_lexicon_word_page_has_one_h1(self):
        from django.template.loader import get_template
        source = get_template('lexicon_word.html').template.source
        self.assertEqual(source.count('<h1'), 1)
        self.assertIn('<h1 class="lex-headword">', source)

    def test_plain_headwords_for_titles(self):
        from search.views.library_views import _plain
        self.assertEqual(_plain('נַ֫חַת*'), 'נַחַת')


class LexiconRebuildTests(TestCase):
    """The rebuilt lexicon: index rows carry the library, search ranks sensibly, word pages link out."""
    WORDS = [
        {'strong_number': 'H215', 'slug': 'h215', 'lemma': 'אור', 'xlit': 'ʼôwr', 'strongs_def': 'to be (causative, make) luminous'},
        {'strong_number': 'H216', 'slug': 'h216', 'lemma': 'אור', 'xlit': 'ʼôwr', 'strongs_def': 'illumination or (concrete) luminary'},
        {'strong_number': 'H7136', 'slug': 'h7136', 'lemma': 'קרה', 'xlit': 'qârâh', 'strongs_def': 'to light upon (chiefly by accident)'},
        {'strong_number': 'H7965', 'slug': 'h7965', 'lemma': 'שלום', 'xlit': 'shâlôwm', 'strongs_def': 'safe, i.e. well, happy; welfare, peace'},
    ]
    FOUND = {'H216': {'buhl': {'label': '18', 'anchor': 'n0041-002', 'gloss': 'light'}, 'klein': True},
             'H7965': {'buhl': {'label': '830', 'anchor': 'n0853-012', 'gloss': 'being whole, well-being'}}}

    def setUp(self):
        from lexicon import views as lex_views
        self.v = lex_views
        for name, value in (('_all_dictionary_words', self.WORDS), ('lexicon_library_map', self.FOUND)):
            p = mock.patch.object(lex_views, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_search_numbers_hebrew_transliteration_english(self):
        with mock.patch('search.word_occurrences.strongs_counts', return_value={'216': 120, '7136': 27}):
            self.assertEqual([w['strong_number'] for w in self.v._search_words('H7965')], ['H7965'])
            self.assertEqual([w['strong_number'] for w in self.v._search_words('7965')], ['H7965'])
            self.assertEqual(self.v._search_words('שָׁלוֹם')[0]['strong_number'], 'H7965')
            self.assertEqual(self.v._search_words('shalom')[0]['strong_number'], 'H7965')
            # Buhl's gloss "light" beats a definition that only uses the word later
            self.assertEqual(self.v._search_words('light')[0]['strong_number'], 'H216')

    def test_search_json_carries_the_library(self):
        with mock.patch('search.word_occurrences.strongs_counts', return_value={}):
            r = self.client.get('/lexicon/hebrew/search/', {'term': 'H216'}).json()['results'][0]
        self.assertEqual(r['buhl']['label'], '18')
        self.assertTrue(r['klein'])

    def test_index_rows_link_to_gesenius_buhl(self):
        with mock.patch.object(self.v, 'buhl_stats', return_value={'entries': 10238}):
            html = self.client.get('/lexicon/hebrew/').content.decode()
            self.assertIn('href="/library/gesenius-buhl/18/#n0041-002"', html)
            self.assertIn('Buhl: light', html)
            self.assertIn('<h1>Hebrew Lexicon</h1>', html)
            html = self.client.get('/lexicon/hebrew/', {'letter': 'ש'}).content.decode()
            self.assertIn('Words beginning with Shin', html)
            self.assertIn('<link rel="canonical" href="http://testserver/lexicon/hebrew/?letter=%D7%A9">', html)
            self.assertNotIn('href="/lexicon/hebrew/h216/"', html)

    def test_word_page_neighbours_links_and_https_scans(self):
        word = {'strong_number': 'H216', 'slug': 'h216', 'lemma': 'אור', 'xlit': 'ʼôwr', 'pron': 'ore',
                'strongs_def': 'illumination', 'kjv_def': '', 'derivation': 'from H215;', 'description_html': '',
                'occurrence_count': 2, 'bdb_html': '', 'gesenius_entries': [], 'related_words': [],
                'biblehub_url': 'https://example.org', 'verse_occurrences': [
                    {'ref': 'Gen.1.3-08', 'eng': 'light'}, {'ref': 'Gen.1.4-05', 'eng': 'light'}],
                'fuerst_entries': [{'hebrew_word': 'אוֹר', 'hebrew_consonantal': 'אור', 'part_of_speech': '', 'root': '',
                                    'definition_html': 'light', 'scan_label': 'Page 40',
                                    'scan_url': '/lexicon/fuerst/x.jpg', 'scan_img_url': 'http://www.realbible.tech/x.jpg'}]}
        with mock.patch.object(self.v, 'get_lexicon_word_data', return_value=word), \
                mock.patch.object(self.v, 'safe_cache_get', return_value=None), \
                mock.patch.object(self.v, 'safe_cache_set'), \
                mock.patch.object(self.v, 'lexicon_etymology', return_value=None), \
                mock.patch.object(self.v, 'lexicon_buhl', return_value=None), \
                mock.patch.object(self.v, 'rbt_entry', return_value=None):
            html = self.client.get('/lexicon/hebrew/h216/').content.decode()
        self.assertIn('rel="prev" href="/lexicon/hebrew/h215/"', html)
        self.assertIn('rel="next" href="/lexicon/hebrew/h7136/"', html)
        self.assertIn('from <a href="/lexicon/hebrew/h215/">H215</a>;', html)
        self.assertIn('src="https://www.realbible.tech/x.jpg"', html)
        self.assertIn('href="/word/hebrew/216/"', html)
        self.assertIn('<b>Genesis</b>', html)
        self.assertIn('light <b>2</b>', html)
        self.assertEqual(html.count('<h1'), 1)
