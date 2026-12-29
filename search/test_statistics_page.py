from datetime import date
from unittest.mock import patch

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from search import statistics_page
from search.statistics_page import BULK_PER_MINUTE, monthly_work, percent, summarize_chapters, top_verses

ROWS = [
    ('OT', 'Gen', 1, 31, 31, 0, None), ('OT', 'Gen', 6, 22, 0, 22, list(range(1, 23))), ('OT', 'Jol', 1, 20, 10, 5, list(range(11, 21))),
    ('OT', 'Jol', 2, 27, 1, 0, list(range(2, 28))), ('OT', 'Jol', 4, 21, 0, 0, list(range(1, 22))), ('NT', 'Mar', 5, 43, 42, 0, [21]),
    ('NT', '2Jo', 1, 13, 13, 0, None),
]


class ProgressTests(SimpleTestCase):
    def test_books_testaments_and_shades(self):
        data = summarize_chapters(ROWS)
        self.assertEqual([t['key'] for t in data['testaments']], ['OT', 'NT'])
        joel = data['testaments'][0]['books'][1]
        self.assertEqual((joel['name'], joel['done'], joel['total'], joel['percent']), ('Joel', 11, 68, 16))
        self.assertEqual([c['shade'] for c in joel['chapters']], [3, 2, 0])
        self.assertEqual([c['shade'] for c in data['testaments'][0]['books'][0]['chapters']], [5, 1])  # the literal is not a translation
        mark = data['testaments'][1]['books'][0]['chapters'][0]
        self.assertEqual((mark['shade'], mark['missing']), (4, '21'))
        self.assertEqual(joel['chapters'][1]['url'], '/joel/2/')
        self.assertEqual((data['done'], data['total'], data['percent']), (97, 177, 54.8))
        self.assertEqual((data['chapters_done'], data['chapters_total'], data['books_done']), (2, 7, 1))

    def test_every_book_has_a_page(self):
        codes = ('Gen Exo Lev Num Deu Jos Jdg Rut 1Sa 2Sa 1Ki 2Ki 1Ch 2Ch Ezr Neh Est Job Psa Pro Ecc Sng Isa Jer Lam Eze '
                 'Dan Hos Jol Amo Oba Jon Mic Nam Hab Zep Hag Zec Mal Mat Mar Luk Joh Act Rom 1Co 2Co Gal Eph Php Col 1Th '
                 '2Th 1Ti 2Ti Tit Phm Heb Jam 1Pe 2Pe 1Jo 2Jo 3Jo Jud Rev').split()
        books = summarize_chapters([('OT', c, 1, 1, 0, 0, None) for c in codes])['testaments'][0]['books']
        self.assertEqual(len({b['slug'] for b in books}), 66)
        self.assertEqual([b['code'] for b in books if not b['slug']], [])

    def test_percent_never_rounds_to_finished_or_nothing(self):
        self.assertEqual([percent(0, 9), percent(1, 900), percent(1068, 1071), percent(9, 9), percent(0, 0)], [0, 1, 99, 100, 0])


class WorkTests(SimpleTestCase):
    def test_months_without_work_are_shown(self):
        data = monthly_work([('2025-11', 90, None, 12), ('2026-01', 10, 380, 6)], date(2026, 1, 20))
        self.assertEqual([(m['date'].month, m['single'], m['bulk'], m['hours'], m['current']) for m in data['months']],
                         [(11, 90, 0, 2, False), (12, 0, 0, 0, False), (1, 10, 380, 1, True)])
        self.assertEqual(data['saves_grid'][-1], {'value': 400, 'at': 100.0})
        self.assertTrue(all(m['single_h'] + m['bulk_h'] <= 100 for m in data['months']))
        self.assertIsNone(monthly_work([], date(2026, 1, 1)))

    def test_footnotes_count_with_their_verse(self):
        verses = top_verses([('Genesis 1:1', 6), ('John 1:1', 5), ('Genesis 1:1 - 4', 2), ('Gen.1.1', 2), ('1-1-1', 90), (None, 3)])
        self.assertEqual([(v['reference'], v['saves'], v['width']) for v in verses], [('Genesis 1:1', 10, 100.0), ('John 1:1', 5, 50.0)])


class PageTests(SimpleTestCase):
    def render(self, **context):
        return render_to_string('statistics.html', {'bulk_per_minute': BULK_PER_MINUTE, **context})

    def test_page(self):
        html = self.render(progress=summarize_chapters(ROWS), footnotes=(1657, 800), footnote_total=2457,
                           work={'by_month': monthly_work([('2025-12', 90, 380, 12)], date(2026, 1, 2)),
                                 'verses': top_verses([('Genesis 1:1', 6)])})
        self.assertIn('97 of 177 verses', html)
        self.assertIn('aria-label="Joel 1, 10 of 20 verses"', html)
        self.assertIn('aria-label="Mark 5, 42 of 43 verses, not yet verse 21"', html)
        self.assertIn('December 2025: 90 one at a time, 380 in runs', html)
        self.assertNotIn('chart.min.js', html)

    def test_page_without_data(self):
        html = self.render(progress=None, work=None, rhythm=None, footnotes=None)
        self.assertIn('Translation Statistics', html)
        self.assertNotIn('id="sta-map"', html)


class ApiTests(SimpleTestCase):
    def test_progress_is_cached_only_when_every_table_answered(self):
        with patch.object(statistics_page, 'cache') as cache, patch.object(statistics_page, 'execute_query') as query:
            cache.get.return_value = None
            query.side_effect = [[('OT', 'Gen', 1, 31, 31, 0, None)], [], [('NT', 'Joh', 1, 51, 51, 0, None)]]
            self.assertEqual(statistics_page.progress()['done'], 82)
            cache.set.assert_not_called()
