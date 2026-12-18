"""
Renumber Genesis's footnotes 1, 2, 3… in reading order (the Numbering part of the clean-up page,
/translate/footnotes/cleanup/?book=Gen). The New Testament has its own (footnote_renumber.py);
Genesis keeps its notes differently:

- a note's id names its chapter and verse as well as its number: 1-14-30 (public.genesis_footnotes);
- the number runs through the whole book (chapter 2 carries on from chapter 1), and a note added
  between two others got a letter (15b) or a number already used in another verse;
- its marker is in the verse's RBT Hebrew literal (genesis.html) and sometimes also in its
  translation (genesis.rbt_reader): <a class="sdfootnoteanc" href="?footnote=1-14-30"><sup>30</sup></a>.

Reading order is chapter, verse, then the literal's markers before the translation's. A note gets
the chapter and verse of the first marker that links it (unchanged, unless a marker named another
verse). Notes no verse links to are numbered after the rest and keep their chapter and verse.
Ids not like 1-14-30 are left alone. Everything changes in one transaction:
the note rows, the links in both texts, the same links in translated verses (whose source_hash
moves with the English, so they stay current) and the translated footnotes ('Genesis-1-14-30').
"""
import collections
import hashlib
import re
from datetime import datetime

from django.db import connection, transaction

from search.models import VerseTranslation
from search.translation_utils import source_fingerprint
from translate.footnote_maintenance import PlanOutdated, clear_cache

BACKUP_KIND = 'rbt-genesis-footnote-renumber-backup'
BOOK = 'Genesis'
ID_RE = re.compile(r'^(\d+)-(\d+)-([0-9A-Za-z]+)$')
# A Genesis note link: ?footnote=C-V-N, not a New Testament one (those go on with &book=).
HREF_RE = re.compile(r'\?footnote=(\d+-\d+-[0-9A-Za-z]+)(?![0-9A-Za-z-])(?!(?:&amp;|&)book=)')
# A whole link, or a bare ?footnote= outside one; one pass, so a renumbered link is never renumbered again.
LINK_RE = re.compile(r'(<a\b[^>]*>)(.*?)(</a>)|' + HREF_RE.pattern, re.S | re.I)
MARKER_BODY_RE = re.compile(r'\s*<sup\b[^>]*>[^<]*</sup>\s*', re.I)
SUP_RE = re.compile(r'(<sup\b[^>]*>)[^<]*(</sup>)', re.I)
TMP = '~r~'  # ids move through this prefix so that 1-1-3 → 1-1-2 and 1-1-2 → … never collide


def _sha(text):
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


def _natural(fid):
    return [int(p) if p.isdigit() else p for p in re.split(r'(\d+)', fid)]


def _number(fid):
    return fid.rsplit('-', 1)[1]


def renumber_links(html, mapping):
    """html with its links to Genesis notes renamed (mapping: old id → new id); a marker
    (<a class="sdfootnoteanc"> holding just a <sup>) also shows the new number."""
    def link(m):
        if m.group(1) is None:
            fid = m.group(4)
            return f'?footnote={mapping[fid]}' if fid in mapping else m.group(0)
        open_tag, body, close = m.group(1, 2, 3)
        h = HREF_RE.search(open_tag)
        if not h or h.group(1) not in mapping:
            return m.group(0)
        new = mapping[h.group(1)]
        open_tag = open_tag[:h.start()] + f'?footnote={new}' + open_tag[h.end():]
        if 'sdfootnoteanc' in open_tag and MARKER_BODY_RE.fullmatch(body):
            body = SUP_RE.sub(lambda s: f'{s.group(1)}{_number(new)}{s.group(2)}', body, count=1)
        return open_tag + body + close

    return LINK_RE.sub(link, html or '')


def numbering(order, places, stored):
    """
    order: note ids in the order readers meet their markers; places: {id: (chapter, verse) of its
    first marker}; stored: ids with a row. Returns {old id: new id} for every id.
    """
    unlinked = sorted((fid for fid in stored if fid not in places), key=_natural)
    mapping = {}
    for n, fid in enumerate(list(order) + unlinked, 1):
        ch, vs = places.get(fid) or ID_RE.match(fid).groups()[:2]
        mapping[fid] = f'{ch}-{vs}-{n}'
    return mapping


