"""X reply desk: scanning, filters, budget, reply matching, the drafter's checks and the dashboard.
X and Claude are mocked; nothing here spends money."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from outreach import drafter, engine, xapi
from outreach.models import AccountSnapshot, Candidate, OutreachSettings, ScanRun, WatchQuery


def post(pid, followers=5000, likes=10, hours=1, author='a1', handle='someone', text='The Bible says…', replied_to=None):
    return {
        'id': pid, 'text': text, 'lang': 'en', 'conversation_id': pid,
        'created_at': (timezone.now() - timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%S.000Z'),
        'referenced': [('replied_to', replied_to)] if replied_to else [],
        'likes': likes, 'replies': 2, 'reposts': 1, 'quotes': 0, 'impressions': 400,
        'author': {'id': author, 'handle': handle, 'name': 'Some One', 'followers': followers, 'verified': False},
    }


class FakeDraftClient:
    """Stands in for anthropic.Anthropic: replies with the scripted responses in order."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append({**kwargs, 'messages': list(kwargs['messages'])})
        return self.responses.pop(0)


def response(*blocks, stop='tool_use'):
    return SimpleNamespace(content=list(blocks), stop_reason=stop,
                           usage=SimpleNamespace(input_tokens=1000, output_tokens=200, cache_read_input_tokens=0,
                                                 cache_creation_input_tokens=0))


def tool_use(name, inp, uid='t1'):
    return SimpleNamespace(type='tool_use', name=name, input=inp, id=uid)


class ScanTests(TestCase):
    def setUp(self):
        self.s = OutreachSettings.load()
        self.s.scanning_enabled = True
        self.s.min_author_followers = 200
        self.s.save()
        self.q = WatchQuery.objects.create(label='John 1:1', query='"John 1:1" lang:en')

    def test_filters_and_scores(self):
        page = xapi.Page(posts=[post('1', followers=50_000, likes=200), post('2', followers=50, author='a2'),
                                post('3', hours=30, author='a3'), post('4', followers=900, likes=0, author='a4')],
                         newest_id='4', posts_read=4, users_read=4)
        with mock.patch.object(xapi, 'search_recent', return_value=page), mock.patch.object(xapi, 'configured', return_value=True):
            run = ScanRun.objects.create()
            engine.scan(self.s, run)
        self.assertEqual(Candidate.objects.get(x_id='1').status, 'new')
        self.assertEqual(Candidate.objects.get(x_id='4').status, 'new')
        self.assertIn('followers', Candidate.objects.get(x_id='2').skip_reason)
        self.assertEqual(Candidate.objects.get(x_id='3').skip_reason, 'filter: too old')
        self.assertGreater(Candidate.objects.get(x_id='1').score, Candidate.objects.get(x_id='4').score)
        self.assertEqual(run.new_candidates, 2)
        self.assertEqual(run.x_cost_usd, Decimal('4') * Decimal('0.005') + Decimal('4') * Decimal('0.010'))
        self.q.refresh_from_db()
        self.assertEqual(self.q.since_id, '4')

    def test_author_cooldown(self):
        Candidate.objects.create(x_id='old', author_id='a1', text='x', status='replied')
        c, reason = engine.store_post(post('9', author='a1'), settings=self.s)
        self.assertIn('replied to', reason)
        self.assertEqual(c.status, 'skipped')

    def test_budget_stops_scan(self):
        self.s.monthly_x_budget_usd = Decimal('0.01')
        self.s.save()
        with mock.patch.object(xapi, 'search_recent') as search:
            run = ScanRun.objects.create()
            engine.scan(self.s, run)
        search.assert_not_called()
        self.assertIn('budget', run.log)

    def test_cron_tick_respects_switch(self):
        self.s.scanning_enabled = False
        self.s.save()
        with mock.patch.object(engine, 'scan') as scan, mock.patch.object(xapi, 'configured', return_value=True):
            run = engine.tick(do_track=False)
        scan.assert_not_called()
        self.assertIn('switched off', run.log)
        self.assertIsNotNone(run.finished_at)

    def test_expire(self):
        Candidate.objects.create(x_id='e', text='x', status='drafted', posted_at=timezone.now() - timedelta(hours=30))
        Candidate.objects.create(x_id='f', text='x', status='approved', posted_at=timezone.now() - timedelta(hours=30))
        Candidate.objects.create(x_id='g', text='x', status='approved', posted_at=timezone.now() - timedelta(hours=2))
        self.assertEqual(engine.expire(), 2)


