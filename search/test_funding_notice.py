"""The site-wide funding notice's close/click counter (search/views/donation_views.py)."""
import json

from django.contrib.auth.models import User
from django.test import TestCase

from search.models import FundingNoticeEvent


class FundingNoticeEventTests(TestCase):
    def post(self, body):
        return self.client.post('/funding-notice/event/', body, content_type='text/plain')

    def test_close_is_counted(self):
        r = self.post(json.dumps({'action': 'closed', 'site': 'www', 'path': '/notes/', 'lang': 'de'}))
        self.assertEqual(r.status_code, 204)
        e = FundingNoticeEvent.objects.get()
        self.assertEqual((e.action, e.site, e.path, e.lang), ('closed', 'www', '/notes/', 'de'))

    def test_unknown_action_and_bad_json_are_ignored(self):
        self.assertEqual(self.post(json.dumps({'action': 'drop table'})).status_code, 204)
        self.assertEqual(self.post('not json').status_code, 204)
        self.assertEqual(FundingNoticeEvent.objects.count(), 0)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get('/funding-notice/event/').status_code, 405)

    def test_stats_staff_only(self):
        self.post(json.dumps({'action': 'closed'}))
        self.post(json.dumps({'action': 'clicked'}))
        self.assertEqual(self.client.get('/funding-notice/stats/').status_code, 403)
        User.objects.create_user('staff', password='pw', is_staff=True)
        self.client.login(username='staff', password='pw')
        data = self.client.get('/funding-notice/stats/').json()
        self.assertEqual(data['closed']['total'], 1)
        self.assertEqual(data['clicked']['last_7_days'], 1)
        self.assertEqual(data['closed']['by_site']['reader'], 1)
