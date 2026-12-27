"""Shared verse links: the sign chooser's data, the preview card and its address (search/share_card.py)."""
import io
from unittest import mock

from django.test import SimpleTestCase
from PIL import Image

from search import share_card, signs

DOVE = ('<div class="tooltip-container"><img src="http://www.realbible.tech/wp-content/uploads/2025/02/dove.jpg?w=5"/>'
        '<div class="tooltip"><b>Cooing truth</b> A long note.</div></div>')
WHEEL = ('<div class="tooltip-container"><video src="https://www.realbible.tech/wp-content/uploads/wheel.mp4"></video>'
         '<div class="tooltip">Wheel</div></div>')


def picture(size=(480, 300)):
    out = io.BytesIO()
    Image.new('RGB', size, (200, 30, 30)).save(out, 'JPEG')
    return out.getvalue()


class PlainTextTests(SimpleTestCase):
    def test_words_only(self):
        html = ('<h5>The key</h5><div>For my <span style="color:blue">God</span>\'s palate'
                '<sup><a class="sdfootnoteanc" href="?footnote=1">1</a></sup> , coos</div><div>truth!</div>' + DOVE)
        self.assertEqual(share_card.plain_verse_text(html), "For my God's palate, coos truth!")

    def test_empty(self):
        self.assertEqual(share_card.plain_verse_text(None), '')


class ShareSignsTests(SimpleTestCase):
    def test_each_sign_once_with_its_id(self):
        found = share_card.share_signs([DOVE, WHEEL, DOVE])
        self.assertEqual([(s['title'], s['kind']) for s in found], [('Cooing truth', 'image'), ('Wheel', 'video')])
        self.assertEqual(found[0]['id'], signs.sign_id('https://www.realbible.tech/wp-content/uploads/2025/02/dove.jpg'))
        self.assertTrue(found[0]['url'].startswith('https://'))


class CardTests(SimpleTestCase):
    def draw(self, *args):
        image = Image.open(io.BytesIO(share_card.draw_card(*args)))
        self.assertEqual((image.format, image.size), ('JPEG', (1200, 630)))
        return image

    def test_shapes(self):
        self.draw('John 1:1', 'In the origin was the Logos.')
        self.draw('Proverbs 8:7', 'word ' * 400, picture())        # too long: cut
        self.draw('Exodus 3:14', 'יהוה', picture((100, 480)))       # letters the font lacks
        self.draw('', '', picture())
        red = self.draw('John 1:1', 'Words', picture()).getpixel((300, 315))
        self.assertGreater(red[0], 150)
        self.assertLess(red[1], 90)

    def test_address_follows_the_text(self):
        one, two = (share_card.card_path('john', 1, 1, 'a' * 12, t) for t in ('one', 'two'))
        self.assertNotEqual(one, two)
        self.assertTrue(one.startswith('/signs/card/john/1/1/aaaaaaaaaaaa.jpg?v='))
        self.assertIn('/verse.jpg?', share_card.card_path('john', 1, 1, '', 'one'))
        self.assertIn('-plain.jpg?', share_card.card_path('john', 1, 1, 'a' * 12, 'one', plain=True))


class CardViewTests(SimpleTestCase):
    def get(self, name, thumb=(200, None), verse=('John 1:1', 'Words')):
        with mock.patch.object(share_card, 'verse_for_card', return_value=verse), \
             mock.patch.object(signs, 'thumb_for_request', return_value=thumb):
            return self.client.get(f'/signs/card/john/1/1/{name}.jpg', HTTP_USER_AGENT='facebookexternalhit/1.1')

    def test_words_and_sign(self):
        for name in ('verse', 'a' * 12, 'a' * 12 + '-plain'):
            response = self.get(name, thumb=(200, picture()))
            self.assertEqual((response.status_code, response['Content-Type']), (200, 'image/jpeg'))
            self.assertIn('max-age', response['Cache-Control'])

    def test_thumbnail_not_made_yet_is_not_kept(self):
        response = self.get('a' * 12, thumb=(503, None))
        self.assertEqual((response.status_code, response['Cache-Control']), (200, 'no-store'))

    def test_unknown(self):
        self.assertEqual(self.get('a' * 12, thumb=(404, None)).status_code, 404)
        self.assertEqual(self.get('verse', verse=None).status_code, 404)
