"""The interlinear's occurrence bar and the public word page (search/greek_occurrences.py)."""
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from search import greek_occurrences as occ
from search.views import greek_word_views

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
    @mock.patch.object(occ, 'cache')
    @mock.patch.object(occ, 'connection')
    def test_groups_words_by_verse(self, connection, cache):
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
        cache.set.assert_called_once()
        self.assertEqual(occ.form_summary(verses), [('Ἰησοῦ', 1), ('Ἰησοῦς', 1)])


class WordPageTests(SimpleTestCase):
    VERSES = [{'ref': f'Mat.1.{n}', 'book': 'Mat', 'chapter': 1, 'verse': n, 'forms': ['Ἰησοῦ'],
               'glosses': ['of Jesus'], 'count': 1} for n in range(1, 61)]

    def get(self, path, verses):
        request = RequestFactory().get(path)
        request.user = mock.Mock(is_authenticated=False, is_staff=False)
        with mock.patch.object(greek_word_views, 'strongs_verses', return_value=verses), \
                mock.patch.object(greek_word_views, '_verse_texts',
                                  return_value={('Mat', 1, 1): '<h5>Qxheading</h5>A roll'}):
            return greek_word_views.greek_word_occurrences(request, 2424)

    def test_lists_a_page_of_verses(self):
        html = self.get('/word/greek/2424/', self.VERSES).content.decode()
        self.assertIn("Strong's G2424", html)
        self.assertIn('60 occurrences in 60 New Testament verses', html)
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
