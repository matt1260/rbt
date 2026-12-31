"""Interlinear words the RBT's Greek text lacks are found word by word (search/greek_variants.py)."""
import re

from django.test import SimpleTestCase

from search import greek_variants as gv
from search.greek_variants import (
    bracket_spans, compare_texts_url, compare_verse, compare_with_rbt_text, double_bracket_verses,
    edition_label, matched_words, na27_additions, splice_rbt_words, tagnt_reading, verse_variants,
)
from search.greek_wh_tagging import WhTagger, parse_tagnt, transliterate


class CompareWithRbtTextTests(SimpleTestCase):
    def compare(self, words, text, prev='', next_=''):
        return compare_with_rbt_text(words.split(), text, prev, next_)

    def test_acts_2_44(self):
        absent, notes = self.compare(
            'Πάντες δὲ οἱ ‹πιστεύοντες ἦσαν› ἐπὶ τὸ αὐτὸ ‹καὶ› εἶχον ἅπαντα κοινά',
            'πάντες δὲ οἱ πιστεύσαντες ἐπὶ τὸ αὐτὸ εἶχον ἅπαντα κοινά,')
        self.assertEqual([i for i, a in enumerate(absent) if a], [3, 4, 8])
        self.assertEqual(notes, [
            'πιστεύοντες ἦσαν: the SBL Greek NT reading; the RBT text has πιστεύσαντες',
            'καὶ: the SBL Greek NT reading; not in the RBT text',
        ])

    def test_spelling_is_not_a_variant(self):
        for ours, theirs in [('Δαυὶδ', 'Δαυείδ'), ('οὕτως', 'οὕτω'), ('ἀπ’', 'ἀπὸ'),
                             ('συμβαλεῖν', 'συνβαλεῖν'), ('τέσσαρα', 'τέσσερα'), ('κεραία', 'κερέα')]:
            absent, notes = self.compare(f'καὶ {ours} λέγει', f'καὶ {theirs} λέγει')
            self.assertEqual(notes, [], ours)

    def test_another_form_is_a_variant(self):
        _absent, notes = self.compare('καὶ ἤκουον αὐτοῦ', 'καὶ ἤκουσεν αὐτοῦ')
        self.assertEqual(len(notes), 1)

    def test_word_order_is_not_a_variant(self):   # Rom 8:14
        _absent, notes = self.compare('οὗτοι υἱοί εἰσιν ⇔ Θεοῦ', 'οὗτοι υἱοὶ θεοῦ εἰσίν.')
        self.assertEqual(notes, [])

    def test_words_of_the_next_verse_are_not_a_variant(self):   # Rom 7:9-10
        _absent, notes = self.compare(
            'ἡ ἁμαρτία ἀνέζησεν ἐγὼ δὲ ἀπέθανον', 'ἡ ἁμαρτία ἀνέζησεν,',
            next_='ἐγὼ δὲ ἀπέθανον, καὶ εὑρέθη μοι')
        self.assertEqual(notes, [])

    def test_verse_missing_from_the_rbt_text(self):   # Acts 8:37
        absent, notes = self.compare('{εἰπε δὲ ὁ Φίλιππος}', '')
        self.assertTrue(all(absent))
        self.assertEqual(notes, ['This verse is not in the RBT Greek text; it comes from the Textus Receptus'])

    def test_differently_numbered_verse_is_left_alone(self):   # Mat 23:13 / 23:14
        absent, notes = self.compare('κλείετε τὴν βασιλείαν τῶν οὐρανῶν ἔμπροσθεν τῶν ἀνθρώπων',
                                     'κατεσθίετε τὰς οἰκίας τῶν χηρῶν καὶ προφάσει μακρὰ προσευχόμενοι')
        self.assertEqual((absent, notes), ([None] * 8, []))


