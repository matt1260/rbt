"""/api/library/counts/, the figures of the Study Resources tiles (search/library_counts.py)."""
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from search import library_counts


def _broken():
    raise RuntimeError('no such table')


class LibraryCountsTests(SimpleTestCase):
    @mock.patch.object(library_counts, 'safe_cache_set')
    @mock.patch.object(library_counts, 'safe_cache_get', return_value=None)
    def test_a_resource_that_cannot_be_counted_is_left_out(self, _get, cache_set):
        each = [('klein', lambda: 31111), ('buhl', _broken), ('fuerst', lambda: 0)]
        with mock.patch.object(library_counts, '_each', return_value=each):
            self.assertEqual(library_counts.counts(), {'klein': 31111})
        self.assertEqual(cache_set.call_args.args[2], 300)   # asked again soon

    @mock.patch.object(library_counts, 'counts', return_value={'klein': 31111})
    def test_the_front_page_may_read_it(self, _counts):
        response = library_counts.library_counts(RequestFactory().get('/api/library/counts/'))
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')
        self.assertJSONEqual(response.content, {'status': 'ok', 'counts': {'klein': 31111}})
