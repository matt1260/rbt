"""
The signs catalogue (/signs/): every picture and video set into a verse of the RBT, in canon order.

A sign is an <img> or <video> inside a verse's <div class="tooltip-container">, outside the
container's <div class="tooltip"> caption (pictures inside a caption are inline icons and arrows).
Signs live only in the verse HTML, so the catalogue is built by reading it:

- New Testament: new_testament.nt.rbt
- Genesis: genesis.rbt_reader (the paraphrase the reader shows)
- other OT books: the paraphrase on the verse's -01 row of old_testament.hebrewdata

One media file used in several verses is one sign with several uses. The index is cached and
rebuilt when a verse is saved (translate.views._clear_reader_cache deletes INDEX_KEY) or after
INDEX_SECONDS, so a sign added to or removed from a verse shows up without any other step.

Thumbnails: the catalogue never loads the originals in its grid. Each sign gets a small JPEG made
here (a frame from a video, the first frame of a GIF), stored in the cache and served from
/signs/thumb/<id>.jpg. They are made by a background thread (one per process, one process at a
time) that starts whenever the index has signs without a thumbnail, never inside a request: a
video frame takes seconds while ffmpeg reads the file from WordPress. `manage.py
build_sign_thumbs` makes them all up front.
"""
import hashlib
import io
import json
import logging
import os
import re
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.request
import uuid
import zlib
from functools import lru_cache
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from django.conf import settings
from django.core.cache import cache
from django.db import close_old_connections, connection

from search.db_utils import safe_cache_get, safe_cache_set
from search.word_occurrences import verse_text_html
from translate.translator import convert_book_name

logger = logging.getLogger(__name__)

INDEX_KEY = 'signs_index_v1'
INDEX_SECONDS = 30 * 60
DETAIL_MEMORY = 400       # signs whose detail each process keeps
THUMB_KEY = 'signs_thumb_v1_{id}'
THUMB_SECONDS = 180 * 24 * 60 * 60
# ids with a thumbnail in the cache ({id: True}) and ids that failed ({id: unix time}), so the
# worker knows what is missing without loading every thumbnail
DONE_KEY = 'signs_thumbs_done_v1'
FAILED_KEY = 'signs_thumbs_failed_v1'
WORKER_LOCK_KEY = 'signs_thumbs_worker_v1'
RETRY_FAILED_AFTER = 24 * 60 * 60

THUMB_SIZE = 480          # longest side, px; tiles are ~200 css px wide
THUMB_QUALITY = 80
THUMB_BACKGROUND = (240, 235, 227)   # behind transparent PNGs: the page's tile colour
MAX_DOWNLOAD = 200 * 1024 * 1024
SITE = 'https://www.realbible.tech/'
USER_AGENT = 'Mozilla/5.0 (compatible; RBT-reader-thumbnails/1.0; +https://read.realbible.tech/signs/)'

VIDEO_EXTENSIONS = {'.mp4', '.webm', '.mov', '.m4v', '.ogv'}
SIGN_ID = re.compile(r'^[0-9a-f]{12}$')
SNIPPET_LENGTH = 160
TITLE_LENGTH = 90
# hebrewdata book codes convert_book_name does not know
BOOK_CODES = {'Joe': 'Joel', 'Nah': 'Nahum'}
BIBLE_INDEX = os.path.join(settings.BASE_DIR, 'static', 'data', 'bible-index.json')

_worker = {'thread': None}
_worker_guard = threading.Lock()
_memo = {'blob': None, 'data': None}
_details = {}
_details_guard = threading.Lock()


# ---------------------------------------------------------------- books

@lru_cache(maxsize=1)
def books():
    """The 66 books in canon order: [{'slug', 'name', 't': 'ot'|'nt'}]."""
    with open(BIBLE_INDEX, encoding='utf-8') as handle:
        return [{'slug': b['slug'], 'name': b['name'], 't': b['t']} for b in json.load(handle)]


@lru_cache(maxsize=1)
def _book_positions():
    return {b['name']: i for i, b in enumerate(books())}


