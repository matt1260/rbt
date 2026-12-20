"""The Brenton column follows the Septuagint's numbering (search/brenton_versification.py)."""
from django.test import SimpleTestCase

from search.brenton_versification import brenton_label, brenton_reference


class BrentonReferenceTests(SimpleTestCase):
    def ref(self, book, chapter, verse, default):
        return brenton_reference(book, chapter, verse, default)

    def test_psalms_follow_the_septuagint_numbering(self):
        self.assertEqual(self.ref('Psalms', 82, 6, 'PSA'), ('PSA', '81', '6'))   # "Ye are gods"
        self.assertEqual(self.ref('Psalms', 82, 1, 'PSA'), ('PSA', '81', '1'))
        self.assertEqual(self.ref('Psalms', 10, 1, 'PSA'), ('PSA', '9', '22'))   # 9-10 are one psalm
        self.assertEqual(self.ref('Psalms', 115, 9, 'PSA'), ('PSA', '113', '17'))  # an unmarked run
        self.assertEqual(self.ref('Psalms', 116, 10, 'PSA'), ('PSA', '115', '1'))
        self.assertEqual(self.ref('Psalms', 147, 12, 'PSA'), ('PSA', '147', '1'))
        self.assertEqual(self.ref('Psalms', 8, 6, 'PSA'), ('PSA', '8', '6'))     # same numbers

    def test_exodus_22_reader_uses_english_numbers(self):
        self.assertEqual(self.ref('Exodus', 22, 1, 'EXO'), ('EXO', '21', '37'))
        self.assertEqual(self.ref('Exodus', 22, 9, 'EXO'), ('EXO', '22', '8'))
        self.assertEqual(self.ref('Exodus', 22, 28, 'EXO'), ('EXO', '22', '27'))  # "revile the gods"
        self.assertEqual(self.ref('Exodus', 20, 16, 'EXO'), ('EXO', '20', '16'))  # after the reordered commandments

    def test_brenton_edition_shifts(self):
        self.assertEqual(self.ref('Malachi', 4, 4, 'MAL'), ('MAL', '4', '6'))     # "Remember the law of Moses"
        self.assertEqual(self.ref('Proverbs', 30, 1, 'PRO'), ('PRO', '24', '22f'))
        self.assertEqual(self.ref('Proverbs', 31, 1, 'PRO'), ('PRO', '24', '54'))
        self.assertEqual(self.ref('Nehemiah', 1, 1, None), ('EZR', '11', '1'))   # 2 Esdras 11
        self.assertEqual(self.ref('Daniel', 4, 1, 'DAG'), ('DAG', '4', '4'))

    def test_rearranged_and_missing_verses(self):
        self.assertEqual(self.ref('Jeremiah', 25, 15, 'JER'), ('JER', '32', '15'))
        self.assertEqual(self.ref('Jeremiah', 39, 3, 'JER'), ('JER', '46', '3'))
        self.assertIsNone(self.ref('Jeremiah', 33, 15, 'JER'))  # not in the Septuagint

    def test_catss_division_quirks_keep_the_reader_numbers(self):
        self.assertEqual(self.ref('Joshua', 22, 22, 'JOS'), ('JOS', '22', '22'))
        self.assertEqual(self.ref('Lamentations', 1, 20, 'LAM'), ('LAM', '1', '20'))
        self.assertEqual(self.ref('Genesis', 1, 1, 'GEN'), ('GEN', '1', '1'))

    def test_unknown_books_and_bad_numbers(self):
        self.assertIsNone(self.ref('John', 1, 1, None))
        self.assertEqual(self.ref('Genesis', '1', '1', 'GEN'), ('GEN', '1', '1'))
        self.assertEqual(self.ref('Genesis', 'x', '1', 'GEN'), ('GEN', 'x', '1'))

    def test_label_names_a_different_reference(self):
        self.assertEqual(brenton_label('Psalms', ('PSA', '81', '6'), 'PSA', 82, 6), '81:6')
        self.assertEqual(brenton_label('Nehemiah', ('EZR', '11', '1'), None, 1, 1), '2 Esdras 11:1')
        self.assertEqual(brenton_label('Genesis', ('GEN', '1', '1'), 'GEN', '1', '1'), '')


