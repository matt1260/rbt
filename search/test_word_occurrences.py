"""The interlinears' occurrence bar and the public word pages (search/word_occurrences.py)."""
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from search import word_occurrences as occ
from search.views import word_views

COUNTS = {'3588': 20035, '2424': 917, '689': 2, '9999': 1}


@mock.patch.object(occ, 'strongs_counts', return_value=COUNTS)
class OccurrenceBarTests(SimpleTestCase):
    def test_log_scale(self, _counts):
        self.assertEqual(occ.occurrence_bar('3588'), (20035, 100))
        count, width = occ.occurrence_bar('2424')
        self.assertEqual(count, 917)
        self.assertTrue(60 < width < 75)
        self.assertEqual(occ.occurrence_bar('689')[1], 11)     # rare words still show
        self.assertEqual(occ.occurrence_bar('9999')[1], 7)
        self.assertIsNone(occ.occurrence_bar('5624'))

    def test_link(self, _counts):
        html = occ.occurrence_link('2424')
        self.assertIn('href="/word/greek/2424/"', html)
        self.assertIn('917 occurrences in the New Testament', html)
        self.assertIn('<span class="nt-occ-n">917</span>', html)
        self.assertIn('1 occurrence in', occ.occurrence_link('9999'))
        self.assertIn('20,035', occ.occurrence_link('03588'))
        self.assertEqual(occ.occurrence_link('5624'), '')

    def test_hebrew(self, _counts):
        html = occ.occurrence_link('H02424', 'hebrew')
        self.assertIn('href="/word/hebrew/2424/"', html)
        self.assertIn('in the Hebrew Scriptures', html)
        self.assertEqual(occ.occurrence_link('H9003', 'hebrew'), '')      # ב has no page
        self.assertEqual(occ.main_strongs(['H9003', 'H7225', 'H9016']), 'H7225')
        self.assertEqual(occ.main_strongs(['H9002']), '')


class VerseTextTests(SimpleTestCase):
    def test_keeps_the_verse_text_only(self):
        html = ('<h5><span class="hebrew-header">קדושׁ אני</span> - heading</h5>since is written, '
                '<span style="color: blue;">holy ones</span><a class="sdfootnoteanc" href="?footnote=1">'
                '<sup>1</sup></a> <div class="sun-icon">now</div> <strong>the Logos</strong>'
                '<div class="tooltip-container"><img src="x.jpg"><i class="fas fa-hand-pointer"></i>'
                '<div class="tooltip">caption</div></div>')
        self.assertEqual(occ.verse_text_html(html),
                         'since is written, <span style="color: blue">holy ones</span> now '
                         '<strong>the Logos</strong>')

    def test_drops_other_styles_and_attributes(self):
        self.assertEqual(occ.verse_text_html('<span style="font-size: 40px" onclick="x()">a</span>'),
                         '<span>a</span>')
        self.assertEqual(occ.verse_text_html(None), '')


class StrongsVersesTests(SimpleTestCase):
    @mock.patch.object(occ, 'safe_cache_set')
    @mock.patch.object(occ, 'cache')
    @mock.patch.object(occ, 'connection')
    def test_groups_words_by_verse(self, connection, cache, cache_set):
        cache.get.return_value = None
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [
            ('Mat.1.1-03', 'Ἰησοῦ', 'of\xa0Jesus'),
            ('Mat.1.16-12', 'Ἰησοῦς', 'Jesus'),
            ('Mat.1.16-20', '‹Ἰησοῦς›', 'Jesus'),
        ]
        verses = occ.strongs_verses('2424')
        self.assertEqual([(v['ref'], v['forms'], v['glosses'], v['count']) for v in verses], [
            ('Mat.1.1', ['Ἰησοῦ'], ['of Jesus'], 1),
            ('Mat.1.16', ['Ἰησοῦς'], ['Jesus'], 2),
        ])
        self.assertEqual(cursor.execute.call_args.args[1], ['2424'])
        cache_set.assert_called_once()
        self.assertEqual(occ.form_summary(verses), [('Ἰησοῦ', 1), ('Ἰησοῦς', 1)])

    @mock.patch.object(occ, 'safe_cache_set')
    @mock.patch.object(occ, 'cache')
    @mock.patch.object(occ, 'connection')
    def test_hebrew_word_with_prefixes(self, connection, cache, cache_set):
        cache.get.return_value = None
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [
            ('Gen.1.1-01', 'בְּרֵאשׁית', 'in the head/summit', 'H9003=ב=in/H7225=רֵאשִׁית=first'),
            ('Jer.26.1-02', 'בְּרֵאשִׁית', 'in the head', 'H9003=ב=in/H7225=רֵאשִׁית=first'),
        ]
        verses = occ.strongs_verses('H7225', 'hebrew')
        self.assertEqual([(v['ref'], v['forms'], v['count']) for v in verses],
                         [('Gen.1.1', ['בְּרֵאשׁית'], 1), ('Jer.26.1', ['בְּרֵאשִׁית'], 1)])
        self.assertEqual(cursor.execute.call_args.args[1], [r'H0*7225[a-z]?='])
        self.assertEqual(occ.strongs_verses('H9003', 'hebrew'), [])


