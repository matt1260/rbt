"""
The AI word-rewrite tool (translate/word_rewrite.py): edit checking, proposal review, a whole
run with the model mocked, decisions, apply's "only if unchanged" guard and undo. The NT and
lexicon tables are faked; the cache is local memory.

    python manage.py test translate.test_word_rewrite
"""
import json
import time
from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from translate import word_rewrite as wr

JN3_1 = ('And he was being <span style="color: blue;">a human</span> from out of the Separated Ones, '
         'Nicodemus, a name to self.<a class="sdfootnoteanc" href="?footnote=3-1-1&book=Joh"><sup>1</sup></a>')
JN3_4 = '<h5>Fathered From Above</h5><span style="color: blue;">Nicodemus</span> is saying to himself, "How?"'


def verse(verse_id, html, ref):
    return {
        'id': verse_id, 'book_code': 'Joh', 'book': 'John', 'chapter': 3, 'verse': int(ref.split(':')[1]),
        'ref': ref, 'html': html, 'prefix': '', 'words': [
            {'id': 1, 'strongs': '3530', 'lemma': 'Νικόδημος', 'morph': 'N-NMS', 'gloss': 'Nicodemus', 'target': True},
            {'id': 2, 'strongs': '1161', 'lemma': 'δὲ', 'morph': 'Conj', 'gloss': 'and', 'target': False},
        ],
    }


class EditTests(SimpleTestCase):
    def test_replaces_text_once(self):
        new, errors = wr.apply_edits(JN3_1, [{'find': 'Nicodemus,', 'replace': 'Conqueror of the People ("Nicodemus"),'}])
        self.assertEqual(errors, [])
        self.assertIn('Conqueror of the People ("Nicodemus"), a name', new)
        self.assertIn('<sup>1</sup></a>', new)

    def test_whitespace_may_differ(self):
        new, errors = wr.apply_edits(JN3_1, [{'find': 'from out  of\nthe', 'replace': 'out of the'}])
        self.assertEqual(errors, [])
        self.assertIn('a human</span> out of the Separated', new)

    def test_missing_and_ambiguous_text(self):
        _, errors = wr.apply_edits(JN3_1, [{'find': 'Nikodemos', 'replace': 'x'}])
        self.assertIn('isn\'t in the verse', errors[0])
        _, errors = wr.apply_edits('the one and the other', [{'find': 'the', 'replace': 'a'}])
        self.assertIn('3 times', errors[0])  # 'other' contains 'the' too

    def test_failed_edit_leaves_verse_unchanged(self):
        new, errors = wr.apply_edits(JN3_1, [{'find': 'Nicodemus', 'replace': 'X'}, {'find': 'nowhere', 'replace': 'y'}])
        self.assertEqual(new, JN3_1)
        self.assertTrue(errors)

    def test_edit_may_not_reach_into_a_tag(self):
        _, errors = wr.apply_edits(JN3_1, [{'find': 'footnote=3-1-1', 'replace': 'footnote=9'}])
        self.assertIn('inside a tag', errors[0])

    def test_dropping_a_footnote_marker_is_refused(self):
        _, errors = wr.apply_edits(JN3_1, [{'find': '<a class="sdfootnoteanc" href="?footnote=3-1-1&book=Joh"><sup>1</sup></a>', 'replace': ''}])
        self.assertIn('footnote markers', errors[0])

    def test_heading_text_may_change_but_not_its_tag(self):
        new, errors = wr.apply_edits(JN3_4, [{'find': 'Fathered From Above', 'replace': 'Born From Above'}])
        self.assertEqual(errors, [])
        _, errors = wr.apply_edits(JN3_4, [{'find': '<h5>Fathered From Above</h5>', 'replace': '<p>Fathered</p>'}])
        self.assertTrue(errors)

    def test_colour_span_may_be_added_but_nothing_else(self):
        new, errors = wr.apply_edits(JN3_1, [{'find': 'Nicodemus,', 'replace': '<span style="color: blue;">Conqueror</span>,'}])
        self.assertEqual(errors, [])
        _, errors = wr.apply_edits(JN3_1, [{'find': 'Nicodemus,', 'replace': '<span onclick="x()">Conqueror</span>,'}])
        self.assertIn('onclick', errors[0])
        _, errors = wr.apply_edits(JN3_1, [{'find': 'Nicodemus,', 'replace': '<span style="background:url(x)">C</span>,'}])
        self.assertTrue(errors)

    def test_unclosed_span_is_refused(self):
        _, errors = wr.apply_edits(JN3_1, [{'find': 'Nicodemus,', 'replace': '<span style="color: blue;">Conqueror,'}])
        self.assertIn('never closed', errors[0])

    def test_existing_broken_markup_is_not_blamed_on_the_edit(self):
        broken = 'He said <span style="color: blue;">Nicodemus to them.'
        new, errors = wr.apply_edits(broken, [{'find': 'Nicodemus', 'replace': 'Conqueror'}])
        self.assertEqual(errors, [])