def plan_renumber(translations=True, lock=False):
    """
    What renumbering Genesis would change; writes nothing. lock (inside a transaction) holds the
    rows read until it ends. Returns a dict like footnote_renumber.plan_renumber's.
    """
    lock_sql = ' FOR UPDATE' if lock else ''
    with connection.cursor() as cur:
        cur.execute('SELECT id, chapter, verse, html, rbt_reader FROM genesis ORDER BY chapter, verse, id' + lock_sql)
        verses = cur.fetchall()
        cur.execute('SELECT footnote_id FROM genesis_footnotes' + lock_sql)
        stored_all = collections.Counter(r[0] for r in cur.fetchall())
    stored = {fid for fid in stored_all if ID_RE.match(fid or '')}
    odd = sorted((fid for fid in stored_all if fid not in stored), key=lambda f: _natural(f or ''))

    order, places = [], {}
    for _id, ch, vs, literal, translation in verses:
        for text in (literal, translation):
            for m in HREF_RE.finditer(text or ''):
                fid = m.group(1)
                if fid not in places:
                    places[fid] = (int(ch), int(vs))
                    order.append(fid)
    mapping = numbering(order, places, stored)

    plan = {'book': 'Gen', 'name': BOOK, 'total': len(mapping), 'changes': [], 'renames': [], 'verses': [],
            'moved': [], 'missing': [], 'unlinked': [], 'odd': odd,
            'footnote_translations': [], 'verse_translations': [], 'translations_counted': translations}
    for old, new in mapping.items():
        place = places.get(old)
        item = {'old': old, 'new': new,
                'place': {'book': BOOK, 'chapter': place[0], 'verse': place[1]} if place else None}
        if old not in stored:
            plan['missing'].append(item)
        if place is None:
            plan['unlinked'].append(item)
        elif tuple(int(x) for x in old.split('-')[:2]) != place:
            plan['moved'].append({'ref': old, 'new': new, 'named': ':'.join(old.split('-')[:2]), 'place': item['place']})
        if old != new:
            plan['changes'].append(item)
            if old in stored:
                plan['renames'].append((old, new, stored_all[old]))
    for row_id, ch, vs, literal, translation in verses:
        new_literal, new_translation = renumber_links(literal, mapping), renumber_links(translation, mapping)
        if new_literal != (literal or '') or new_translation != (translation or ''):
            plan['verses'].append({'id': row_id, 'book': BOOK, 'chapter': int(ch), 'verse': int(vs),
                                   'old': [literal, translation], 'new': [new_literal, new_translation]})

    digest = hashlib.sha256()
    for row_id, _ch, _vs, literal, translation in verses:
        digest.update(f'{row_id}\0{literal}\0{translation}\0'.encode('utf-8'))
    for fid in sorted(stored_all.elements(), key=lambda f: f or ''):
        digest.update(f'{fid}\0'.encode('utf-8'))
    plan['token'] = digest.hexdigest()
    plan['needed'] = bool(plan['renames'] or plan['verses'])
    if translations and plan['needed']:
        _plan_translations(plan, mapping)
    return plan


def _plan_translations(plan, mapping):
    keys = {f'{BOOK}-{old}': f'{BOOK}-{new}' for old, new, _rows in plan['renames']}
    if keys:
        for pk, fid in VerseTranslation.objects.filter(footnote_id__in=list(keys)).values_list('pk', 'footnote_id'):
            plan['footnote_translations'].append({'pk': pk, 'old': fid, 'new': keys[fid]})
    # Genesis verses are translated from the translation text (rbt_reader).
    english = {(v['chapter'], v['verse']): (v['old'][1], v['new'][1]) for v in plan['verses']}
    rows = (VerseTranslation.objects.filter(book=BOOK, footnote_id__isnull=True, verse_text__contains='?footnote=')
            .only('pk', 'chapter', 'verse', 'verse_text', 'source_hash'))
    for t in rows:
        text = t.verse_text or ''
        new_text = renumber_links(text, mapping)
        new_hash = t.source_hash
        if (t.chapter, t.verse) in english:
            old_en, new_en = english[(t.chapter, t.verse)]
            if t.source_hash and t.source_hash == source_fingerprint(old_en):
                new_hash = source_fingerprint(new_en)
        if new_text != text or new_hash != t.source_hash:
            plan['verse_translations'].append({'pk': t.pk, 'old_text': t.verse_text, 'new_text': new_text,
                                               'old_hash': t.source_hash, 'new_hash': new_hash})


def _move_translations(rows):
    """Re-key translated notes [(pk, old id, new id)] in one statement per 5,000 (row by row, Genesis's
    ~42,000 took longer than a web request may run on production). A row whose id is no longer the
    old one is left alone, as before."""
    table = connection.ops.quote_name(VerseTranslation._meta.db_table)
    with connection.cursor() as cur:
        for i in range(0, len(rows), 5000):
            chunk = rows[i:i + 5000]
            cur.execute(f'UPDATE {table} AS v SET footnote_id = m.new '
                        'FROM unnest(%s::bigint[], %s::text[], %s::text[]) AS m(pk, old, new) '
                        'WHERE v.id = m.pk AND v.footnote_id = m.old',
                        ([r[0] for r in chunk], [r[1] for r in chunk], [r[2] for r in chunk]))


def _rename(cur, pairs, expected=None):
    """Rename note ids [(old, new)] in two steps, so no two ids ever collide."""
    if not pairs:
        return 0
    olds, news = [o for o, _ in pairs], [n for _, n in pairs]
    cur.execute('UPDATE genesis_footnotes SET footnote_id = %s || footnote_id WHERE footnote_id = ANY(%s)', (TMP, olds))
    moved = cur.rowcount
    if expected is not None and moved != expected:
        raise PlanOutdated('The footnotes changed while renumbering; nothing was written.')
    cur.execute('UPDATE genesis_footnotes AS t SET footnote_id = m.new '
                'FROM unnest(%s::text[], %s::text[]) AS m(old, new) WHERE t.footnote_id = %s || m.old', (olds, news, TMP))
    if cur.rowcount != moved:
        raise PlanOutdated('The footnotes changed while renumbering; nothing was written.')
    return moved


