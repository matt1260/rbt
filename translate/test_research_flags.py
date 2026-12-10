"""Research flags: the editors' API, the staff list and the public page (translate/research.py)."""
import json

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from search.models import ResearchFlag


class ResearchFlagTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('editor', password='pw')

    def post(self, url, body):
        return self.client.post(url, json.dumps(body), content_type='application/json')

    def login(self):
        self.client.force_login(self.user)

    def test_api_needs_login(self):
        self.assertEqual(self.client.get('/translate/api/research/?book=John&chapter=1&verse=1').status_code, 401)
        self.assertEqual(self.post('/translate/api/research/save/', {}).status_code, 401)

    def test_flag_a_word_and_list_the_verse(self):
        self.login()
        r = self.post('/translate/api/research/save/', {
            'testament': 'nt', 'book': 'John', 'chapter': 1, 'verse': 1, 'question': 'archē: origin or rule?',
            'word_position': 2, 'word_text': 'ἀρχῇ', 'word_gloss': 'origin/source', 'strongs': 'G746'})
        self.assertEqual(r.status_code, 200)
        flag = r.json()['flag']
        self.assertEqual((flag['strongs'], flag['status'], flag['created_by']), ('746', 'open', 'editor'))
        self.assertEqual(flag['editor_url'], '/translate/edit/?book=John&chapter=1&verse=1')
        self.assertEqual(flag['reader_url'], '/john/1/1/')
        listed = self.client.get('/translate/api/research/?book=John&chapter=1&verse=1').json()['flags']
        self.assertEqual([f['id'] for f in listed], [flag['id']])

    def test_ot_strongs_from_the_word_card(self):
        self.login()
        flag = self.post('/translate/api/research/save/', {
            'testament': 'ot', 'book': 'Genesis', 'chapter': 1, 'verse': 14, 'question': 'q',
            'strongs': 'H1961=הָיָה=to be'}).json()['flag']
        self.assertEqual(flag['strongs'], '1961')
        self.assertEqual(flag['editor_url'], '/translate/ot/?book=Genesis&chapter=1&verse=14')

    def test_question_is_required(self):
        self.login()
        r = self.post('/translate/api/research/save/', {'book': 'John', 'chapter': 1, 'verse': 1, 'question': '  '})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(ResearchFlag.objects.exists())

    def test_resolve_reopen_and_delete(self):
        self.login()
        fid = self.post('/translate/api/research/save/', {'book': 'John', 'chapter': 1, 'verse': 1, 'question': 'q'}).json()['flag']['id']
        flag = self.post('/translate/api/research/save/', {'id': fid, 'status': 'resolved', 'resolution': 'settled'}).json()['flag']
        self.assertEqual((flag['status'], flag['resolution'], flag['question']), ('resolved', 'settled', 'q'))
        self.assertIsNotNone(flag['resolved_at'])
        flag = self.post('/translate/api/research/save/', {'id': fid, 'status': 'open'}).json()['flag']
        self.assertIsNone(flag['resolved_at'])
        self.assertEqual(self.post('/translate/api/research/delete/', {'id': fid}).json()['deleted'], 1)

    def test_public_page_lists_open_public_flags_only(self):
        ResearchFlag.objects.create(testament='nt', book='John', chapter=1, verse=1, question='Shown question')
        ResearchFlag.objects.create(testament='nt', book='John', chapter=1, verse=2, question='Private question', is_public=False)
        ResearchFlag.objects.create(testament='ot', book='Genesis', chapter=1, verse=1, question='Settled question', status='resolved')
        html = self.client.get('/research/').content.decode()
        self.assertIn('Shown question', html)
        self.assertNotIn('Private question', html)
        self.assertNotIn('Settled question', html)

    def test_staff_list_in_canonical_order(self):
        ResearchFlag.objects.create(testament='nt', book='John', chapter=1, verse=1, question='second')
        ResearchFlag.objects.create(testament='ot', book='Genesis', chapter=2, verse=1, question='first')
        self.login()
        flags = self.client.get('/translate/research/').context['flags']
        self.assertEqual([f['question'] for f in flags], ['first', 'second'])


class QuestionHtmlTests(SimpleTestCase):
    def test_titled_research_line_becomes_a_link(self):
        from translate.research import question_html
        html = question_html('Was or became?\n\nOur research: Toward <Becoming> — https://www.realbible.tech/x/')
        self.assertIn('Our research: <a href="https://www.realbible.tech/x/">Toward &lt;Becoming&gt;</a>', html)
        self.assertIn('Was or became?', html)

    def test_text_is_escaped_and_bare_urls_linked(self):
        from translate.research import question_html
        html = question_html('<b>x</b> see https://example.com/a')
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', html)
        self.assertIn('<a href="https://example.com/a"', html)
