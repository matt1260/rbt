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

from search.greek_variants import TABLE_PATH, compare_verse, double_bracket_verses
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
        sources = Counter()
        for n, ref in enumerate(refs):
            prev_ref = refs[n - 1] if n else None
            next_ref = refs[n + 1] if n + 1 < len(refs) else None
            verse_words = words.get(ref, [])
            seqs = [s for s, _w in verse_words]
            absent, notes, supplied = compare_verse(
                [w for _s, w in verse_words], texts.get(ref),
                texts.get(prev_ref, ''), texts.get(next_ref, ''),
                [w for _s, w in words.get(prev_ref, [])], [w for _s, w in words.get(next_ref, [])])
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
            if ref in bracketed:
                notes = notes + [bracketed[ref]]
            if notes:
                table[ref] = {'notes': notes, 'words': entry_words}
                if entry_supplied:
                    table[ref]['supplied'] = entry_supplied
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
            f'{len(bracketed)} verses in [[ ]] -> {TABLE_PATH}')
