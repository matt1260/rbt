"""The signs catalogue: /signs/, /signs/api/<id>/ and /signs/thumb/<id>.jpg (search/signs.py), and
the pictures of shared verse links, /signs/card/… (search/share_card.py)."""
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from search import share_card, signs


@require_GET
def signs_page(request):
    index = signs.get_index()
    total = len(index['signs'])
    videos = sum(1 for s in index['signs'] if s['k'] == 'video')
    verses = len({tuple(use) for s in index['signs'] for use in s['r']})
    selected = index['by_id'].get(request.GET.get('s', ''))
    meta_title = 'Signs — every picture and video in the Real Bible Translation | RBT'
    meta_description = (f'Browse {total:,} signs — pictures and moving images — set into '
                        f'{verses:,} verses of the Real Bible Translation, in the order of the Scriptures.')
    og_image = ''
    if selected:
        meta_title = f"{selected['t']} — a sign in the Real Bible Translation | RBT"
        if selected['x']:
            meta_description = selected['x']
        og_image = request.build_absolute_uri(signs.thumb_url(selected['id']))
    return render(request, 'signs.html', {
        'signs_json': signs.page_json(index),
        'total': total,
        'total_shown': f'{total:,}',
        'videos_shown': f'{videos:,}',
        'verses_shown': f'{verses:,}',
        'books_with_signs': sum(1 for b in index['books'] if b['n']),
        'selected': selected,
        'og_image': og_image,
        'meta_title': meta_title,
        'meta_description': meta_description,
    })


@require_GET
def sign_detail(request, sign_id):
    if not signs.SIGN_ID.match(sign_id):
        raise Http404('No such sign.')
    detail = signs.sign_detail(sign_id)
    if detail is None:
        raise Http404('No such sign.')
    response = JsonResponse(detail)
    response['Cache-Control'] = 'public, max-age=300'
    return response


@require_GET
def sign_thumb(request, sign_id):
    status, data = signs.thumb_for_request(sign_id)
    if status == 200:
        response = HttpResponse(data, content_type='image/jpeg')
        # The id is the file's path, so a thumbnail only changes if a file is replaced in place.
        response['Cache-Control'] = 'public, max-age=2592000'
        return response
    response = HttpResponse(status=status)
    response['Cache-Control'] = 'no-store'
    if status == 503:
        response['Retry-After'] = '30'
    return response


@require_GET
def verse_card(request, slug, chapter, verse, sign, plain=''):
    """The preview picture of a shared verse link."""
    found = share_card.verse_for_card(slug, int(chapter), int(verse))
    if found is None:
        raise Http404('No such verse.')
    picture = None
    missing = False
    if sign != 'verse':
        status, picture = signs.thumb_for_request(sign)
        if status == 404:
            raise Http404('No such sign.')
        missing = picture is None       # its thumbnail is still being made
    reference, text = ('', '') if plain and picture else found
    response = HttpResponse(share_card.draw_card(reference, text, picture), content_type='image/jpeg')
    response['Cache-Control'] = 'no-store' if missing else 'public, max-age=2592000'
    return response