class EnglishReferenceTests(SimpleTestCase):
    """Smith and LITV use the English numbers; the reader follows the Hebrew."""

    def test_psalm_titles(self):
        from search.english_versification import english_reference
        self.assertEqual(english_reference('Psalms', 3, 1), ('3', '1'))    # the title, inside English 3:1
        self.assertEqual(english_reference('Psalms', 3, 2), ('3', '1'))
        self.assertEqual(english_reference('Psalms', 8, 5), ('8', '4'))    # "What is man"
        self.assertEqual(english_reference('Psalms', 51, 3), ('51', '1'))  # two title verses
        self.assertEqual(english_reference('Psalms', 82, 6), ('82', '6'))  # no title verse

    def test_chapter_boundaries(self):
        from search.english_versification import english_reference
        self.assertEqual(english_reference('Hosea', 12, 1), ('11', '12'))
        self.assertEqual(english_reference('Hosea', 2, 1), ('1', '10'))
        self.assertEqual(english_reference('Daniel', 4, 1), ('4', '4'))
        self.assertEqual(english_reference('Exodus', 7, 26), ('8', '1'))
        self.assertEqual(english_reference('Exodus', 8, 1), ('8', '5'))
        self.assertEqual(english_reference('Genesis', 32, 1), ('31', '55'))
        self.assertEqual(english_reference('1 Chronicles', 6, 1), ('6', '16'))

    def test_chapters_the_reader_already_numbers_the_english_way(self):
        from search.english_versification import english_reference
        self.assertEqual(english_reference('Exodus', 22, 9), ('22', '9'))
        self.assertEqual(english_reference('Joel', 3, 1), ('3', '1'))
        self.assertEqual(english_reference('Malachi', 4, 1), ('4', '1'))
        self.assertEqual(english_reference('Isaiah', 9, 1), ('9', '1'))
        self.assertEqual(english_reference('John', 1, 1), ('1', '1'))

    def test_note(self):
        from search.english_versification import english_note
        self.assertIn('Eng. 8:4', english_note('Psalms', 8, 5))
        self.assertEqual(english_note('Genesis', 1, 1), '')


class OtherNumberingTests(SimpleTestCase):
    """The verse page's "English 12:10" / "Hebrew 22:1" badge and the picker's English mode."""

    def test_badge(self):
        from search.english_versification import other_numbering
        self.assertEqual(other_numbering('Hosea', 12, 11)['ref'], '12:10')
        self.assertEqual(other_numbering('Hosea', 12, 11)['system'], 'English')
        self.assertEqual(other_numbering('Exodus', 22, 2), {
            'system': 'Hebrew', 'ref': '22:1',
            'note': 'The Hebrew text numbers this verse 22:1; here the reader follows the English numbering.'})
        self.assertEqual(other_numbering('Malachi', 4, 1)['ref'], '3:19')
        self.assertIsNone(other_numbering('Genesis', 1, 1))
        self.assertIsNone(other_numbering('Hosea', 'x', 1))

    def test_hebrew_reference(self):
        from search.english_versification import hebrew_reference
        # reader (English-numbered in these four places) -> Hebrew
        for (book, c, v), hebrew in [(('Exodus', 22, 1), (21, 37)), (('Exodus', 22, 31), (22, 30)),
                                     (('Isaiah', 9, 1), (8, 23)), (('Isaiah', 9, 21), (9, 20)),
                                     (('Joel', 2, 32), (3, 5)), (('Joel', 3, 21), (4, 21)),
                                     (('Malachi', 4, 6), (3, 24)), (('Hosea', 12, 11), (12, 11))]:
            self.assertEqual(hebrew_reference(book, c, v), hebrew)

    def test_picker_english_data(self):
        from search.management.commands.build_bible_index import _english
        hosea = _english('Hosea', [9, 25, 5, 19, 15, 11, 16, 14, 17, 15, 11, 15, 15, 10])
        self.assertEqual(hosea['e']['12:10'], '12:11')
        self.assertEqual(hosea['e']['11:12'], '12:1')
        self.assertEqual(hosea['ev'][10:], [12, 14, 16, 9])
        self.assertEqual(_english('Genesis', [31, 25]), {})