class RbtWordsTests(SimpleTestCase):
    """The RBT text's own words go into the column (compare_verse, splice_rbt_words)."""

    def test_changed_reading_is_supplied_before_the_replaced_word(self):   # John 19:39
        words = 'φέρων μίγμα σμύρνης'.split()
        absent, notes, supplied = compare_verse(words, 'φέρων ἕλιγμα σμύρνης')
        self.assertEqual(notes, ['μίγμα: Nestle 1904 reading; the RBT text has ἕλιγμα'])
        self.assertEqual(supplied, [(1, ['ἕλιγμα'], 0)])
        self.assertEqual([bool(a) for a in absent], [False, True, False])

    def test_omission_supplies_nothing(self):
        _absent, _notes, supplied = compare_verse('καὶ ‹καὶ› εἶχον'.split(), 'καὶ εἶχον')
        self.assertEqual(supplied, [])

    def test_word_the_interlinear_lacks(self):
        _absent, notes, supplied = compare_verse('ὁ λέγει αὐτοῖς'.split(), 'ὁ δὲ λέγει αὐτοῖς')
        self.assertEqual(supplied, [(1, ['δὲ'], 0)])
        self.assertIn('missing from the interlinear', notes[0])

    def test_word_in_the_next_verses_interlinear_is_not_supplied(self):
        _absent, _notes, supplied = compare_verse(
            'ἡ ἁμαρτία ἀνέζησεν'.split(), 'ἡ ἁμαρτία ἀνέζησεν, ἐγὼ δὲ ἀπέθανον',
            next_words='ἐγὼ δὲ ἀπέθανον καὶ'.split())
        self.assertEqual(supplied, [])

    def test_splice(self):
        entry = {'notes': ['μίγμα: Nestle 1904 reading; the RBT text has ἕλιγμα'],
                 'words': {'02': 0},
                 'supplied': [{'before': '02', 'note': 0, 'words': [{'lemma': 'ἕλιγμα'}]}]}
        column = splice_rbt_words([{'seq': '01', 'lemma': 'φέρων'}, {'seq': '02', 'lemma': 'μίγμα'},
                                   {'seq': '03', 'lemma': 'σμύρνης'}], entry)
        self.assertEqual([(w['lemma'], w['kind'], w['group']) for w in column], [
            ('φέρων', 'text', None), ('ἕλιγμα', 'rbt', 0), ('μίγμα', 'variant', 0),
            ('σμύρνης', 'text', None)])
        self.assertEqual(column[2]['edition'], 'Nestle 1904')

    def test_edition_label(self):
        self.assertEqual(edition_label('καὶ: the SBL Greek NT reading; not in the RBT text'), 'SBL')
        self.assertEqual(edition_label(
            'Ἀμιναδὰβ: the reading of NA27/UBS4, SBL, Tyndale House, Tregelles, the Textus Receptus '
            'and the Byzantine text; not in the RBT text'), 'NA27 · SBL · TR +3')
        self.assertEqual(edition_label('καὶ: the reading of the Textus Receptus and the Byzantine '
                                       'text; not in the RBT text'), 'TR · Byz')
        self.assertEqual(edition_label('This verse is not in the RBT Greek text; it comes from '
                                       'the Textus Receptus'), 'Textus Receptus')


