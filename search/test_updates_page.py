import base64
from datetime import date, datetime

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from search.updates_page import (
    SLOTS_PER_DAY, day_start, group_updates, parse_month, reference_link, rhythm_from_slots, work_day,
)


def slot(*when):
    return int((datetime(*when) - datetime(1970, 1, 1)).total_seconds() // 600)


def marked(year):
    raw = base64.b64decode(year['bits'])
    return [divmod(i, SLOTS_PER_DAY) for i in range(len(raw) * 8) if raw[i // 8] & (128 >> (i % 8))]


class RhythmTests(SimpleTestCase):
    def test_marks_land_on_their_day_and_time(self):
        r = rhythm_from_slots([slot(2024, 1, 14, 4, 0), slot(2024, 1, 14, 17, 45), slot(2026, 12, 31, 23, 0)], date(2026, 12, 31))
        self.assertEqual([y['year'] for y in r['years']], [2024, 2025, 2026])
        self.assertEqual(marked(r['years'][0]), [(13, 0), (13, 82)])
        self.assertEqual(marked(r['years'][2]), [(364, 114)])
        self.assertEqual((r['days_worked'], r['years'][0]['worked'], r['years'][1]['worked']), (2, 1, 0))

    def test_work_after_midnight_belongs_to_the_day_before(self):
        r = rhythm_from_slots([slot(2025, 1, 1, 1, 30)], date(2025, 1, 2))
        self.assertEqual(r['first_day'], date(2024, 12, 31))
        self.assertEqual(work_day(datetime(2025, 1, 1, 1, 30)), date(2024, 12, 31))
        self.assertEqual(work_day(day_start(date(2025, 1, 1))), date(2025, 1, 1))

    def test_empty_log(self):
        self.assertIsNone(rhythm_from_slots([], date(2026, 1, 1)))


class PeriodTests(SimpleTestCase):
    def test_month_forms(self):
        january = date(2027, 1, 3)
        self.assertEqual(parse_month('12', january), date(2026, 12, 1))   # last December, not next
        self.assertEqual(parse_month('01', january), date(2027, 1, 1))
        self.assertEqual(parse_month('2025-07', january), date(2025, 7, 1))
        for bad in ('', None, '13', '0', 'December', '2025-13', '0000-01'):
            self.assertIsNone(parse_month(bad, january), bad)


class ListTests(SimpleTestCase):
    def test_links(self):
        self.assertIn('/1-peter/4/2', reference_link('1 Peter 4:2'))
        self.assertIn('/1-kings/18/12', reference_link('1Ki.18.12'))
        self.assertIn('/genesis/1/1', reference_link('Genesis 1:1'))
        for none in ('[]', '', None, '1-1-1', 'Gospel of Judas Codex 33', 'Gospel of Judas Codex 33:19'):
            self.assertIsNone(reference_link(none), none)

    def test_grouping(self):
        days = group_updates([
            (datetime(2026, 12, 1, 9), 'New Testament', 'John 1:1'),
            (datetime(2026, 12, 1, 9, 5), 'New Testament', 'John 1:1'),
            (datetime(2026, 12, 2, 1), 'New Testament Footnote', 'John 1:1 - 1-1-1'),
            (datetime(2026, 12, 2, 12), 'Hebrew Literal', '[]'),
        ])
        self.assertEqual([(d['date'].day, d['count']) for d in days], [(2, 1), (1, 3)])
        self.assertEqual(days[0]['groups'], [])
        self.assertEqual([(g['version'], [(i['reference'], i['times']) for i in g['shown']]) for g in days[1]['groups']],
                         [('New Testament Footnote', [('John 1:1', 1)]), ('New Testament', [('John 1:1', 2)])])

    def test_reference_is_escaped(self):
        html = render_to_string('updates_ref.html', {'r': {'reference': '<b>x</b>', 'times': 1, 'url': None}})
        self.assertNotIn('<b>x', html)