class WordPageTests(SimpleTestCase):
    VERSES = [{'ref': f'Mat.1.{n}', 'book': 'Mat', 'chapter': 1, 'verse': n, 'forms': ['Ἰησοῦ'],
               'glosses': ['of Jesus'], 'count': 1} for n in range(1, 61)]

    def get(self, path, verses):
        request = RequestFactory().get(path)
        request.user = mock.Mock(is_authenticated=False, is_staff=False)
        with mock.patch.object(word_views, 'strongs_verses', return_value=verses), \
                mock.patch.object(word_views, '_greek_texts',
                                  return_value={('Mat', 1, 1): ('<h5>Qxheading</h5>A roll', '')}):
            return word_views.greek_word_occurrences(request, 2424)

    def test_lists_a_page_of_verses(self):
        html = self.get('/word/greek/2424/', self.VERSES).content.decode()
        self.assertIn("Strong's G2424", html)
        self.assertIn('60 occurrences in 60 verses of the New Testament', html)
        self.assertIn('Matthew 1:1', html)
        self.assertIn('Matthew 1:50', html)
        self.assertNotIn('Matthew 1:51<', html)
        self.assertIn('A roll', html)
        self.assertNotIn('Qxheading', html)
        self.assertIn('Not yet translated', html)
        self.assertIn('?page=2', html)
        self.assertNotIn('Edit these verses', html)

    def test_second_page(self):
        html = self.get('/word/greek/2424/?page=2', self.VERSES).content.decode()
        self.assertIn('Matthew 1:51', html)
        self.assertIn('Verses 51–60 of 60', html)

    def test_unknown_number(self):
        from django.http import Http404
        with self.assertRaises(Http404):
            self.get('/word/greek/99999/', [])


class HebrewWordPageTests(SimpleTestCase):
    def test_paraphrase_or_literal(self):
        verses = [{'ref': 'Psa.1.1', 'book': 'Psa', 'chapter': 1, 'verse': 1, 'forms': ['אַשְׁרֵי'],
                   'glosses': ['Happy'], 'count': 1},
                  {'ref': 'Joe.2.1', 'book': 'Joe', 'chapter': 2, 'verse': 1, 'forms': ['אַשְׁרֵי'],
                   'glosses': ['Happy'], 'count': 1}]
        request = RequestFactory().get('/word/hebrew/835/')
        request.user = mock.Mock(is_authenticated=False, is_staff=False)
        texts = {('Psa', 1, 1): ('<h5>Qxheading</h5>Happy the man', ''),
                 ('Joe', 2, 1): ('Blow a horn', 'literal')}
        with mock.patch.object(word_views, 'strongs_verses', return_value=verses), \
                mock.patch.object(word_views, '_hebrew_texts', return_value=texts), \
                mock.patch.object(word_views, '_hebrew_entry',
                                  return_value=('אֶשֶׁר', 'esher', 'happiness')):
            html = word_views.hebrew_word_occurrences(request, 835).content.decode()
        self.assertIn("Strong's H835", html)
        self.assertIn('<i>esher</i> — happiness', html)
        self.assertIn('2 occurrences in 2 verses of the Hebrew Scriptures', html)
        self.assertIn('Psalms 1:1', html)
        self.assertIn('Joel 2:1', html)                      # 'Joe' is Joel
        self.assertIn('/lexicon/hebrew/h835/', html)
        self.assertIn('<span class="gw-kind">Literal</span> Blow a horn', html)
        self.assertNotIn('Qxheading', html)


class ForgetGlossesTests(SimpleTestCase):
    """A saved gloss must show in the rendering counts at once."""

    def cleared(self, call, rows=()):
        cursor = mock.MagicMock()
        cursor.__enter__.return_value.fetchall.return_value = list(rows)
        with mock.patch('search.db_utils.safe_cache_delete') as delete, \
                mock.patch.object(occ, 'connection', mock.Mock(cursor=lambda: cursor)):
            call()
        return {c.args[0] for c in delete.call_args_list}

    def test_greek(self):
        from lexicon import greek
        from search.greek_lexicon import CACHE_PREFIX
        self.assertEqual(self.cleared(lambda: occ.forget_glosses(['G04998'])), {
            'greek_strongs_verses_v1_4998', 'greek_renderings_v1_4998', CACHE_PREFIX + '4998',
            greek.RENDERINGS_KEY, greek.CACHE_KEY})
        self.assertEqual(self.cleared(lambda: occ.forget_glosses(['', None])), set())

    def test_hebrew_words_by_their_form(self):
        keys = self.cleared(lambda: occ.forget_hebrew_glosses('combined_heb', 'בראשית'),
                            [('H9003=ב=in/H7225=רֵאשִׁית=first',), (None,)])        # ב has no counts of its own
        self.assertEqual(keys, {'hebrew_strongs_verses_v1_7225', 'hebrew_renderings_v1_7225', 'lexicon_word_v1_h7225'})
        keys = self.cleared(lambda: occ.forget_hebrew_glosses('id', 7), [('H9003=ב=in/H1254a=בָּרָא=to create',)])
        self.assertEqual(keys, {'hebrew_strongs_verses_v1_1254', 'hebrew_renderings_v1_1254', 'lexicon_word_v1_h1254'})
        with self.assertRaises(ValueError):
            occ.forget_hebrew_glosses('eng', 'x')