class Na27WordsTests(SimpleTestCase):
    """Words NA27/UBS4 add to Westcott-Hort, kept in [ ] in the RBT text, are labelled."""

    @staticmethod
    def tagnt(words):
        return [{'greek': w, 'wh': wh, 'main': True} for w, wh in words]

    def test_bracket_spans(self):
        self.assertEqual(bracket_spans('ὁ [Ἰησοῦς] καὶ [τὸ αὐτὸ], [[καὶ]] [παρ]ἀκολουθήσει'),
                         [[1], [3, 4], [6]])

    def test_addition_against_westcott_horts_own_brackets(self):
        # Mat 27:16 [Ἰησοῦν] is in NA27 but not WH; 1Co 7:5 [ἂν] is WH's own doubtful word
        found = na27_additions('λεγόμενον [Ἰησοῦν] Βαραββᾶν.', self.tagnt(
            [('λεγόμενον', True), ('Ἰησοῦν', False), ('Βαραββᾶν', True)]))
        self.assertEqual(found, [([1], '[Ἰησοῦν]')])
        self.assertEqual(na27_additions('μήτι [ἂν] ἐκ', self.tagnt(
            [('μήτι', True), ('ἂν', True), ('ἐκ', True)])), [])

    def test_partial_word_keeps_its_brackets(self):   # Mar 16:17
        found = na27_additions('[παρ]ἀκολουθήσει ταῦτα,', self.tagnt(
            [('παρακολουθήσει', False), ('ἀκολουθήσει', True), ('ταῦτα', True)]))
        self.assertEqual(found, [([0], '[παρ]ἀκολουθήσει')])

    def test_matched_words(self):
        self.assertEqual(matched_words('ὁ Ἰησοῦς λέγει'.split(), 'ὁ [Ἰησοῦς] λέγει'),
                         {0: 0, 1: 1, 2: 2})

    def test_splice_labels_the_word(self):
        entry = {'notes': ['[Ἰησοῦν]: not in Westcott-Hort'], 'words': {}, 'na27': {'02': 0}}
        column = splice_rbt_words([{'seq': '01', 'lemma': 'λεγόμενον'}, {'seq': '02', 'lemma': 'Ἰησοῦν'}],
                                  entry)
        self.assertEqual([(w['kind'], w['na27'], w['note']) for w in column],
                         [('text', False, None), ('text', True, '[Ἰησοῦν]: not in Westcott-Hort')])

    def test_built_table(self):
        self.assertEqual(verse_variants('Luk.3.33')['na27'], {'01': 0, '02': 0})   # Amminadab
        self.assertIn('the reading of NA27/UBS4', verse_variants('Joh.19.39')['notes'][0])
        entry = verse_variants('Mat.27.16')
        self.assertEqual(entry['na27'], {'07': 0})
        self.assertIn('[Ἰησοῦν]: not in Westcott-Hort', entry['notes'][0])
        self.assertIsNone(verse_variants('Php.2.26'))       # WH's own [ἰδεῖν]


class TagntReadingTests(SimpleTestCase):
    """A faded reading is named from the editions STEPBible's TAGNT finds it in."""
    ALL = {'NA28', 'NA27', 'Tyn', 'SBL', 'Treg', 'TR', 'Byz'}

    def word(self, greek, editions):
        return {'greek': greek, 'wh': 'WH' in editions, 'main': True, 'editions': set(editions)}

    def test_reading_of_every_edition_but_westcott_hort(self):   # Luke 3:33
        tagnt = [self.word('τοῦ', self.ALL | {'WH'}), self.word('Ἀμιναδὰβ', self.ALL),
                 self.word('τοῦ', self.ALL), self.word('Ἀδμὶν', {'NA27', 'WH'})]
        self.assertEqual(tagnt_reading(['τοῦ', 'Ἀμιναδὰβ'], tagnt, 0, 4),
                         'NA27/UBS4, SBL, Tyndale House, Tregelles, the Textus Receptus and the '
                         'Byzantine text')

    def test_each_word_in_its_own_place(self):   # 1Th 1:5: two ἐν, only the second in SBL
        tagnt = [self.word('ἐν', self.ALL - {'SBL'}), self.word('πληροφορίᾳ', self.ALL | {'WH'}),
                 self.word('οἷοι', self.ALL | {'WH'}), self.word('ἐν', self.ALL)]
        self.assertNotIn('SBL', tagnt_reading(['ἐν'], tagnt, 0, 4))
        self.assertIn('SBL', tagnt_reading(['ἐν'], tagnt, 3, 4))

    def test_word_only_nestle_has(self):
        self.assertIsNone(tagnt_reading(['οὖν'], [self.word('δὲ', self.ALL | {'WH'})]))