def book_position(code):
    """Canon position (0-65) of a reader book code ('Mat', 'Jdg', 'Joe'), or None."""
    name = convert_book_name(code) or BOOK_CODES.get(code) or code
    return _book_positions().get(name)


# ---------------------------------------------------------------- reading verse HTML

def sign_id(url):
    """Stable id of a media file: the same file in several verses (or under http/https, or
    with a ?query) is one sign."""
    return hashlib.sha1(urlsplit(url).path.encode('utf-8')).hexdigest()[:12]


def media_kind(url):
    ext = os.path.splitext(urlsplit(url).path)[1].lower()
    if ext in VIDEO_EXTENSIONS:
        return 'video'
    return 'gif' if ext == '.gif' else 'image'


def _media_url(tag):
    src = tag.get('src') or ''
    if not src and tag.name == 'video':
        source = tag.find('source', src=True)
        src = source.get('src', '') if source else ''
    src = src.strip()
    if not src or src.startswith('data:'):
        return ''
    return urljoin(SITE, src)


def _humanize(url):
    """'stork-3363289__340.jpg' -> 'stork', 'son_of_david-scaled.mp4' -> 'son of david'."""
    stem = os.path.splitext(os.path.basename(urlsplit(url).path))[0]
    stem = re.sub(r'-(scaled|\d+x\d+|e\d{10,})$', '', stem)
    stem = re.sub(r'[-_]+', ' ', stem)
    words = [w for w in stem.split() if not w.isdigit()]
    return ' '.join(words) or stem


def _clean(text):
    return re.sub(r'\s+', ' ', (text or '').replace('\xa0', ' ')).strip()


_BLOCK_TAGS = {'p', 'div', 'br', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'blockquote', 'table'}
_TITLE_STRIP = ' "“”\'‘’,.;:!—-|'


def _first_line(caption):
    """The caption's text up to its first block (paragraph, line break …), or its first paragraph."""
    line = []
    for child in caption.children:
        name = getattr(child, 'name', None)
        if name in _BLOCK_TAGS:
            if _clean(''.join(line)):
                break
            if name != 'br':
                return _clean(child.get_text(' '))
            continue
        line.append(child.get_text(' ') if name else str(child))
    return _clean(''.join(line))


def _title(caption, url):
    """The caption's first bold line or heading, else its first line when short, else the file name."""
    if caption is not None:
        for tag in caption.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'strong', 'b']):
            text = _clean(tag.get_text(' ')).strip(_TITLE_STRIP)
            if len(text) >= 2:
                return text[:TITLE_LENGTH].rstrip() + ('…' if len(text) > TITLE_LENGTH else '')
        text = _first_line(caption).strip(_TITLE_STRIP)
        if 2 <= len(text) <= 70:
            return text
    return _humanize(url)


_CAPTION_TAGS = {'a', 'b', 'strong', 'i', 'em', 'u', 's', 'sub', 'sup', 'small', 'big', 'span', 'font',
                 'div', 'p', 'br', 'hr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'blockquote',
                 'img', 'table', 'thead', 'tbody', 'tr', 'td', 'th', 'code', 'pre'}
_CAPTION_ATTRIBUTES = {
    '*': {'style', 'class', 'dir', 'lang', 'title'},
    'a': {'href', 'target'},
    'img': {'src', 'alt', 'width', 'height'},
    'font': {'color', 'size', 'face'},
    'td': {'colspan', 'rowspan'},
    'th': {'colspan', 'rowspan'},
}


def _caption_html(caption):
    """The caption's inner HTML as the reader shows it (inline colours and sizes kept), sanitized."""
    if caption is None:
        return ''
    import nh3

    return nh3.clean(caption.decode_contents(), tags=_CAPTION_TAGS, attributes=_CAPTION_ATTRIBUTES,
                     url_schemes={'http', 'https', 'mailto'}, link_rel='noopener').strip()