class ProposalTests(SimpleTestCase):
    def test_change_and_flags(self):
        v = verse('JN3_1', JN3_1, 'John 3:1')
        p = wr.review_proposal(v, {'current': 'Nicodemus', 'new': 'Conqueror', 'confidence': 'low',
                                   'edits': [{'find': 'Nicodemus,', 'replace': 'Conqueror,'}]}, must_contain='Conqueror of the People')
        self.assertEqual(p['status'], 'change')
        self.assertIn('Conqueror,', p['proposed'])
        self.assertEqual(len(p['flags']), 2)  # low confidence, required wording missing
        self.assertIn('⟦Νικόδημος(Nicodemus) N-NMS⟧', p['greek'])

    def test_no_change_and_missing_answer(self):
        v = verse('JN3_1', JN3_1, 'John 3:1')
        self.assertEqual(wr.review_proposal(v, {'current': 'Nicodemus', 'new': 'Nicodemus', 'confidence': 'high', 'edits': []})['status'], 'same')
        missing = wr.review_proposal(v, None)
        self.assertEqual(missing['status'], 'error')
        self.assertIsNone(missing['proposed'])

    def test_large_change_is_flagged(self):
        v = verse('JN3_1', JN3_1, 'John 3:1')
        p = wr.review_proposal(v, {'confidence': 'high', 'edits': [{'find': 'And he was being', 'replace': 'One two three four five six seven eight nine ten eleven twelve thirteen'}]})
        self.assertTrue(any('Large change' in f for f in p['flags']))

    def test_parse_answers(self):
        raw = '```json\n{"verses": [{"id": "JN3_1", "edits": []}, "junk"]}\n```'
        self.assertEqual(list(wr.parse_verse_answer(raw, [])), ['JN3_1'])
        forms = [{'lemma': 'Νικόδημος'}]
        glosses = wr.parse_gloss_answer('{"glosses": [{"lemma": "Νικόδημος", "gloss": "<b>Conqueror</b> of the People"}, {"lemma": "x", "gloss": "y"}]}', forms)
        self.assertEqual(glosses, {'Νικόδημος': {'gloss': 'Conqueror of the People', 'note': ''}})

    def test_batches_keep_chapters_together(self):
        verses = [{'book_code': 'Joh', 'chapter': c, 'id': f'{c}_{i}'} for c, n in ((1, 6), (2, 6), (3, 20)) for i in range(n)]
        batches = wr._batches(verses, size=10)
        self.assertEqual([len(b) for b in batches], [6, 6, 10, 10])
        self.assertEqual(sum(len(b) for b in batches), 32)


