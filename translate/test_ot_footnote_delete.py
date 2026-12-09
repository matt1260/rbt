"""Deleting a footnote from the OT editor (translate/ot_editor.delete_verse_note)."""
import json
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from translate import ot_editor

MARK = '<a class="sdfootnoteanc" href="?footnote=1-14-30"><sup>30</sup></a>'
MARK_3 = '<a class="sdfootnoteanc" href="?footnote=1-14-3"><sup>3</sup></a>'


class NoteMarkerTests(SimpleTestCase):
    def test_removes_the_marker(self):
        html = f'the lights{MARK} in the expanse'
        self.assertEqual(ot_editor.note_marker_re('1-14-30').sub('', html), 'the lights in the expanse')

    def test_matches_the_whole_id_only(self):
        html = f'a{MARK_3} b{MARK}'
        self.assertEqual(ot_editor.note_marker_re('1-14-3').sub('', html), f'a b{MARK}')

    def test_takes_a_sup_wrapper_that_holds_only_the_link(self):
        html = '<sup><a href="?footnote=1-14-30">30</a></sup> x <sup>2 <a href="?footnote=1-14-30">30</a></sup>'
        self.assertEqual(ot_editor.note_marker_re('1-14-30').sub('', html), ' x <sup>2 </sup>')

    def test_link_with_more_query(self):
        html = 'a<a href="?footnote=1-14-30&amp;book=Gen"><sup>30</sup></a>b'
        self.assertEqual(ot_editor.note_marker_re('1-14-30').sub('', html), 'ab')


class DeleteVerseNoteTests(SimpleTestCase):
    def setUp(self):
        self.literal = f'and the lights{MARK} are'
        self.paraphrase = f'Let there be lights{MARK}.'
        self.stored = {'literal': self.literal, 'paraphrase': self.paraphrase}
        self.written = {}
        self.factory = RequestFactory()
        self.user = SimpleNamespace(is_authenticated=True, username='matt')

        self.translation = SimpleNamespace(pk=7, verse_text=f'Que haya luces{MARK}.',
                                           source_hash=None)
        p = [
            mock.patch.object(ot_editor, '_stored_note', side_effect=self._stored_note),
            mock.patch.object(ot_editor, '_text_fields', return_value=['literal', 'paraphrase']),
            mock.patch.object(ot_editor, '_stored_text', side_effect=lambda ref, f: self.stored[f]),
            mock.patch.object(ot_editor, '_write_text', side_effect=lambda ref, f, h: self.written.__setitem__(f, h)),
            mock.patch.object(ot_editor, '_other_links', return_value=[]),
            mock.patch.object(ot_editor, '_log'),
            mock.patch.object(ot_editor, '_clear_reader_cache'),
            mock.patch.object(ot_editor, 'GenesisFootnotes'),
            mock.patch.object(ot_editor, 'transaction'),
            mock.patch.object(ot_editor, 'connection'),
            mock.patch('search.models.VerseTranslation'),
        ]
        self.mocks = [x.start() for x in p]
        for x in p:
            self.addCleanup(x.stop)
        self.log, self.clear, self.notes, _, self.vt = self.mocks[5], self.mocks[6], self.mocks[7], self.mocks[8], self.mocks[10]
        self.vt.objects.filter.return_value = mock.MagicMock()
        self.vt.objects.filter.return_value.__iter__.return_value = iter([self.translation])
        self.vt.objects.filter.return_value.delete.return_value = (3, {})

    def _stored_note(self, note_id):
        return ('genesis', 1, 14), '<p>The note</p>'

    def _post(self, **body):
        data = {'verse_ref': 'Gen.1.14', 'id': '1-14-30', 'base_hash': ot_editor._hash('<p>The note</p>'),
                'texts': {'literal': ot_editor._hash(self.literal), 'paraphrase': ot_editor._hash(self.paraphrase)}}
        data.update(body)
        request = self.factory.post('/translate/api/ot/verse-note/delete/', json.dumps(data),
                                    content_type='application/json')
        request.user = self.user
        request._dont_enforce_csrf_checks = True
        response = ot_editor.delete_verse_note(request)
        return response.status_code, json.loads(response.content)

    def test_deletes_note_and_markers(self):
        status, data = self._post()
        self.assertEqual(status, 200, data)
        self.assertEqual(self.written, {'literal': 'and the lights are', 'paraphrase': 'Let there be lights.'})
        self.assertEqual(data['texts']['paraphrase']['hash'], ot_editor._hash('Let there be lights.'))
        self.notes.objects.filter.assert_called_with(footnote_id='1-14-30')
        self.notes.objects.filter.return_value.delete.assert_called_once()
        self.assertIn('Deleted footnote 1-14-30: <p>The note</p>', self.log.call_args[0][2])
        self.clear.assert_called_once_with('Genesis', 1, 14)
        # the verse translation loses the marker too
        update = self.vt.objects.filter.return_value.update
        update.assert_any_call(verse_text='Que haya luces.')

    def test_translation_made_from_current_english_stays_current(self):
        from search.translation_utils import source_fingerprint
        self.translation.source_hash = source_fingerprint(self.paraphrase)
        status, _ = self._post()
        self.assertEqual(status, 200)
        self.vt.objects.filter.return_value.update.assert_any_call(
            verse_text='Que haya luces.', source_hash=source_fingerprint('Let there be lights.'))

    def test_note_changed_elsewhere(self):
        status, data = self._post(base_hash='stale')
        self.assertEqual(status, 409)
        self.assertEqual(self.written, {})

    def test_text_changed_elsewhere(self):
        status, _ = self._post(texts={'literal': 'stale', 'paraphrase': ot_editor._hash(self.paraphrase)})
        self.assertEqual(status, 409)
        self.assertEqual(self.written, {})
        self.notes.objects.filter.return_value.delete.assert_not_called()

    def test_linked_from_another_verse(self):
        with mock.patch.object(ot_editor, '_other_links', return_value=['Genesis 1:15']):
            status, data = self._post()
        self.assertEqual(status, 409)
        self.assertIn('Genesis 1:15', data['error'])
        self.assertEqual(self.written, {})
