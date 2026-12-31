"""
Interlinear Greek gloss lookup and inline gloss edits. A Strong's-number key in the
InterlinearConfig mapping must not override one specific form's own key, and an
inline edit of one form must not change the others. DB access is mocked:

    python manage.py test translate.test_interlinear_gloss
"""
import json
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from translate import views
from translate.translator import occurrence_keys, resolve_interlinear_gloss


# Key order as Postgres JSONB returns it: shortest keys first, so '444' leads.
MAPPING = {
    '444': 'humans',
    'ἀνθρώπῳ': 'human',
    'ἀνθρώποις': 'humans',
}


class ResolveInterlinearGlossTests(SimpleTestCase):
    def test_form_key_beats_strongs_key(self):
        self.assertEqual(resolve_interlinear_gloss(MAPPING, '444', 'ἀνθρώπῳ', 'db'), 'human')
        self.assertEqual(resolve_interlinear_gloss(MAPPING, '444', 'ἀνθρώποις', 'db'), 'humans')

    def test_strongs_key_covers_forms_without_their_own_key(self):
        self.assertEqual(resolve_interlinear_gloss(MAPPING, '444', 'ἄνθρωποι', 'db'), 'humans')

    def test_a_words_own_place_beats_its_form(self):
        mapping = {**MAPPING, 'Mat.22.10-09': 'they found', 'εὗρον': 'I found', '2147': 'find'}
        self.assertEqual(resolve_interlinear_gloss(mapping, '2147', 'εὗρον', 'db', 'Mat.22.10-09'), 'they found')
        self.assertEqual(resolve_interlinear_gloss(mapping, '2147', 'εὗρον', 'db', 'Luk.15.6-20'), 'I found')
        self.assertEqual(resolve_interlinear_gloss(mapping, '2147', 'εὗρον', 'db'), 'I found')
        self.assertEqual(occurrence_keys(mapping), ['Mat.22.10-09'])

    def test_no_match_keeps_stored_english(self):
        self.assertEqual(resolve_interlinear_gloss(MAPPING, '2316', 'θεοῦ', 'God'), 'God')
        self.assertEqual(resolve_interlinear_gloss(MAPPING, None, None, 'x'), 'x')


class UpdateInterlinearWordTests(SimpleTestCase):
    def post(self, payload, config):
        request = RequestFactory().post(
            '/translate/api/update-interlinear-word/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        request.user = SimpleNamespace(is_authenticated=True, username='editor')

        cursor = mock.MagicMock()
        cursor.fetchone.return_value = ('humans',)
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        db = mock.MagicMock()
        db.return_value.__enter__.return_value = conn

        model = mock.MagicMock()
        model.objects.order_by.return_value.first.return_value = config
        with mock.patch.object(views, 'get_db_connection', db), \
                mock.patch('search.models.InterlinearConfig', model), \
                mock.patch.object(views, 'connection'), \
                mock.patch('builtins.open', mock.mock_open()):
            response = views.update_interlinear_word(request)
        return response, cursor

    def test_editing_one_form_leaves_strongs_key_alone(self):
        config = SimpleNamespace(mapping=dict(MAPPING), save=mock.Mock())
        response, cursor = self.post(
            {'strongs': '444', 'lemma': 'ἀνθρώπῳ', 'new_english': 'a human'}, config
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(config.mapping['ἀνθρώπῳ'], 'a human')
        self.assertEqual(config.mapping['444'], 'humans')
        self.assertEqual(config.mapping['ἀνθρώποις'], 'humans')
        config.save.assert_called_once()
        cursor.execute.assert_any_call(
            "UPDATE rbt_greek.strongs_greek SET english = %s "
            "WHERE strongs = %s AND lemma = %s AND verse <> ALL(%s)",
            ('a human', '444', 'ἀνθρώπῳ', []),
        )

    def test_editing_one_word_leaves_its_form_alone(self):
        config = SimpleNamespace(mapping=dict(MAPPING), save=mock.Mock())
        response, cursor = self.post(
            {'strongs': '444', 'lemma': 'ἀνθρώπῳ', 'new_english': 'to a human',
             'token': 'Mat.12.13-04', 'scope': 'word'}, config
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(config.mapping, {**MAPPING, 'Mat.12.13-04': 'to a human'})
        cursor.execute.assert_any_call(
            "UPDATE rbt_greek.strongs_greek SET english = %s WHERE strongs = %s AND lemma = %s AND verse = %s",
            ('to a human', '444', 'ἀνθρώπῳ', 'Mat.12.13-04'),
        )

    def test_editing_the_form_keeps_other_words_own_glosses(self):
        config = SimpleNamespace(
            mapping={**MAPPING, 'Mat.12.13-04': 'to a human', 'Luk.6.8-09': 'by a human'}, save=mock.Mock())
        response, cursor = self.post(
            {'strongs': '444', 'lemma': 'ἀνθρώπῳ', 'new_english': 'a human',
             'token': 'Mat.12.13-04', 'scope': 'form'}, config
        )

        self.assertEqual(json.loads(response.content)['kept'], ['Luk.6.8-09'])
        self.assertNotIn('Mat.12.13-04', config.mapping)      # the edited word rejoins its form
        self.assertEqual(config.mapping['ἀνθρώπῳ'], 'a human')
        cursor.execute.assert_any_call(
            "UPDATE rbt_greek.strongs_greek SET english = %s "
            "WHERE strongs = %s AND lemma = %s AND verse <> ALL(%s)",
            ('a human', '444', 'ἀνθρώπῳ', ['Luk.6.8-09']),
        )

    def test_one_word_needs_a_valid_place(self):
        config = SimpleNamespace(mapping=dict(MAPPING), save=mock.Mock())
        for token in ('', 'ἀνθρώπῳ', '444'):
            response, _cursor = self.post(
                {'strongs': '444', 'lemma': 'ἀνθρώπῳ', 'new_english': 'x', 'token': token, 'scope': 'word'}, config)
            self.assertEqual(response.status_code, 400)
        config.save.assert_not_called()