class FakeDB:
    """new_testament.nt and rbt_greek.strongs_greek, for the few statements apply/undo run."""

    def __init__(self, texts, glosses):
        self.texts = dict(texts)          # verse_id -> rbt
        self.glosses = dict(glosses)      # row id -> (strongs, lemma, english)
        self.rowcount = 0
        self.result = []

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        sql = ' '.join(sql.split())
        if sql.startswith('UPDATE new_testament.nt SET rbt'):
            new, verse_id, expected = params
            ok = self.texts.get(verse_id, '').replace('\r\n', '\n') == expected
            if ok:
                self.texts[verse_id] = new
            self.rowcount = int(ok)
        elif sql.startswith('SELECT id, english FROM rbt_greek.strongs_greek'):
            strongs, lemma = params
            self.result = [(i, e) for i, (s, l, e) in self.glosses.items() if s == strongs and l == lemma]
        elif sql.startswith('UPDATE rbt_greek.strongs_greek SET english = %s WHERE strongs'):
            gloss, strongs, lemma = params
            for i, (s, l, e) in list(self.glosses.items()):
                if s == strongs and l == lemma:
                    self.glosses[i] = (s, l, gloss)
        elif sql.startswith('UPDATE rbt_greek.strongs_greek SET english = %s WHERE id'):
            english, row_id, current = params
            s, l, e = self.glosses[row_id]
            if e == current:
                self.glosses[row_id] = (s, l, english)
        else:
            raise AssertionError(f'unexpected SQL: {sql}')

    def fetchall(self):
        return self.result


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'wr-tests'}})
class RunTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.verses = [verse('JN3_1', JN3_1, 'John 3:1'), verse('JN3_4', JN3_4, 'John 3:4')]
        self.db = FakeDB({'JN3_1': JN3_1, 'JN3_4': JN3_4}, {1: ('3530', 'Νικόδημος', 'Nicodemus')})
        self.config = SimpleNamespace(mapping={'Νικόδημος': 'Nicodemus'}, save=mock.Mock())
        model = mock.MagicMock()
        model.objects.order_by.return_value.first.return_value = self.config
        model.objects.select_for_update.return_value.order_by.return_value.first.return_value = self.config
        self.patches = [
            mock.patch.object(wr, 'load_occurrences', return_value=self.verses),
            mock.patch.object(wr, 'connection', self.db),
            mock.patch.object(wr.transaction, 'atomic', mock.MagicMock()),
            mock.patch('search.models.InterlinearConfig', model),
            mock.patch('search.paraphrase.is_allowed_model', return_value=True),
            mock.patch.object(wr, '_clear_verse', side_effect=lambda verse_id, mode: verse_id),
            mock.patch('translate.views.clear_rendered_pages', return_value=True),
            mock.patch.object(wr, 'threading', SimpleNamespace(Thread=self.inline_thread)),
        ]
        for patch in self.patches:
            patch.start()
        self.addCleanup(mock.patch.stopall)

    @staticmethod
    def inline_thread(target, args, name='', **kwargs):
        # The heartbeat loops until its run ends; run inline it would never return.
        if name.endswith('-heartbeat'):
            return SimpleNamespace(start=lambda: None)
        return SimpleNamespace(start=lambda: target(*args))

    def model(self, model_name, system, user):
        if system == wr.GLOSS_SYSTEM:
            return json.dumps({'glosses': [{'lemma': 'Νικόδημος', 'gloss': 'Conqueror of the People'}]}), {'input_tokens': 10, 'output_tokens': 5}
        answer = {'verses': [
            {'id': 'JN3_1', 'current': 'Nicodemus', 'new': 'Conqueror of the People', 'confidence': 'high',
             'edits': [{'find': 'Nicodemus,', 'replace': 'Conqueror of the People ("Nicodemus"),'}]},
            {'id': 'JN3_4', 'current': 'Nicodemus', 'new': 'Conqueror of the People', 'confidence': 'high',
             'edits': [{'find': '<span style="color: blue;">Nicodemus</span>', 'replace': '<span style="color: blue;">Conqueror of the People</span>'}]},
        ]}
        self.assertIn('⟦Νικόδημος(Nicodemus) N-NMS⟧', user)
        return json.dumps(answer), {'input_tokens': 100, 'output_tokens': 50}

    def start(self):
        with mock.patch.dict('search.paraphrase.PROVIDERS', {'openai': self.model}):
            return wr.start_run('3530', 'openai', 'gpt-x', 'Render as Conqueror of the People', must_contain='Conqueror of the People', username='matt')

    def test_whole_flow_apply_and_undo(self):
        run = self.start()
        state = wr.state('3530')
        self.assertEqual(state['run']['status'], 'done')
        self.assertEqual(state['run']['usage'], {'input_tokens': 110, 'output_tokens': 55})
        self.assertEqual([p['status'] for p in state['proposals']], ['change', 'change'])
        self.assertEqual(state['glosses']['glosses']['Νικόδημος']['gloss'], 'Conqueror of the People')

        wr.decide('3530', run['id'], 'JN3_1', 'approve')
        wr.decide('3530', run['id'], 'JN3_4', 'reject')
        # Someone edits John 3:1 between proposal and apply? Not yet: apply goes through.
        record = wr.apply('3530', run['id'], ['JN3_1', 'JN3_4'], [{'lemma': 'Νικόδημος', 'gloss': 'Conqueror of the People'}], 'delete', 'matt')
        self.assertEqual([v['verse_id'] for v in record['verses']], ['JN3_1'])
        self.assertIn('Conqueror of the People ("Nicodemus")', self.db.texts['JN3_1'])
        self.assertEqual(self.db.texts['JN3_4'], JN3_4)
        self.assertEqual(self.db.glosses[1][2], 'Conqueror of the People')
        self.assertEqual(self.config.mapping['Νικόδημος'], 'Conqueror of the People')

        undone = wr.undo('3530', record['id'], 'matt')
        self.assertEqual(undone['undo']['restored'], 1)
        self.assertEqual(self.db.texts['JN3_1'], JN3_1)
        self.assertEqual(self.db.glosses[1][2], 'Nicodemus')
        self.assertEqual(self.config.mapping['Νικόδημος'], 'Nicodemus')
        with self.assertRaises(wr.RewriteError):
            wr.undo('3530', record['id'], 'matt')

    def test_verse_edited_after_the_proposal_is_left_alone(self):
        run = self.start()
        wr.decide('3530', run['id'], 'JN3_1', 'approve')
        self.db.texts['JN3_1'] = JN3_1.replace('a name', 'a Name')
        record = wr.apply('3530', run['id'], ['JN3_1'], [], 'keep', 'matt')
        self.assertEqual(record['verses'], [])
        self.assertEqual(record['conflicts'], [{'verse_id': 'JN3_1', 'ref': 'John 3:1'}])
        self.assertIn('a Name', self.db.texts['JN3_1'])

    def test_own_edit_is_checked_and_used(self):
        run = self.start()
        bad = wr.decide('3530', run['id'], 'JN3_4', 'edit', html='<h5>Fathered From Above</h5>Conqueror is saying.')
        self.assertTrue(bad['errors'] == [] )
        broken = wr.decide('3530', run['id'], 'JN3_1', 'edit', html='No footnote any more.')
        self.assertIn('footnote markers', broken['errors'][0])
        record = wr.apply('3530', run['id'], ['JN3_1', 'JN3_4'], [], 'keep', 'matt')
        self.assertEqual([v['verse_id'] for v in record['verses']], ['JN3_4'])
        self.assertEqual(self.db.texts['JN3_4'], '<h5>Fathered From Above</h5>Conqueror is saying.')
        self.assertEqual(self.db.texts['JN3_1'], JN3_1)

    def test_nothing_approved(self):
        run = self.start()
        with self.assertRaises(wr.RewriteError):
            wr.apply('3530', run['id'], ['JN3_1'], [], 'delete', 'matt')

    def test_failed_batch_is_reported(self):
        def boom(*args):
            raise RuntimeError('quota')
        with mock.patch.dict('search.paraphrase.PROVIDERS', {'openai': boom}):
            wr.start_run('3530', 'openai', 'gpt-x', 'x', username='matt')
        state = wr.state('3530')
        self.assertEqual(state['progress']['failed'][0]['error'], 'RuntimeError: quota')
        self.assertEqual(state['proposals'], [])

    def orphan(self, run, batch_status='running', gloss_status='running', age=None):
        """Make the run look like its worker died: still 'running', heartbeat gone quiet."""
        stored = wr.get_run('3530')
        stored.update(status='running', finished=None, heartbeat=time.time() - (age or wr.ORPHAN_SECONDS + 5))
        wr._save_run(stored)
        key = wr.BATCH_KEY.format(run=run['id'], index=0)
        if batch_status != 'done':
            cache.set(key, {'status': batch_status, 'verses': cache.get(key)['verses']}, wr.TTL)
        cache.set(wr.GLOSS_KEY.format(run=run['id']), {'status': gloss_status}, wr.TTL)

    def test_run_whose_worker_died_is_finished_by_the_next_poll(self):
        run = self.start()
        self.orphan(run)
        calls = []
        def model(*args):
            calls.append(args[1] == wr.GLOSS_SYSTEM)
            return self.model(*args)
        with mock.patch.dict('search.paraphrase.PROVIDERS', {'openai': model}):
            state = wr.state('3530')
        self.assertEqual(state['run']['status'], 'done')
        self.assertEqual(state['run']['resumes'], 1)
        self.assertEqual(calls, [False, True])  # the unfinished batch, then the glosses
        self.assertEqual([p['status'] for p in state['proposals']], ['change', 'change'])
        self.assertEqual(state['glosses']['status'], 'done')
        wr.decide('3530', run['id'], 'JN3_1', 'approve')
        record = wr.apply('3530', run['id'], ['JN3_1'], [], 'keep', 'matt')
        self.assertEqual([v['verse_id'] for v in record['verses']], ['JN3_1'])

    def test_resume_redoes_only_what_is_missing(self):
        run = self.start()
        self.orphan(run, batch_status='done', gloss_status='running')
        calls = []
        def model(*args):
            calls.append(args[1] == wr.GLOSS_SYSTEM)
            return self.model(*args)
        with mock.patch.dict('search.paraphrase.PROVIDERS', {'openai': model}):
            state = wr.state('3530')
        self.assertEqual(calls, [True])
        self.assertEqual(state['run']['status'], 'done')

    def test_live_run_is_left_alone(self):
        run = self.start()
        self.orphan(run, age=5)
        with mock.patch.dict('search.paraphrase.PROVIDERS', {'openai': mock.Mock(side_effect=AssertionError)}):
            state = wr.state('3530')
        self.assertEqual(state['run']['status'], 'running')
        with self.assertRaises(wr.RewriteError):
            wr.apply('3530', run['id'], ['JN3_1'], [], 'keep', 'matt')

    def test_too_many_takeovers_ends_the_run_but_keeps_its_proposals(self):
        run = self.start()
        stored = wr.get_run('3530')
        stored['resumes'] = wr.MAX_RESUMES
        wr._save_run(stored)
        self.orphan(run, batch_status='done', gloss_status='done')
        state = wr.state('3530')
        self.assertEqual(state['run']['status'], 'failed')
        self.assertEqual(len(state['proposals']), 2)
        wr.decide('3530', run['id'], 'JN3_1', 'approve')
        self.assertEqual(len(wr.apply('3530', run['id'], ['JN3_1'], [], 'keep', 'matt')['verses']), 1)

    def test_only_one_worker_takes_over(self):
        run = self.start()
        self.orphan(run)
        cache.set(wr.LEASE_KEY.format(run=run['id']), 'other-worker', wr.ORPHAN_SECONDS)
        with mock.patch.dict('search.paraphrase.PROVIDERS', {'openai': mock.Mock(side_effect=AssertionError)}):
            state = wr.state('3530')
        self.assertEqual(state['run']['status'], 'running')
        self.assertNotIn('resumes', state['run'])