def extract_signs(html):
    """
    The signs in one verse's HTML, in order:
    [{'url', 'kind', 'title', 'snippet', 'caption'}] where caption is the tooltip's soup tag
    (or None). A container holding two pictures gives two signs sharing the caption.
    """
    if not html or 'tooltip-container' not in html:
        return []
    soup = BeautifulSoup(html, 'html.parser')
    found = []
    for box in soup.find_all(class_='tooltip-container'):
        caption = next((tip for tip in box.find_all(class_='tooltip')
                        if tip.find_parent(class_='tooltip-container') is box), None)
        for media in box.find_all(['img', 'video']):
            if media.find_parent(class_='tooltip-container') is not box:
                continue            # belongs to a container nested inside this one
            if caption is not None and any(parent is caption for parent in media.parents):
                continue            # an icon inside the caption
            url = _media_url(media)
            if not url:
                continue
            found.append({
                'url': url,
                'kind': 'video' if media.name == 'video' else media_kind(url),
                'title': _title(caption, url),
                'snippet': _clean(caption.get_text(' '))[:SNIPPET_LENGTH] if caption is not None else '',
                'caption': caption,
            })
    return found


def _verse_rows():
    """(book code, chapter, verse, html) for every verse whose RBT text has a tooltip."""
    from search.models import Genesis

    rows = []
    with connection.cursor() as cursor:
        cursor.execute("SELECT book, chapter, startverse, rbt FROM new_testament.nt "
                       "WHERE position('tooltip-container' in rbt) > 0")
        rows.extend(cursor.fetchall())
        cursor.execute("SELECT ref, html FROM old_testament.hebrewdata "
                       "WHERE ref LIKE %s AND ref NOT LIKE %s AND position('tooltip-container' in html) > 0",
                       ['%-01', 'Gen.%'])
        for ref, html in cursor.fetchall():
            parsed = _parse_ot_ref(ref)
            if parsed:
                rows.append(parsed + (html,))
    for g in (Genesis.objects.filter(rbt_reader__contains='tooltip-container')
              .only('chapter', 'verse', 'rbt_reader')):
        rows.append(('Gen', g.chapter, g.verse, g.rbt_reader))
    return rows


def _parse_ot_ref(ref):
    """'Jdg.4.18-01' -> ('Jdg', 4, 18), or None."""
    m = re.match(r'^([^.]+)\.(\d+)\.(\d+)-', ref or '')
    return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None


# ---------------------------------------------------------------- the index

def build_index():
    """
    The catalogue as sent to the page:
    {'built': unix time, 'books': [{'slug', 'name', 't', 'n'}],
     'signs': [{'id', 'k': kind, 't': title, 'f': file name, 'u': url, 'x': caption snippet,
                'r': [[book position, chapter, verse], ...]}]}
    Signs are in the order of their first verse; uses are in canon order.
    """
    placed = []
    for code, chapter, verse, html in _verse_rows():
        position = book_position(code)
        if position is None:
            continue
        for order, sign in enumerate(extract_signs(html)):
            placed.append(((position, chapter, verse, order), sign))
    placed.sort(key=lambda item: item[0])

    signs, by_id = [], {}
    counts = [0] * len(books())
    for (position, chapter, verse, _), sign in placed:
        sid = sign_id(sign['url'])
        entry = by_id.get(sid)
        if entry is None:
            entry = by_id[sid] = {
                'id': sid,
                'k': sign['kind'],
                't': sign['title'],
                'f': os.path.basename(urlsplit(sign['url']).path),
                'u': sign['url'],
                'x': sign['snippet'],
                'r': [],
            }
            signs.append(entry)
            counts[position] += 1
        use = [position, chapter, verse]
        if use not in entry['r']:
            entry['r'].append(use)
    return {
        'built': int(time.time()),
        'books': [dict(b, n=counts[i]) for i, b in enumerate(books())],
        'signs': signs,
    }


