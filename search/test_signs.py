"""The signs catalogue (search/signs.py, search/views/signs_views.py)."""
import json
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from search import signs
from search.views import signs_views

VIDEO_VERSE = (
    '<h5>Heading</h5>If therefore <span style="color: blue;">Beloved One</span> is summoning.'
    '<div class="tooltip-container"><video autoplay muted loop playsinline><source '
    'src="https://www.realbible.tech/wp-content/uploads/2025/11/sonofdavid.mp4" type="video/mp4">'
    'Your browser does not support the video tag.</video><i class="touch-indicator fas fa-hand-pointer"></i>'
    '<div class="tooltip"><strong>"David"</strong><img src="https://www.realbible.tech/wp-content/uploads/'
    'arrow.png"><p onclick="x()">he is dusk<script>alert(1)</script></p></div></div>'
)
TWO_PICTURES = (
    'Sixth hour.<div class="tooltip-container"><div style="text-align: center;">'
    '<img src="https://www.realbible.tech/wp-content/uploads/2024/02/queenofseven.jpg"/> '
    '<img src="/wp-content/uploads/2026/04/sixthhour.jpg"/></div>'
    '<div class="tooltip">Dual Tablets of the Heart<br>more text</div></div>'
    '<img src="https://www.realbible.tech/wp-content/uploads/2026/03/apple.png" style="width: 50px">'
)
NO_CAPTION_TITLE = ('<div class="tooltip-container"><img src="https://www.realbible.tech/wp-content/uploads/'
                    '2024/03/stork-3363289__340.jpg"></div>')

ROWS = [
    ('Mat', 22, 45, VIDEO_VERSE),
    ('Joh', 4, 6, TWO_PICTURES),
    ('Gen', 1, 2, TWO_PICTURES.replace('sixthhour', 'other')),
    ('Jdg', 4, 18, NO_CAPTION_TITLE),
    ('Xyz', 1, 1, NO_CAPTION_TITLE),       # unknown book: left out
]


class ExtractTests(SimpleTestCase):
    def test_video_with_caption(self):
        [sign] = signs.extract_signs(VIDEO_VERSE)
        self.assertEqual(sign['url'], 'https://www.realbible.tech/wp-content/uploads/2025/11/sonofdavid.mp4')
        self.assertEqual(sign['kind'], 'video')
        self.assertEqual(sign['title'], 'David')
        caption = signs._caption_html(sign['caption'])
        self.assertIn('<strong>"David"</strong>', caption)
        self.assertNotIn('script', caption)
        self.assertNotIn('onclick', caption)

    def test_icons_in_the_caption_and_outside_containers_are_not_signs(self):
        found = signs.extract_signs(TWO_PICTURES)
        self.assertEqual([s['url'] for s in found], [
            'https://www.realbible.tech/wp-content/uploads/2024/02/queenofseven.jpg',
            'https://www.realbible.tech/wp-content/uploads/2026/04/sixthhour.jpg',   # made absolute
        ])
        self.assertEqual(found[0]['title'], 'Dual Tablets of the Heart')   # first line of the caption

    def test_title_from_file_name(self):
        [sign] = signs.extract_signs(NO_CAPTION_TITLE)
        self.assertEqual(sign['title'], 'stork')
        self.assertEqual(sign['snippet'], '')
        self.assertEqual(signs.extract_signs('plain verse'), [])

    def test_ids_ignore_scheme_and_query(self):
        self.assertEqual(signs.sign_id('https://www.realbible.tech/wp-content/uploads/a.jpg'),
                         signs.sign_id('http://www.realbible.tech/wp-content/uploads/a.jpg?x=1'))
        self.assertRegex(signs.sign_id('https://x/a.jpg'), signs.SIGN_ID)

    def test_kinds(self):
        self.assertEqual(signs.media_kind('https://x/a.MP4'), 'video')
        self.assertEqual(signs.media_kind('https://x/a.gif'), 'gif')
        self.assertEqual(signs.media_kind('https://x/a.png'), 'image')


@mock.patch.object(signs, '_verse_rows', return_value=ROWS)
class IndexTests(SimpleTestCase):
    def test_canon_order_and_shared_files(self, _rows):
        index = signs.build_index()
        files = [s['f'] for s in index['signs']]
        # Genesis first, then Judges, Matthew, John; queenofseven is in Genesis and John
        self.assertEqual(files, ['queenofseven.jpg', 'other.jpg', 'stork-3363289__340.jpg', 'sonofdavid.mp4',
                                 'sixthhour.jpg'])
        queen = index['signs'][0]
        genesis, john = signs.book_position('Gen'), signs.book_position('Joh')
        self.assertEqual(queen['r'], [[genesis, 1, 2], [john, 4, 6]])
        counts = {b['name']: b['n'] for b in index['books'] if b['n']}
        self.assertEqual(counts, {'Genesis': 2, 'Judges': 1, 'Matthew': 1, 'John': 1})
        self.assertEqual(len(index['books']), 66)

    def test_page_json_is_safe_in_a_script_tag(self, _rows):
        text = signs.page_json(signs.build_index())
        self.assertNotIn('<', text)
        self.assertNotIn('</script', text.lower())
        data = json.loads(text)
        self.assertEqual(len(data['signs']), 5)

    def test_every_book_maps_both_ways(self, _rows):
        from translate.translator import convert_book_name
        for position, book in enumerate(signs.books()):
            self.assertEqual(signs.book_position(convert_book_name(book['name'])), position, book['name'])
        self.assertEqual(signs.book_position('Joe'), signs.book_position('Jol'))