class TaggingTests(SimpleTestCase):
    TAGNT = [
        'Jhn.19.39#14=NK(O)\tμίγμα (migma)\ta mixture\tG3395=N-ASN\tμίγμα=mixture\t'
        'NA28+NA27+Tyn+SBL+Treg+TR+Byz\tἕλιγμα (O=heligma) a wrapping - G9993=N-ASN in: WH\n',
        'Jhn.19.39#15=NKO\tσμύρνης (smurnēs)\tof myrrh\tG4666=N-GSF\tσμύρνα=myrrh\t'
        'NA28+NA27+Tyn+SBL+WH+Treg+TR+Byz\t\n',
    ]
    ROWS = [('Joh.19.39', '3395', 'migma', 'μίγμα', 'a mixture', 'N-ANS', 'Noun - Accusative Neuter Singular'),
            ('Joh.19.39', '4666', 'smyrnēs', 'σμύρνης', 'of myrrh', 'N-GFS', 'Noun - Genitive Feminine Singular'),
            ('Mat.1.9', '881', 'Achaz', 'Ἄχαζ', 'Ahaz', 'N-AMS', 'Noun - Accusative Masculine Singular')]

    def test_parse(self):
        verse = parse_tagnt(self.TAGNT)['Joh.19.39']
        self.assertEqual([(w['greek'], w['strongs'], w['wh']) for w in verse],
                         [('μίγμα', '3395', False), ('ἕλιγμα', '9993', True), ('σμύρνης', '4666', True)])

    def test_word_from_tagnt(self):
        tagger = WhTagger(self.ROWS, parse_tagnt(self.TAGNT))
        word = tagger.tag('Joh.19.39', 'ἕλιγμα')
        self.assertEqual((word['strongs'], word['english'], word['morph'], word['source']),
                         ('9993', 'a wrapping', 'N-ANS', 'tagnt'))
        # TAGNT's N-ASN -> the interlinear's N-ANS, learnt from μίγμα, which both have
        self.assertEqual(word['morph_desc'], 'Noun - Accusative Neuter Singular')

    def test_word_from_the_interlinear(self):
        tagger = WhTagger(self.ROWS, parse_tagnt(self.TAGNT))
        self.assertEqual(tagger.tag('Joh.19.39', 'σμύρνης')['english'], 'of myrrh')

    def test_form_with_two_parsings_takes_the_verses_own(self):   # Luke 12:20 αἰτοῦσιν
        participle = ('154', 'aitousin', 'αἰτοῦσιν', 'those who are asking for', 'V-PPA-DMP',
                      'Verb - Present Participle Active - Dative Masculine Plural')
        indicative = ('154', 'aitousin', 'αἰτοῦσιν', 'they are asking for', 'V-PIA-3P',
                      'Verb - Present Indicative Active - 3rd Person Plural')
        rows = [('Mat.7.11',) + participle, ('Luk.11.13',) + participle, ('1Co.1.22',) + indicative]
        tagnt = parse_tagnt([
            'Mat.7.11#25=NKO\tαἰτοῦσιν (aitousin)\tasking\tG0154=V-PAP-DPM\tαἰτέω=to ask\t'
            'NA28+NA27+Tyn+SBL+WH+Treg+TR+Byz\t\n',
            'Luk.12.20#13=NK(o)\tἀπαιτοῦσιν (apaitousin)\tis required\tG0523=V-PAI-3P\t'
            'ἀπαιτέω=to demand\tNA28+NA27+SBL+TR+Byz\t'
            'αἰτοῦσιν (o=aitousin) is requested - G0154=V-PAI-3P in: Tyn+WH+Treg\n',
            '1Co.1.22#05=NKO\tαἰτοῦσιν (aitousin)\task for\tG0154=V-PAI-3P\tαἰτέω=to ask\t'
            'NA28+NA27+Tyn+SBL+WH+Treg+TR+Byz\t\n',
        ])
        tagger = WhTagger(rows, tagnt)
        # the participle is the commoner entry, but Luke 12:20 has the indicative
        word = tagger.tag('Luk.12.20', 'αἰτοῦσιν')
        self.assertEqual((word['morph'], word['english'], word['source']),
                         ('V-PIA-3P', 'they are asking for', 'interlinear'))
        self.assertEqual(tagger.tag('Mat.7.11', 'αἰτοῦσιν')['morph'], 'V-PPA-DMP')

    def test_spelling_takes_the_replaced_words_tags(self):   # Mat 1:9 Ἄχαζ / Ἄχας
        tagger = WhTagger(self.ROWS, {})
        replaced = ('881', 'Achaz', 'Ahaz', 'N-AMS', 'Noun - Accusative Masculine Singular')
        word = tagger.tag('Mat.1.9', 'Ἄχας', [replaced], replaced)
        self.assertEqual((word['strongs'], word['english'], word['translit'], word['source']),
                         ('881', 'Ahaz', 'Achas', 'counterpart'))

    def test_transliterate(self):
        for greek, latin in [('ὑμῖν', 'hymin'), ('υἱὸς', 'huios'), ('ἄγγελος', 'angelos'),
                             ('ῥῆμα', 'rhēma'), ('ἁλεεῖς', 'haleeis'), ('Χριστοῦ', 'Christou')]:
            self.assertEqual(transliterate(greek), latin)