def make_backup(plan):
    """What apply_renumber() changes, to put it back with restore_renumber()."""
    return {
        'kind': BACKUP_KIND, 'created': datetime.now().isoformat(timespec='seconds'), 'book': 'Gen', 'name': BOOK,
        'renames': [[old, new] for old, new, _rows in plan['renames']],
        'verses': [{'id': v['id'], 'chapter': v['chapter'], 'verse': v['verse'], 'html': v['old'][0],
                    'rbt_reader': v['old'][1], 'now': _sha(v['new'][0]) + _sha(v['new'][1])} for v in plan['verses']],
        'footnote_translations': [{'pk': t['pk'], 'footnote_id': t['old'], 'now': t['new']} for t in plan['footnote_translations']],
        'verse_translations': [{'pk': t['pk'], 'verse_text': t['old_text'], 'source_hash': t['old_hash']}
                               for t in plan['verse_translations']],
    }


def apply_renumber(token):
    """
    Renumber Genesis as planned, if nothing changed since the plan with this token was made
    (PlanOutdated otherwise). Returns (summary, backup); backup is None if nothing needed doing.
    """
    with transaction.atomic():
        plan = plan_renumber(lock=True)
        if plan['token'] != token:
            raise PlanOutdated('Genesis changed since this page was loaded; reload to see the new numbering. Nothing was written.')
        if not plan['needed']:
            return {'renumbered': 0, 'verses': 0, 'translations': 0, 'cache_keys': 0}, None
        backup = make_backup(plan)
        with connection.cursor() as cur:
            for v in plan['verses']:
                cur.execute('UPDATE genesis SET html = %s, rbt_reader = %s WHERE id = %s', (*v['new'], v['id']))
            _rename(cur, [(o, n) for o, n, _rows in plan['renames']], expected=sum(r for _o, _n, r in plan['renames']))
        _move_translations([(t['pk'], t['old'], t['new']) for t in plan['footnote_translations']])
        for t in plan['verse_translations']:
            VerseTranslation.objects.filter(pk=t['pk']).update(verse_text=t['new_text'], source_hash=t['new_hash'])
    cleared = clear_cache({(BOOK, v['chapter'], v['verse']) for v in plan['verses']})
    return {'renumbered': len(plan['changes']), 'verses': len(plan['verses']),
            'translations': len(plan['footnote_translations']) + len(plan['verse_translations']), 'cache_keys': cleared}, backup


def restore_renumber(backup):
    """
    Put the old numbers back from make_backup()'s backup. Refuses (PlanOutdated) if a verse it
    touched was edited since, or an old id was given to a new note: undoing would lose that.
    """
    if backup.get('kind') != BACKUP_KIND:
        raise ValueError('Not a Genesis renumbering backup.')
    pairs = [(new, old) for old, new in backup['renames']]
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute('SELECT id, html, rbt_reader FROM genesis WHERE id = ANY(%s) FOR UPDATE',
                        ([v['id'] for v in backup['verses']],))
            now = {row_id: _sha(h) + _sha(r) for row_id, h, r in cur.fetchall()}
            edited = [v for v in backup['verses'] if now.get(v['id']) != v['now']]
            if edited:
                v = edited[0]
                raise PlanOutdated(f'{len(edited)} verse(s), e.g. Genesis {v["chapter"]}:{v["verse"]}, changed after the '
                                   'renumbering, so it can’t be undone automatically. Nothing was written.')
            cur.execute('SELECT footnote_id FROM genesis_footnotes WHERE footnote_id = ANY(%s)', ([o for _, o in pairs],))
            taken = {r[0] for r in cur.fetchall()} - {n for n, _ in pairs}
            if taken:
                raise PlanOutdated(f'{", ".join(sorted(taken))} was added after the renumbering, so the old numbers '
                                   'can’t be put back. Nothing was written.')
            moved = _rename(cur, pairs)
            for v in backup['verses']:
                cur.execute('UPDATE genesis SET html = %s, rbt_reader = %s WHERE id = %s', (v['html'], v['rbt_reader'], v['id']))
        _move_translations([(t['pk'], t['now'], t['footnote_id']) for t in backup.get('footnote_translations', [])])
        for t in backup.get('verse_translations', []):
            VerseTranslation.objects.filter(pk=t['pk']).update(verse_text=t['verse_text'], source_hash=t['source_hash'])
    cleared = clear_cache({(BOOK, v['chapter'], v['verse']) for v in backup['verses']})
    return {'footnote_rows': moved, 'verses': len(backup['verses']),
            'translations': len(backup.get('footnote_translations', [])) + len(backup.get('verse_translations', [])),
            'cache_keys': cleared}
