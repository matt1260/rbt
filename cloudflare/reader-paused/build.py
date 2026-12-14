"""Build worker.js (a Cloudflare Worker for read.realbible.tech while the Northflank app is paused) from page.html.

Every page request gets the placeholder with 503 + Retry-After, so search engines treat it as temporary.
Assets/API calls get a short plain-text 503. /.well-known/ passes through to the origin.
"""
import json
from pathlib import Path

here = Path(__file__).parent
html = (here / 'page.html').read_text()

worker = """const HTML = %s;

const NOT_PAGES = /^\\/(static|media|api|donations|funding-notice|update_count|stats|crypto)\\//;

export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname.startsWith('/.well-known/')) return fetch(request);
    if (url.pathname === '/robots.txt') {
      return new Response('User-agent: *\\nAllow: /\\n', { headers: { 'content-type': 'text/plain; charset=utf-8' } });
    }
    const headers = { 'retry-after': '86400', 'cache-control': 'no-store' };
    const accept = request.headers.get('accept') || '';
    const looksLikePage = !NOT_PAGES.test(url.pathname) && !/\\.[a-z0-9]{2,5}$/i.test(url.pathname);
    if ((request.method === 'GET' || request.method === 'HEAD') && (accept.includes('text/html') || looksLikePage)) {
      return new Response(request.method === 'HEAD' ? null : HTML,
        { status: 503, headers: { ...headers, 'content-type': 'text/html; charset=utf-8' } });
    }
    return new Response('The Real Bible Translation reader is paused.\\n',
      { status: 503, headers: { ...headers, 'content-type': 'text/plain; charset=utf-8', 'access-control-allow-origin': '*' } });
  },
};
""" % json.dumps(html)

(here / 'worker.js').write_text(worker)
print('worker.js', len(worker), 'bytes')
