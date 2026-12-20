"""Read-only X API v2 client (app-only bearer token, X_BEARER_TOKEN).

Only reads: recent search, a post by id, a user by username, a user's recent posts. Nothing here
can post. X bills per resource returned (pay-per-use), so every call reports how many posts and
users it read and the caller adds up the cost.
"""
import os
import re
from dataclasses import dataclass, field

import requests

API = 'https://api.x.com/2'
TWEET_FIELDS = 'created_at,public_metrics,conversation_id,lang,author_id,referenced_tweets,in_reply_to_user_id'
USER_FIELDS = 'username,name,public_metrics,verified'
TIMEOUT = 20
STATUS_URL = re.compile(r'(?:x|twitter)\.com/(?:[^/]+|i/web|i)/status(?:es)?/(\d+)', re.I)


class XError(RuntimeError):
    pass


def configured():
    return bool(os.getenv('X_BEARER_TOKEN', '').strip())


def post_id_from_url(text):
    """The post id in an x.com / twitter.com status link, or a bare id."""
    text = (text or '').strip()
    if text.isdigit():
        return text
    m = STATUS_URL.search(text)
    return m.group(1) if m else None


@dataclass
class Page:
    posts: list = field(default_factory=list)   # dicts: id, text, author (dict), metrics …
    newest_id: str = ''
    posts_read: int = 0
    users_read: int = 0


def _get(path, params):
    token = os.getenv('X_BEARER_TOKEN', '').strip()
    if not token:
        raise XError('X_BEARER_TOKEN is not set.')
    try:
        r = requests.get(f'{API}{path}', params=params, timeout=TIMEOUT,
                         headers={'Authorization': f'Bearer {token}', 'User-Agent': 'rbt-reply-desk/1.0'})
    except requests.RequestException as exc:
        raise XError(f'Could not reach the X API: {exc}') from exc
    if r.status_code == 429:
        raise XError(f'X rate limit reached (resets at {r.headers.get("x-rate-limit-reset", "?")}).')
    if r.status_code in (401, 403):
        raise XError(f'X refused the request ({r.status_code}): {r.text[:300]}')
    if r.status_code == 402:
        raise XError('X says the API credits are used up (402). Top up in the Developer Console.')
    if r.status_code >= 400:
        raise XError(f'X API error {r.status_code}: {r.text[:300]}')
    return r.json()


def _page(data):
    users = {u['id']: u for u in (data.get('includes') or {}).get('users', [])}
    page = Page(newest_id=(data.get('meta') or {}).get('newest_id', ''), users_read=len(users))
    for t in data.get('data') or []:
        u = users.get(t.get('author_id'), {})
        m = t.get('public_metrics') or {}
        page.posts.append({
            'id': t['id'],
            'text': t.get('text', ''),
            'lang': t.get('lang', ''),
            'created_at': t.get('created_at'),
            'conversation_id': t.get('conversation_id', ''),
            'referenced': [(r.get('type'), r.get('id')) for r in t.get('referenced_tweets') or []],
            'likes': m.get('like_count', 0), 'replies': m.get('reply_count', 0),
            'reposts': m.get('retweet_count', 0), 'quotes': m.get('quote_count', 0),
            'impressions': m.get('impression_count', 0),
            'author': {
                'id': t.get('author_id', ''), 'handle': u.get('username', ''), 'name': u.get('name', ''),
                'followers': (u.get('public_metrics') or {}).get('followers_count', 0),
                'verified': bool(u.get('verified')),
            },
        })
    page.posts_read = len(page.posts)
    return page


def search_recent(query, since_id='', max_results=10):
    params = {'query': query, 'max_results': max(10, min(100, int(max_results))),
              'tweet.fields': TWEET_FIELDS, 'expansions': 'author_id', 'user.fields': USER_FIELDS}
    if since_id:
        params['since_id'] = since_id
    return _page(_get('/tweets/search/recent', params))


def get_post(post_id):
    data = _get(f'/tweets/{post_id}', {'tweet.fields': TWEET_FIELDS, 'expansions': 'author_id',
                                        'user.fields': USER_FIELDS})
    return _page({'data': [data['data']] if data.get('data') else [], 'includes': data.get('includes')})


def get_user(username):
    data = _get(f'/users/by/username/{username.lstrip("@")}', {'user.fields': 'public_metrics'})
    u = data.get('data') or {}
    m = u.get('public_metrics') or {}
    return {'id': u.get('id', ''), 'followers': m.get('followers_count', 0),
            'following': m.get('following_count', 0), 'posts': m.get('tweet_count', 0)}


def user_posts(user_id, since_id='', start_time=None, max_results=100):
    params = {'max_results': max(5, min(100, int(max_results))), 'tweet.fields': TWEET_FIELDS,
              'exclude': 'retweets'}
    if since_id:
        params['since_id'] = since_id
    if start_time:
        params['start_time'] = start_time.strftime('%Y-%m-%dT%H:%M:%SZ')
    return _page(_get(f'/users/{user_id}/tweets', params))
