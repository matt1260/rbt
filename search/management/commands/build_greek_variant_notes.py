"""
Build search/data/greek_variant_notes.json: for each NT verse, the interlinear words the Greek text
the RBT translates (Westcott-Hort) lacks, with a note per variant; the Westcott-Hort words that
stand in the column in their place, tagged (search/greek_wh_tagging.py); and a note on passages
Westcott-Hort print in double brackets [[ ]]. See search/greek_variants.py for how words are matched.

    python manage.py build_greek_variant_notes --tagnt "TAGNT Mat-Jhn ….txt" "TAGNT Act-Rev ….txt"
                                               [--report FILE.tsv]

The two TAGNT files come from STEPBible (CC BY 4.0):
https://github.com/STEPBible/STEPBible-Data/tree/master/Translators%20Amalgamated%20OT%2BNT

Rebuild after changing new_testament.nt.versetext or the interlinear's Greek words.
"""
import csv
import json
from collections import Counter, defaultdict

from django.core.management.base import BaseCommand
from django.db import connection

from search.greek_variants import (
    NA27_NOTE, TABLE_PATH, _key, _spelling, compare_verse, double_bracket_verses, matched_words,
    na27_additions,
)
from search.greek_wh_tagging import WhTagger, parse_tagnt

NT_BOOKS = ('Mat Mar Luk Joh Act Rom 1Co 2Co Gal Eph Php Col 1Th 2Th 1Ti 2Ti Tit Phm Heb Jam '
            '1Pe 2Pe 1Jo 2Jo 3Jo Jud Rev').split()


class Command(BaseCommand):
    help = 'Build search/data/greek_variant_notes.json (NT interlinear words not in the RBT text).'

    def add_arguments(self, parser):
        parser.add_argument('--tagnt', nargs='+', required=True,
                            help="STEPBible's two TAGNT files (Mat-Jhn and Act-Rev).")
        parser.add_argument('--report', help='Write every note to this TSV for review.')

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute('SELECT book, chapter, startverse, versetext FROM new_testament.nt')
            texts = {f'{b}.{c}.{v}': t for b, c, v, t in cursor.fetchall()}
            cursor.execute('SELECT verse, strongs, translit, lemma, english, morph, morph_desc '
                           'FROM rbt_greek.strongs_greek ORDER BY id')
            rows = cursor.fetchall()
        words = defaultdict(list)                # 'Act.2.44' -> [('04', '‹πιστεύοντες'), ...]
        details = {}                             # 'Act.2.44-04' -> (strongs, translit, english, morph, morph_desc)
        tagger_rows = []
        for token, strongs, translit, lemma, english, morph, desc in rows:
            ref, seq = token.rsplit('-', 1)
            words[ref].append((seq, lemma))
            details[token] = (strongs, translit, english, morph, desc)
            tagger_rows.append((ref, strongs, translit, lemma, english, morph, desc))

        tagnt = {}
        for path in options['tagnt']:
            with open(path, encoding='utf-8-sig') as fh:
                for ref, found in parse_tagnt(fh).items():
                    tagnt.setdefault(ref, []).extend(found)
        tagger = WhTagger(tagger_rows, tagnt)

        def order(ref):
            book, chapter, verse = ref.split('.')
            return (NT_BOOKS.index(book) if book in NT_BOOKS else 99, int(chapter), int(verse))

        refs = sorted(set(texts) | set(words), key=order)
        bracketed = double_bracket_verses([(r, texts.get(r)) for r in refs])

        table = {}
        report = []
        faded = 0
        na27_words = 0
        unplaced = []                            # NA27/UBS4 words not found in the column
        sources = Counter()
        for n, ref in enumerate(refs):
            prev_ref = refs[n - 1] if n else None
            next_ref = refs[n + 1] if n + 1 < len(refs) else None
            verse_words = words.get(ref, [])
            seqs = [s for s, _w in verse_words]
            absent, notes, supplied = compare_verse(
                [w for _s, w in verse_words], texts.get(ref),
                texts.get(prev_ref, ''), texts.get(next_ref, ''),
                [w for _s, w in words.get(prev_ref, [])], [w for _s, w in words.get(next_ref, [])],
                tagnt.get(ref))
            entry_words = {seq: notes.index(note) for seq, note in zip(seqs, absent) if note}
            faded += len(entry_words)
            entry_supplied = []
            for i, wh_words, note in supplied:
                replaced = [details[f'{ref}-{seq}'] for seq, _w in verse_words
                            if entry_words.get(seq) == note]
                one_for_one = len(replaced) == len(wh_words)
                tagged = [tagger.tag(ref, w, replaced, replaced[k] if one_for_one else None)
                          for k, w in enumerate(wh_words)]
                sources.update(t['source'] for t in tagged)
                entry_supplied.append({
                    'before': seqs[i] if i < len(seqs) else '',     # '' = after the last word
                    'note': note,
                    'words': tagged,
                })
                report.extend((ref, f'  WH word {t["lemma"]}: {t["source"]} {t["strongs"]} '
                                    f'{t["morph"]} "{t["english"]}"') for t in tagged)
            # Words NA27/UBS4 add to Westcott-Hort, kept in [ ] in the RBT text: labelled where
            # they stand in the column (TAGNT tells them from Westcott-Hort's own [ ]).
            entry_na27 = {}
            text = texts.get(ref)
            additions = na27_additions(text, tagnt.get(ref, [])) if text and tagnt.get(ref) else []
            if additions:
                notes = list(notes)
                text_words = [w for w in text.split() if _key(w)]
                column_at = {j: i for i, j in matched_words([w for _s, w in verse_words], text).items()}
                supplied_words = [w for group in entry_supplied for w in group['words']]
                for span, shown in additions:
                    notes.append(NA27_NOTE.format(words=shown))
                    na27_words += len(span)
                    for j in span:
                        key = _spelling(_key(text_words[j]))
                        i = column_at.get(j)
                        if i is None:                # in another place (Mar 16:17 word order)
                            paired = set(column_at.values())
                            i = next((k for k, (_s, w) in enumerate(verse_words)
                                      if k not in paired and _spelling(_key(w)) == key), None)
                        if i is not None and seqs[i] not in entry_words:
                            entry_na27[seqs[i]] = len(notes) - 1
                            continue
                        for w in supplied_words:
                            if 'na27' not in w and _spelling(_key(w['lemma'])) == key:
                                w['na27'] = len(notes) - 1
                                break
                        else:
                            unplaced.append((ref, text_words[j]))
            if ref in bracketed:
                notes = notes + [bracketed[ref]]
            if notes:
                table[ref] = {'notes': notes, 'words': entry_words}
                if entry_supplied:
                    table[ref]['supplied'] = entry_supplied
                if entry_na27:
                    table[ref]['na27'] = entry_na27
                report.extend((ref, note) for note in notes)

        with open(TABLE_PATH, 'w', encoding='utf-8') as fh:
            json.dump(table, fh, ensure_ascii=False, indent=0)
            fh.write('\n')
        if options.get('report'):
            with open(options['report'], 'w', encoding='utf-8', newline='') as fh:
                csv.writer(fh, delimiter='\t').writerows([('verse', 'note')] + report)
        self.stdout.write(
            f'{len(table)} verses with notes, {faded} faded words, '
            f'{sum(sources.values())} Westcott-Hort words supplied ({dict(sources)}), '
            f'{len(bracketed)} verses in [[ ]], {na27_words} NA27/UBS4 words -> {TABLE_PATH}')
        for ref, word in unplaced:
            self.stdout.write(f'  NA27/UBS4 word not in the interlinear column: {ref} {word}')