class ThumbBatchTests(SimpleTestCase):
    def test_marks_done_and_failed(self):
        store = {signs.FAILED_KEY: {'a1': 1}}
        todo = [{'id': 'a1', 'k': 'image', 'u': 'u1', 'f': 'a.jpg'},
                {'id': 'b2', 'k': 'video', 'u': 'u2', 'f': 'b.mp4'},
                {'id': 'c3', 'k': 'image', 'u': 'u3', 'f': 'c.jpg'}]
        made = {'u1': b'one', 'u2': None, 'u3': b'three'}
        with mock.patch.object(signs, 'missing_thumbs', return_value=todo), \
                mock.patch.object(signs, 'make_thumb', side_effect=lambda url, kind: made[url] or 1 / 0), \
                mock.patch.object(signs, 'safe_cache_get', side_effect=lambda k, d=None: store.get(k, d)), \
                mock.patch.object(signs, 'safe_cache_set', side_effect=lambda k, v, t=None: store.__setitem__(k, v)), \
                mock.patch.object(signs.cache, 'has_key', side_effect=lambda k: k in store):
            self.assertEqual(signs.make_missing_thumbs({'signs': todo}, workers=3), 2)
            # a thumbnail already in the cache is marked done, not made again
            store.pop(signs.DONE_KEY)
            with mock.patch.object(signs, '_try_make') as make:
                make.side_effect = lambda sign: (sign, None)
                signs.make_missing_thumbs({'signs': todo}, workers=1)
            self.assertEqual([c.args[0]['id'] for c in make.call_args_list], ['b2'])
        self.assertEqual(store[signs.THUMB_KEY.format(id='a1')], b'one')
        self.assertEqual(set(store[signs.DONE_KEY]), {'a1', 'c3'})
        self.assertEqual(set(store[signs.FAILED_KEY]), {'b2'})


class ViewTests(SimpleTestCase):
    def setUp(self):
        with mock.patch.object(signs, '_verse_rows', return_value=ROWS):
            index = signs.build_index()
        index['by_id'] = {s['id']: s for s in index['signs']}
        self.index = index
        self.factory = RequestFactory()
        patcher = mock.patch.object(signs, 'get_index', return_value=index)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_thumb_unknown_and_malformed(self):
        self.assertEqual(signs_views.sign_thumb(self.factory.get('/'), 'nothex').status_code, 404)
        with mock.patch.object(signs, 'cached_thumb', return_value=None):
            self.assertEqual(signs_views.sign_thumb(self.factory.get('/'), 'abcdefabcdef').status_code, 404)

    def test_thumb_cached(self):
        sid = self.index['signs'][0]['id']
        with mock.patch.object(signs, 'cached_thumb', return_value=b'jpeg'):
            response = signs_views.sign_thumb(self.factory.get('/'), sid)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertIn('max-age', response['Cache-Control'])

    def test_thumb_missing_starts_the_worker_and_never_blocks(self):
        sid = self.index['signs'][0]['id']
        with mock.patch.object(signs, 'cached_thumb', return_value=None), \
                mock.patch.object(signs, '_mark'), \
                mock.patch.object(signs, 'ensure_thumbs_async') as worker, \
                mock.patch.object(signs, 'make_thumb') as make:
            response = signs_views.sign_thumb(self.factory.get('/'), sid)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response['Cache-Control'], 'no-store')
        worker.assert_called_once()
        make.assert_not_called()

    def test_detail(self):
        sign = self.index['signs'][0]
        genesis, john = signs.book_position('Gen'), signs.book_position('Joh')
        verses = {(genesis, 1, 2): ROWS[2][3], (john, 4, 6): ROWS[1][3]}
        signs._details.clear()
        with mock.patch.object(signs, '_fetch_verses', return_value=verses) as fetch:
            response = signs_views.sign_detail(self.factory.get('/'), sign['id'])
            signs_views.sign_detail(self.factory.get('/'), sign['id'])
        fetch.assert_called_once()          # the second request is served from memory
        detail = json.loads(response.content)
        self.assertEqual([u['reference'] for u in detail['uses']], ['Genesis 1:2', 'John 4:6'])
        self.assertEqual(detail['uses'][1]['url'], '/john/4/6/')
        self.assertEqual(detail['uses'][1]['text'], 'Sixth hour.')
        self.assertIn('Dual Tablets of the Heart', detail['uses'][1]['captions'][0])

    def test_page(self):
        with mock.patch.object(signs_views, 'render') as render:
            signs_views.signs_page(self.factory.get('/signs/', {'s': self.index['signs'][3]['id']}))
        context = render.call_args[0][2]
        self.assertEqual(context['total'], 5)
        self.assertEqual(context['videos_shown'], '1')
        self.assertEqual(context['selected']['f'], 'sonofdavid.mp4')
        self.assertTrue(context['og_image'].endswith('.jpg'))