class DoubleBracketTests(SimpleTestCase):
    def test_passage_and_part_of_a_verse(self):
        marked = double_bracket_verses([
            ('Mar.16.8', 'ἐφοβοῦντο γάρ.'),
            ('Mar.16.9', '[[Ἀναστὰς δὲ πρωὶ'),
            ('Mar.16.10', 'ἐκείνη πορευθεῖσα'),
            ('Mar.16.20', 'ἐξελθόντες ἐκήρυξαν.]]'),
            ('Luk.24.6', '[[οὐκ ἔστιν ὧδε, ἀλλὰ ἠγέρθη.]] μνήσθητε ὡς'),
        ])
        self.assertEqual(sorted(marked), ['Luk.24.6', 'Mar.16.10', 'Mar.16.20', 'Mar.16.9'])
        self.assertIn('print this', marked['Mar.16.10'])
        self.assertIn('“οὐκ ἔστιν ὧδε ἀλλὰ ἠγέρθη”', marked['Luk.24.6'])


class TableTests(SimpleTestCase):
    def test_built_table(self):
        entry = verse_variants('Act.2.44')
        self.assertEqual(entry['words'], {'04': 0, '05': 0, '09': 1})
        self.assertIn('Textus Receptus', verse_variants('1Jo.5.7')['notes'][0])
        self.assertIsNone(verse_variants('Rom.7.9'))
        supplied = verse_variants('Joh.19.39')['supplied']
        self.assertEqual([(g['before'], [w['lemma'] for w in g['words']]) for g in supplied],
                         [('13', ['ἕλιγμα'])])

    def test_compare_url(self):
        self.assertEqual(compare_texts_url('1 Corinthians', 13, 4),
                         'https://biblehub.com/texts/1_corinthians/13-4.htm')


class GreekTextHtmlTests(SimpleTestCase):
    NA27 = {'notes': [gv.NA27_NOTE.format(words='[Ἰησοῦν]')], 'words': {}}

    def plain(self, html):
        return re.sub(r' title="[^"]*"', '', html)

    def test_na27_addition_and_wh_doubt(self):
        html, kinds = gv.greek_text_html('λεγόμενον [Ἰησοῦν] Βαραββᾶν [ἂν].', self.NA27)
        self.assertEqual(self.plain(html), 'λεγόμενον <span class="gk-na27">[Ἰησοῦν]</span> Βαραββᾶν '
                                           '<span class="gk-wh">[ἂν]</span>.')
        self.assertEqual(kinds, ['na27', 'wh'])

    def test_no_brackets(self):
        self.assertEqual(gv.greek_text_html('ἀσπάσασθε Ἀνδρόνικον', None), ('ἀσπάσασθε Ἀνδρόνικον', []))

    def test_double_brackets(self):
        html, kinds = gv.greek_text_html('[[οὐκ ἔστιν ὧδε.]] μνήσθητε', {'notes': ['x']})
        self.assertEqual(self.plain(html), '<span class="gk-whh">[[οὐκ ἔστιν ὧδε.]]</span> μνήσθητε')
        self.assertEqual(kinds, ['whh'])
        # closes a passage opened in an earlier verse
        html, kinds = gv.greek_text_html('σημείων.]] τέλος', None)
        self.assertEqual(self.plain(html), '<span class="gk-whh">σημείων.]]</span> τέλος')
        # wholly inside one (Mark 16:12): no brackets of its own, known from the verse note
        html, kinds = gv.greek_text_html('Μετὰ δὲ ταῦτα', {'notes': [gv.DOUBLE_BRACKET_NOTE]})
        self.assertEqual(self.plain(html), '<span class="gk-whh">Μετὰ δὲ ταῦτα</span>')
        self.assertEqual(kinds, ['whh_inside'])

    def test_partial_word_and_escaping(self):
        entry = {'notes': [gv.NA27_NOTE.format(words='[παρ]ἀκολουθήσει')]}
        html, _ = gv.greek_text_html("[παρ]ἀκολουθήσει ἐπ' <b>", entry)
        self.assertEqual(self.plain(html), '<span class="gk-na27">[παρ]</span>ἀκολουθήσει ἐπ&#x27; &lt;b&gt;')