def _pack(index):
    return zlib.compress(json.dumps(index, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 6)


def get_index():
    """The cached index (built when missing). Starts thumbnail making for new signs."""
    blob = safe_cache_get(INDEX_KEY, None)
    if blob is not None and blob == _memo['blob']:
        return _memo['data']
    if blob is None:
        index = build_index()
        blob = _pack(index)
        safe_cache_set(INDEX_KEY, blob, INDEX_SECONDS)
        ensure_thumbs_async(index)
    else:
        index = json.loads(zlib.decompress(blob).decode('utf-8'))
    index['by_id'] = {s['id']: s for s in index['signs']}
    _memo['blob'], _memo['data'] = blob, index
    return index


UPLOADS = SITE + 'wp-content/uploads/'


def page_json(index):
    """
    The index as JSON for a <script type="application/json"> block. To keep the page small, 'u'
    drops the uploads folder prefix (the page puts it back) and the file name 'f' is left out
    (it is the end of 'u').
    """
    signs = []
    for sign in index['signs']:
        sign = {key: value for key, value in sign.items() if key != 'f'}
        if sign['u'].startswith(UPLOADS):
            sign['u'] = sign['u'][len(UPLOADS):]
        signs.append(sign)
    data = {'uploads': UPLOADS, 'books': index['books'], 'signs': signs}
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    return text.replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


def invalidate():
    cache.delete(INDEX_KEY)


# ---------------------------------------------------------------- one sign, with its verses

def _book_name(position):
    return books()[position]['name']


def verse_url(position, chapter, verse):
    return f"/{books()[position]['slug']}/{chapter}/{verse}/"


def _fetch_verses(uses):
    """{(position, chapter, verse): html} for a sign's verses."""
    from search.models import Genesis

    codes = {}
    for position, chapter, verse in uses:
        name = _book_name(position)
        codes[(position, chapter, verse)] = convert_book_name(name)
    found = {}
    nt = [(k, code) for k, code in codes.items() if books()[k[0]]['t'] == 'nt']
    if nt:
        with connection.cursor() as cursor:
            cursor.execute('SELECT book, chapter, startverse, rbt FROM new_testament.nt WHERE '
                           + ' OR '.join(['(book = %s AND chapter = %s AND startverse = %s)'] * len(nt)),
                           [part for k, code in nt for part in (code, k[1], k[2])])
            by_ref = {(b, c, v): html for b, c, v, html in cursor.fetchall()}
        for k, code in nt:
            found[k] = by_ref.get((code, k[1], k[2]), '')
    genesis = [k for k in codes if books()[k[0]]['name'] == 'Genesis']
    for k in genesis:
        g = Genesis.objects.filter(chapter=k[1], verse=k[2]).only('rbt_reader').first()
        found[k] = g.rbt_reader if g else ''
    ot = [k for k in codes if k not in found]
    if ot:
        refs = {}
        for k in ot:
            for code in {codes[k], {'Joel': 'Joe', 'Nahum': 'Nah'}.get(_book_name(k[0]))} - {None}:
                refs[f'{code}.{k[1]}.{k[2]}-01'] = k
        with connection.cursor() as cursor:
            cursor.execute('SELECT ref, html FROM old_testament.hebrewdata WHERE ref = ANY(%s)', [list(refs)])
            for ref, html in cursor.fetchall():
                if html:
                    found[refs[ref]] = html
    return found


def sign_detail(sid):
    """The sign and each verse it is in, for the preview panel; None if there is no such sign."""
    index = get_index()
    sign = index['by_id'].get(sid)
    if sign is None:
        return None
    key = (sid, index['built'])
    detail = _details.get(key)
    if detail is not None:
        return detail
    uses = [tuple(use) for use in sign['r']]
    verses = _fetch_verses(uses)
    rows = []
    for position, chapter, verse in uses:
        html = verses.get((position, chapter, verse), '')
        captions = []
        for found in extract_signs(html):
            if sign_id(found['url']) == sid:
                caption = _caption_html(found['caption'])
                if caption and caption not in captions:
                    captions.append(caption)
        rows.append({
            'reference': f'{_book_name(position)} {chapter}:{verse}',
            'url': verse_url(position, chapter, verse),
            'text': verse_text_html(html),
            'captions': captions,
        })
    detail = {'id': sid, 'kind': sign['k'], 'title': sign['t'], 'url': sign['u'], 'file': sign['f'],
              'thumb': thumb_url(sid), 'uses': rows}
    # Kept in process memory, not the DB cache: the DB cache culls by row count and its rows
    # are shared with the chapter renders, and a crawler can ask for every sign.
    with _details_guard:
        _details[key] = detail
        while len(_details) > DETAIL_MEMORY:
            _details.pop(next(iter(_details)))
    return detail


# ---------------------------------------------------------------- thumbnails

def thumb_url(sid):
    return f'/signs/thumb/{sid}.jpg'


@lru_cache(maxsize=1)
def _tls():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _download(url, limit=MAX_DOWNLOAD):
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(request, timeout=30, context=_tls()) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f'{url} is larger than {limit} bytes')
    return data


