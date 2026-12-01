"""The RBT's own lexicon entries, shown above Strong's on the lexicon page.

Kept in code rather than the database: there are only a few, they change with the
studies that define them, and migrations don't run on production.
"""

ET_STUDY_URL = (
    'https://www.realbible.tech/on-the-etymological-and-philosophical-semantics-of-'
    '%ce%b1%e1%bd%90%cf%84%cf%8c%cf%82-and-%d7%90%d7%aa-as-self/'
)

_ET_DEFINITION = (
    'The operator of self. The relation of a self to itself, in which origin and completion '
    'are held in living correspondence: <span class="lex-hebrew-inline">א</span> : '
    '<span class="lex-hebrew-inline">ת</span> = 1 : 1, the first letter to the last. Placed '
    'before a word or carrying a pronoun, it sets what follows in its own ratio: the beginning '
    'bringing forth its completion and the completion revealing its beginning. It marks the '
    'self that differentiates, begets, is named and is recognized without ceasing to be one '
    '(Genesis 1:1; 4:18; 5:4; 17:5).'
)

RBT_ENTRIES = {
    'H853': {
        'rendering': 'selfwise',
        'definition_html': _ET_DEFINITION,
        'usage': [
            'Selfwise: in the operative proportion of self to self, wherein origin and completion '
            'constitute one living whole.',
            'Before a noun: “selfwise the earth,” “selfwise Seth.”',
            'With a pronoun suffix: selfwise myself, yourself, himself, herself, ourselves, '
            'yourselves, themselves.',
            'In the interlinear: את-selfwise.',
            'Formerly rendered “self eternal.”',
        ],
        'note': 'Gesenius (Hebrew Grammar §117a, note 3): “originally a substantive, meaning '
                'essence, substance, self … stands for the pronoun ipse, αὐτός.”',
        'study_url': ET_STUDY_URL,
        'study_title': 'αὐτός and אֵת: The Self as Identity and the Self as Operation',
    },
    'H854': {
        'rendering': 'selfwise',
        'definition_html': (
            'The preposition “with,” read in the RBT as the same operator as '
            '<span class="lex-hebrew-inline">אֵת</span> (H853): what is “with” a self is held '
            'in relation to it. <span class="lex-hebrew-inline">מֵאֵת</span> is “from selfwise.”'
        ),
        'usage': ['With a pronoun suffix: selfwise himself, selfwise myself, and so on.'],
        'note': '',
        'study_url': ET_STUDY_URL,
        'study_title': 'αὐτός and אֵת: The Self as Identity and the Self as Operation',
    },
    'H855': {
        'rendering': 'plowshare',
        'definition_html': (
            'An iron blade that opens the ground for the seed. Five occurrences, all set against '
            'the sword or sharpening: 1 Samuel 13:20–21, Isaiah 2:4, Micah 4:3, Joel 3:10. '
            'Spelled like <span class="lex-hebrew-inline">אֵת</span> (H853), the operator of '
            'self; the RBT reads the two as corresponding in operation, not as sharing a root.'
        ),
        'usage': [],
        'note': '',
        'study_url': ET_STUDY_URL,
        'study_title': 'αὐτός and אֵת: The Self as Identity and the Self as Operation',
    },
}


def rbt_entry(strong_number):
    """The RBT entry for a Strong's number such as 'H853', or None."""
    return RBT_ENTRIES.get((strong_number or '').upper())