class TrackTests(TestCase):
    def test_reply_matching_and_followers(self):
        s = OutreachSettings.load()
        s.x_handle = 'rbt'
        s.save()
        Candidate.objects.create(x_id='100', text='x', status='opened', draft_text='draft')
        user = {'id': 'me', 'followers': 321, 'following': 10, 'posts': 50}
        mine = xapi.Page(posts=[post('555', replied_to='100', author='me'), post('556', author='me')],
                         newest_id='556', posts_read=2)
        with mock.patch.object(xapi, 'get_user', return_value=user), \
                mock.patch.object(xapi, 'user_posts', return_value=mine):
            run = ScanRun.objects.create()
            engine.track(s, run)
        c = Candidate.objects.get(x_id='100')
        self.assertEqual((c.status, c.my_reply_id, c.reply_likes), ('replied', '555', 10))
        self.assertEqual(AccountSnapshot.objects.get().followers, 321)
        s.refresh_from_db()
        self.assertEqual((s.x_user_id, s.own_since_id), ('me', '556'))
        self.assertEqual(run.replies_matched, 1)


class DrafterTests(TestCase):
    def setUp(self):
        self.s = OutreachSettings.load()
        self.c = Candidate.objects.create(x_id='1', text='John 1:1 proves the Trinity', author_handle='x', author_followers=1000)
        self.verse = {'reference': 'John 1:1', 'url': 'https://read.realbible.tech/john/1/1/', 'rbt_literal': 'In a beginning…'}

    def test_x_length_counts_links_as_23(self):
        self.assertEqual(drafter.x_length('see https://read.realbible.tech/john/1/1/'), 4 + 23)

    def test_check_rules(self):
        refs = {'John 1:1': self.verse['url']}
        base = {'decision': 'reply', 'skip_reason': ''}
        self.assertIn('get_verse', drafter._check({**base, 'reply': 'hi'}, {}, 280))
        self.assertIn('Shorten', drafter._check({**base, 'reply': 'a' * 300}, refs, 280))
        self.assertIn('Only read.realbible.tech', drafter._check({**base, 'reply': 'x https://biblehub.com/a'}, refs, 280))
        self.assertIn('hashtags', drafter._check({**base, 'reply': 'x #Bible'}, refs, 280))
        self.assertEqual(drafter._check({**base, 'reply': 'Fine https://read.realbible.tech/john/1/1/'}, refs, 280), '')
        self.assertEqual(drafter._check({'decision': 'skip', 'skip_reason': 'grief', 'reply': ''}, {}, 280), '')

    def test_loop_looks_up_then_submits(self):
        submit = {'decision': 'reply', 'reply': 'The RBT reads "In a beginning". https://read.realbible.tech/john/1/1/',
                  'what_they_get_wrong': 'w', 'hook': 'h', 'references': ['John 1:1'], 'skip_reason': ''}
        client = FakeDraftClient([
            response(tool_use('get_verse', {'book': 'John', 'chapter': 1, 'verse': 1}, 'a')),
            response(tool_use('submit_draft', submit, 'b')),
        ])
        with mock.patch.object(drafter, 'tool_get_verse', return_value=self.verse) as gv:
            out = drafter.draft(self.c, self.s, client=client)
        gv.assert_called_once_with(book='John', chapter=1, verse=1)
        self.assertEqual(out['decision'], 'reply')
        self.assertEqual(out['refs'], [{'ref': 'John 1:1', 'url': self.verse['url']}])
        self.assertEqual(out['cost'], Decimal('0.016'))  # 2 × (1000 in × $4 + 200 out × $20) / 1M
        self.assertEqual(client.calls[0]['fallbacks'], 'default')
        self.assertEqual(client.calls[0]['output_config'], {'effort': 'medium'})

    def test_submit_without_lookup_is_sent_back(self):
        submit = {'decision': 'reply', 'reply': 'trust me', 'what_they_get_wrong': '', 'hook': '', 'references': [],
                  'skip_reason': ''}
        skip = {**submit, 'decision': 'skip', 'reply': '', 'skip_reason': 'nothing to add'}
        client = FakeDraftClient([response(tool_use('submit_draft', submit, 'a')), response(tool_use('submit_draft', skip, 'b'))])
        out = drafter.draft(self.c, self.s, client=client)
        self.assertEqual(out['decision'], 'skip')
        sent_back = client.calls[1]['messages'][-1]['content'][0]
        self.assertTrue(sent_back['is_error'])

    def test_draft_one_saves(self):
        result = {'decision': 'reply', 'reply': 'r', 'angle': 'a', 'hook': 'h', 'refs': [], 'skip_reason': '',
                  'cost': Decimal('0.02'), 'model': 'claude-opus-5-5'}
        with mock.patch.object(drafter, 'draft', return_value=result):
            engine.draft_one(self.c, self.s)
        self.c.refresh_from_db()
        self.assertEqual((self.c.status, self.c.draft_text, self.c.draft_cost_usd), ('drafted', 'r', Decimal('0.02')))


class DashboardTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user('ed', password='pw', is_staff=True)
        self.c = Candidate.objects.create(x_id='77', text='<script>alert(1)</script>', author_handle='h',
                                          status='drafted', draft_text='Reply text', posted_at=timezone.now())

    def test_staff_only(self):
        self.assertEqual(self.client.get('/translate/outreach/').status_code, 302)
        User = get_user_model()
        User.objects.create_user('nobody', password='pw')
        self.client.login(username='nobody', password='pw')
        self.assertEqual(self.client.get('/translate/outreach/').status_code, 403)

    def test_tabs_render(self):
        self.client.login(username='ed', password='pw')
        for tab in ('queue', 'replied', 'skipped', 'searches', 'runs', 'settings'):
            r = self.client.get('/translate/outreach/', {'tab': tab})
            self.assertEqual(r.status_code, 200, tab)
        r = self.client.get('/translate/outreach/')
        self.assertNotIn(b'<script>alert(1)', r.content)  # post text travels as escaped JSON

    def test_actions(self):
        self.client.login(username='ed', password='pw')
        url = f'/translate/outreach/api/candidate/{self.c.id}/'
        r = self.client.post(url + 'opened/', {'text': 'Edited'}, content_type='application/json')
        self.assertEqual(r.json()['status'], 'opened')
        self.assertIn('in_reply_to=77', r.json()['compose_url'])
        r = self.client.post(url + 'replied/', {'reply_url': 'https://x.com/me/status/999'}, content_type='application/json')
        self.assertEqual((r.json()['status'], r.json()['my_reply_url']), ('replied', 'https://x.com/i/status/999'))
        r = self.client.post(url + 'skip/', {'reason': 'meh'}, content_type='application/json')
        self.assertEqual(r.json()['skip_reason'], 'mine: meh')

    def test_approve_and_bulk(self):
        self.client.login(username='ed', password='pw')
        other = Candidate.objects.create(x_id='78', text='t', author_handle='k', status='drafted', draft_text='Two')
        empty = Candidate.objects.create(x_id='79', text='t', author_handle='k', status='new')
        done = Candidate.objects.create(x_id='80', text='t', author_handle='k', status='replied', draft_text='x')
        r = self.client.post('/translate/outreach/api/bulk/', {'action': 'approve', 'items': [
            {'id': self.c.id, 'text': 'Edited one'}, {'id': other.id, 'text': ''}, {'id': empty.id, 'text': ''},
            {'id': done.id, 'text': 'nope'}]}, content_type='application/json')
        out = r.json()
        self.assertEqual(sorted(d['x_id'] for d in out['items']), ['77', '78'])
        self.assertEqual(out['refused'], [empty.id])
        self.c.refresh_from_db(); other.refresh_from_db(); done.refresh_from_db()
        self.assertEqual((self.c.status, self.c.draft_text), ('approved', 'Edited one'))
        self.assertEqual((other.status, other.draft_text), ('approved', 'Two'))  # empty text keeps the draft
        self.assertEqual(done.status, 'replied')
        self.assertIsNotNone(self.c.approved_at)
        # Approved come first in the queue.
        r = self.client.get('/translate/outreach/')
        ids = [d['x_id'] for d in r.context['items']]
        self.assertEqual(sorted(ids[:2]), ['77', '78'])
        r = self.client.post('/translate/outreach/api/bulk/', {'action': 'unapprove', 'items': [{'id': other.id}]},
                             content_type='application/json')
        other.refresh_from_db()
        self.assertEqual((other.status, other.approved_at), ('drafted', None))
        self.client.post('/translate/outreach/api/bulk/', {'action': 'skip', 'reason': 'dull', 'items': [{'id': self.c.id}]},
                         content_type='application/json')
        self.c.refresh_from_db()
        self.assertEqual((self.c.status, self.c.skip_reason), ('skipped', 'mine: dull'))

    def test_single_approve_then_opened(self):
        self.client.login(username='ed', password='pw')
        url = f'/translate/outreach/api/candidate/{self.c.id}/'
        self.assertEqual(self.client.post(url + 'approve/', {'text': 'Final'}, content_type='application/json').json()['status'], 'approved')
        self.assertEqual(self.client.post(url + 'opened/', {}, content_type='application/json').json()['draft_text'], 'Final')
        # "Not posted" puts it back among the approved.
        self.assertEqual(self.client.post(url + 'approve/', {}, content_type='application/json').json()['status'], 'approved')

    def test_starter_searches_and_settings(self):
        self.client.login(username='ed', password='pw')
        self.client.post('/translate/outreach/searches/starter/')
        self.assertGreaterEqual(WatchQuery.objects.count(), 5)
        self.client.post('/translate/outreach/settings/save/', {'x_handle': '@rbt', 'daily_draft_cap': '30',
                                                                 'posts_per_query': '5', 'model': 'claude-sonnet-5-5',
                                                                 'effort': 'low', 'monthly_x_budget_usd': '40'})
        s = OutreachSettings.load()
        self.assertEqual((s.x_handle, s.daily_draft_cap, s.posts_per_query, s.model, s.effort),
                         ('rbt', 30, 10, 'claude-sonnet-5-5', 'low'))

    def test_scan_now_says_what_is_missing(self):
        self.client.login(username='ed', password='pw')
        with mock.patch.object(xapi, 'configured', return_value=False), mock.patch.object(engine, 'in_background') as bg:
            r = self.client.post('/translate/outreach/api/scan-now/')
        self.assertEqual(r.status_code, 400)
        self.assertIn('X_BEARER_TOKEN', r.json()['error'])
        self.assertIn('no active searches', r.json()['error'])
        bg.assert_not_called()
        page = self.client.get('/translate/outreach/')
        self.assertContains(page, 'To get it working')
        WatchQuery.objects.create(label='q', query='q')
        with mock.patch.object(xapi, 'configured', return_value=True), mock.patch.object(drafter, 'configured', return_value=False), \
                mock.patch.object(engine, 'in_background') as bg:
            r = self.client.post('/translate/outreach/api/scan-now/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('ANTHROPIC_API_KEY', r.json()['warning'])
        bg.assert_called_once()

    def test_run_status(self):
        self.client.login(username='ed', password='pw')
        self.assertFalse(self.client.get('/translate/outreach/api/run-status/?after=0').json()['started'])
        run = ScanRun.objects.create(trigger='manual')
        run.note('scan: X_BEARER_TOKEN is not set')
        run.finished_at = timezone.now()
        run.save()
        d = self.client.get('/translate/outreach/api/run-status/?after=0').json()
        self.assertTrue(d['finished'])
        self.assertIn('not set', d['log'])
        self.assertContains(self.client.get('/translate/outreach/'), 'X_BEARER_TOKEN is not set')

    def test_post_id_from_url(self):
        self.assertEqual(xapi.post_id_from_url('https://x.com/foo/status/123?s=20'), '123')
        self.assertEqual(xapi.post_id_from_url('https://twitter.com/i/web/status/456'), '456')
        self.assertIsNone(xapi.post_id_from_url('https://example.com/'))