def _ffmpeg_frame(source):
    """A PNG of one early frame of a video (a URL or a local path), or b''."""
    import imageio_ffmpeg

    exe = imageio_ffmpeg.get_ffmpeg_exe()
    for seek in ('1', '0'):
        try:
            result = subprocess.run(
                [exe, '-hide_banner', '-loglevel', 'error', '-ss', seek, '-i', source,
                 '-frames:v', '1', '-vf', f"scale='min({THUMB_SIZE * 2},iw)':-2",
                 '-f', 'image2pipe', '-c:v', 'png', '-'],
                capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            continue
        if result.returncode == 0 and result.stdout:
            return result.stdout
    return b''


def _video_frame(url):
    # ffmpeg reads only the parts of the file it needs over HTTP; if that fails (no TLS in
    # the build, an odd server), download the file and read it locally.
    frame = _ffmpeg_frame(url)
    if frame:
        return frame
    with tempfile.NamedTemporaryFile(suffix=os.path.splitext(urlsplit(url).path)[1]) as handle:
        handle.write(_download(url))
        handle.flush()
        return _ffmpeg_frame(handle.name)


def make_thumb(url, kind):
    """JPEG bytes of a sign's thumbnail. Raises when the file cannot be read."""
    from PIL import Image, ImageOps

    data = _video_frame(url) if kind == 'video' else _download(url)
    if not data:
        raise ValueError(f'no frame from {url}')
    image = Image.open(io.BytesIO(data))
    image.draft('RGB', (THUMB_SIZE * 2, THUMB_SIZE * 2))    # JPEG: decode at reduced size
    image.seek(0)
    image = ImageOps.exif_transpose(image)
    if image.mode in ('RGBA', 'LA', 'P', 'PA'):
        image = image.convert('RGBA')
        background = Image.new('RGB', image.size, THUMB_BACKGROUND)
        background.paste(image, mask=image.split()[-1])
        image = background
    else:
        image = image.convert('RGB')
    image.thumbnail((THUMB_SIZE, THUMB_SIZE), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=THUMB_QUALITY, optimize=True, progressive=True)
    return out.getvalue()


def _mark(key, sid, value):
    marks = safe_cache_get(key, None) or {}
    if value is None:
        if sid not in marks:
            return
        marks.pop(sid)
    else:
        marks[sid] = value
    safe_cache_set(key, marks, None)


def _try_make(sign):
    """(sign, jpeg bytes or None); runs in a pool thread, touches no cache."""
    try:
        return sign, make_thumb(sign['u'], sign['k'])
    except Exception as exc:
        logger.warning('signs: no thumbnail for %s (%s): %s', sign['id'], sign['u'], exc)
        return sign, None


def cached_thumb(sid):
    return safe_cache_get(THUMB_KEY.format(id=sid), None)


def thumb_for_request(sid):
    """
    (status, jpeg bytes or None) for /signs/thumb/<id>.jpg: 200 with the thumbnail, 404 for an
    unknown id, 503 when it is not made yet. Thumbnails are never made inside a request (a slow
    download from WordPress would hold a gunicorn thread); the background worker makes them and
    the page shows the original picture meanwhile.
    """
    if not SIGN_ID.match(sid or ''):
        return 404, None
    data = cached_thumb(sid)
    if data:
        return 200, data
    index = get_index()
    if sid not in index['by_id']:
        return 404, None
    _mark(DONE_KEY, sid, None)      # culled from the cache, or never made
    ensure_thumbs_async(index)
    return 503, None


def missing_thumbs(index):
    done = safe_cache_get(DONE_KEY, None) or {}
    failed = safe_cache_get(FAILED_KEY, None) or {}
    now = time.time()
    return [s for s in index['signs']
            if s['id'] not in done and now - failed.get(s['id'], 0) > RETRY_FAILED_AFTER]


def make_missing_thumbs(index, should_stop=lambda: False, log=None, workers=1):
    """
    Make the thumbnails the index lacks, `workers` downloads at a time (WordPress serves a file
    in a few seconds, so the work is waiting, not CPU). The cache writes and the done/failed marks
    happen here, in the calling thread, a batch at a time. Returns how many were made.
    """
    from concurrent.futures import ThreadPoolExecutor

    todo = missing_thumbs(index)
    made = 0
    batch = max(1, workers) * 4
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for start in range(0, len(todo), batch):
            if should_stop():
                break
            done = safe_cache_get(DONE_KEY, None) or {}
            failed = safe_cache_get(FAILED_KEY, None) or {}
            chunk = []
            for sign in todo[start:start + batch]:
                # already made (the done marks were lost, say): has_key reads no thumbnail bytes
                if cache.has_key(THUMB_KEY.format(id=sign['id'])):
                    done[sign['id']] = True
                else:
                    chunk.append(sign)
            for sign, data in pool.map(_try_make, chunk):
                if data:
                    safe_cache_set(THUMB_KEY.format(id=sign['id']), data, THUMB_SECONDS)
                    done[sign['id']] = True
                    failed.pop(sign['id'], None)
                    made += 1
                    if log:
                        log(f"{sign['id']} {sign['k']:5} {sign['f']}")
                else:
                    failed[sign['id']] = int(time.time())
            # re-read before writing, so marks made elsewhere meanwhile are kept
            latest_done = safe_cache_get(DONE_KEY, None) or {}
            latest_done.update(done)
            safe_cache_set(DONE_KEY, latest_done, None)
            latest_failed = safe_cache_get(FAILED_KEY, None) or {}
            latest_failed.update(failed)
            for sid in done:
                latest_failed.pop(sid, None)
            safe_cache_set(FAILED_KEY, latest_failed, None)
    return made


def _run_worker(index):
    token = uuid.uuid4().hex
    try:
        if not cache.add(WORKER_LOCK_KEY, token, 600):
            return          # another process is on it

        def keep_lock():
            if cache.get(WORKER_LOCK_KEY) != token:
                return True
            cache.set(WORKER_LOCK_KEY, token, 600)
            return False

        made = make_missing_thumbs(index, should_stop=keep_lock)
        if made:
            logger.info('signs: made %d thumbnails', made)
        if cache.get(WORKER_LOCK_KEY) == token:
            cache.delete(WORKER_LOCK_KEY)
    except Exception:
        logger.exception('signs: thumbnail worker failed')
    finally:
        close_old_connections()
        connection.close()


def ensure_thumbs_async(index):
    """Start a background thread making missing thumbnails (one per process at most)."""
    if getattr(settings, 'SIGNS_THUMBS_IN_BACKGROUND', True) is False:
        return
    try:
        if not missing_thumbs(index):
            return
    except Exception:
        return
    with _worker_guard:
        thread = _worker['thread']
        if thread is not None and thread.is_alive():
            return
        thread = threading.Thread(target=_run_worker, args=(index,), name='sign-thumbs', daemon=True)
        _worker['thread'] = thread
        thread.start()
