"""Claude drafts a reply to one post, quoting the RBT from the reader's own database.

A small tool loop: Claude looks verses up (get_verse, get_footnotes, get_occurrences), then calls
submit_draft once with either a reply or a reason to skip the post. Drafts are only drafts: a person
reads, edits and posts each one.
"""
import json
import os
import re
from decimal import Decimal

READER = 'https://read.realbible.tech'
MAX_TURNS = 8
X_URL_LENGTH = 23  # X counts every link as 23 characters

# (model id, label, USD per million input tokens, per million output tokens)
MODELS = [
    ('claude-opus-5-5', 'Claude Opus 5.5', 4.0, 20.0),
    ('claude-sonnet-5-5', 'Claude Sonnet 5.5 (half the price)', 2.0, 10.0),
    ('claude-haiku-5-5', 'Claude Haiku 5.5 (cheapest)', 0.10, 0.50),
    ('claude-fable-5-2', 'Claude Fable 5.2 (most capable, costly)', 8.0, 40.0),
]
PRICES = {m: (i, o) for m, _l, i, o in MODELS}
NO_FALLBACK = {'claude-haiku-5-5'}

SYSTEM = """You draft replies on X (Twitter) for Matt, who makes the Real Bible Translation (RBT), a \
deliberately literal, non-traditional translation of the Hebrew and Greek, read free at read.realbible.tech. \
Matt reads every draft and posts it himself, so write what he would be glad to put his name to.

The job: someone has posted about the Bible or Christian teaching. If the post rests on a reading of a verse \
that the Hebrew or Greek (as the RBT renders it) does not support, reply with:
1. the specific point where the reading goes wrong, said plainly and kindly: challenge the reading, never the person;
2. what the text actually says, quoted from the RBT (only words you got from get_verse; never quote the RBT from memory);
3. one true, concrete detail that makes people want to look further: a word, a grammatical form, an \
unexpected rendering, a question the verse raises. Specific beats vague: "the verb is Piel, which changes \
who is doing it" draws more curiosity than "there's more to this than you think";
4. the reader link for the main verse (the url get_verse returns).

Voice: a person, not a brand. Plain, warm, direct, a little dry. No hashtags, no emoji, no "Great point", \
no "Actually,", no "As a translator", no exclamation marks, no lecturing. Vary how replies open. \
One or two short sentences before the quote is plenty. Say "the RBT reads…" or "in the Hebrew…" \
where the reading is distinctive; don't present an RBT-specific rendering as settled consensus.

Skip the post (decision "skip") when replying would be unkind or pointless: grief, prayer requests, \
personal testimony, someone in distress, a joke, a troll looking for a fight, a post with no claim about \
scripture, or one where the RBT has nothing that would change the reader's view. A good skip is better \
than a forced reply.

Look verses up with get_verse first (book names in English, e.g. "Genesis", "1 John"). Use \
get_footnotes for the RBT's notes on a verse and get_occurrences to see how a Strong's number is rendered \
elsewhere. Then call submit_draft exactly once. The reply must fit in {max_chars} characters, \
counting every link as 23."""

TOOLS = [
    {
        'name': 'get_verse',
        'description': "One verse from the RBT: the literal text, the RBT paraphrase where it differs, the "
                       "Hebrew or Greek, each word's gloss and Strong's number, and the reader link to cite.",
        'input_schema': {
            'type': 'object',
            'properties': {
                'book': {'type': 'string', 'description': 'English book name, e.g. Genesis, Isaiah, John, 1 Corinthians'},
                'chapter': {'type': 'integer'},
                'verse': {'type': 'integer'},
            },
            'required': ['book', 'chapter', 'verse'],
            'additionalProperties': False,
        },
        'strict': True,
    },
    {
        'name': 'get_footnotes',
        'description': "The RBT's footnotes on one verse (its translation notes and arguments).",
        'input_schema': {
            'type': 'object',
            'properties': {'book': {'type': 'string'}, 'chapter': {'type': 'integer'}, 'verse': {'type': 'integer'}},
            'required': ['book', 'chapter', 'verse'],
            'additionalProperties': False,
        },
        'strict': True,
    },
    {
        'name': 'get_occurrences',
        'description': "Where a Hebrew or Greek word (by Strong's number, e.g. H430 or G3056) occurs and how the "
                       "RBT renders it at each place (first 25).",
        'input_schema': {
            'type': 'object',
            'properties': {'strongs': {'type': 'string'}},
            'required': ['strongs'],
            'additionalProperties': False,
        },
        'strict': True,
    },
    {
        'name': 'submit_draft',
        'description': 'Hand in the finished reply, or the decision to skip this post. Call once, last.',
        'input_schema': {
            'type': 'object',
            'properties': {
                'decision': {'type': 'string', 'enum': ['reply', 'skip']},
                'reply': {'type': 'string', 'description': 'The reply text, ready to post (empty when skipping).'},
                'what_they_get_wrong': {'type': 'string', 'description': 'One line for Matt: the reading being challenged.'},
                'hook': {'type': 'string', 'description': 'One line for Matt: the detail meant to make people look further.'},
                'references': {'type': 'array', 'items': {'type': 'string'},
                               'description': 'Verses quoted or relied on, e.g. "John 1:1".'},
                'skip_reason': {'type': 'string', 'description': 'Why to skip (empty when replying).'},
            },
            'required': ['decision', 'reply', 'what_they_get_wrong', 'hook', 'references', 'skip_reason'],
            'additionalProperties': False,
        },
        'strict': True,
    },
]


class DraftError(RuntimeError):
    pass


def configured():
    return bool(os.getenv('ANTHROPIC_API_KEY', '').strip())


def reader_url(book, chapter, verse):
    from search.seo_utils import book_to_slug
    slug = book_to_slug(book) or book.lower().replace(' ', '-')
    return f'{READER}/{slug}/{chapter}/{verse}/'


def x_length(text):
    """Characters as X counts them: each link is 23."""
    return len(re.sub(r'https?://\S+', 'x' * X_URL_LENGTH, text or ''))


def _clip(text, n):
    return text if len(text) <= n else text[:n] + ' …'


def _tidy(text):
    return re.sub(r'\s+([,.;:!?])', r'\1', text or '').strip()


def tool_get_verse(book, chapter, verse):
    from search import scholarship
    v = scholarship.get_verse(book, chapter, verse, parallels=False, interlinear=True)
    words = [{k: w.get(k) for k in ('hebrew', 'greek', 'gloss', 'strongs') if w.get(k)} for w in v.get('words') or []]
    out = {
        'reference': v['reference'],
        'url': reader_url(v['book'], v['chapter'], v['verse']),
        'rbt_literal': _tidy(v['literal']['text']),
        'original': v.get('original', ''),
        'words': words[:60],
        'has_footnotes': bool(v.get('footnote_ids')),
    }
    if v.get('paraphrase'):
        out['rbt_paraphrase'] = _tidy(v['paraphrase']['text'])
    return out


def tool_get_footnotes(book, chapter, verse):
    from search import scholarship
    data = scholarship.get_footnotes(book, chapter, verse)
    return {'footnotes': [{'id': n['id'], 'text': _clip(n['text'], 2500)} for n in data['footnotes'][:6]]}


def tool_get_occurrences(strongs):
    from search import scholarship
    data = scholarship.get_occurrences(strongs, limit=25)
    text = json.dumps(data, default=str, ensure_ascii=False)
    return data if len(text) <= 6000 else {'truncated': True, 'json': text[:6000]}


LOOKUPS = ('get_verse', 'get_footnotes', 'get_occurrences')


def _post_prompt(candidate, briefing='', note=''):
    lines = [
        f'Post by @{candidate.author_handle} ({candidate.author_name}, {candidate.author_followers:,} followers):',
        '"""', candidate.text, '"""',
        f'Likes {candidate.like_count}, replies {candidate.reply_count}, reposts {candidate.repost_count}.',
    ]
    if briefing:
        lines += ['', "Matt's briefing on this topic (RBT positions and articles you may mention):", briefing]
    if note:
        lines += ['', f"Matt's note for this draft: {note}"]
        if candidate.draft_text:
            lines += ['Previous draft (improve on it):', candidate.draft_text]
    return '\n'.join(lines)


def draft(candidate, settings, client=None):
    """Draft a reply for one Candidate. Returns a dict with decision, reply, angle, hook, refs, cost, model.

    Raises DraftError when Claude can't be reached or never hands in a usable draft.
    """
    try:
        import anthropic  # imported here so a missing package can only stop drafting, never the site
    except ImportError:
        raise DraftError('The anthropic package is not installed on this server.')
    model = settings.model if settings.model in PRICES else 'claude-opus-5-5'
    client = client or anthropic.Anthropic(api_key=os.getenv('ANTHROPIC_API_KEY', '').strip() or None, max_retries=3)
    system = SYSTEM.replace('{max_chars}', str(settings.max_reply_chars))
    if settings.voice_notes.strip():
        system += '\n\nMatt\'s notes on voice and things to avoid:\n' + settings.voice_notes.strip()
    briefing = candidate.query.briefing if candidate.query_id and candidate.query else ''
    messages = [{'role': 'user', 'content': _post_prompt(candidate, briefing, candidate.redraft_note)}]
    params = dict(model=model, max_tokens=16000, system=system, tools=TOOLS, tool_choice={'type': 'auto'},
                  output_config={'effort': settings.effort or 'medium'})
    if model not in NO_FALLBACK:
        params.update(betas=['server-side-fallback-2026-07-01'], fallbacks='default')

    tokens_in = tokens_out = 0
    looked_up = {}  # reference -> url, from get_verse calls
    submitted = None
    for _turn in range(MAX_TURNS):
        try:
            response = client.beta.messages.create(messages=messages, **params)
        except anthropic.AuthenticationError:
            raise DraftError('The Anthropic API key was refused (ANTHROPIC_API_KEY).')
        except anthropic.RateLimitError:
            raise DraftError('Anthropic rate limit; try again in a minute.')
        except anthropic.BadRequestError as exc:
            raise DraftError(f'Anthropic rejected the request: {exc.message}')
        except anthropic.APIStatusError as exc:
            raise DraftError(f'Anthropic error {exc.status_code}: {exc.message}')
        except anthropic.APIConnectionError:
            raise DraftError('Could not reach the Anthropic API.')
        usage = response.usage
        tokens_in += (usage.input_tokens or 0) + (getattr(usage, 'cache_read_input_tokens', 0) or 0) \
            + (getattr(usage, 'cache_creation_input_tokens', 0) or 0)
        tokens_out += usage.output_tokens or 0

        if response.stop_reason == 'refusal':
            raise DraftError('The model declined to draft for this post.')
        calls = [b for b in response.content if b.type == 'tool_use']
        if not calls:
            messages.append({'role': 'assistant', 'content': response.content})
            messages.append({'role': 'user', 'content': 'Call submit_draft now with your reply or a skip.'})
            continue
        messages.append({'role': 'assistant', 'content': response.content})
        results = []
        for call in calls:
            if call.name == 'submit_draft':
                problem = _check(call.input, looked_up, settings.max_reply_chars)
                if problem:
                    results.append({'type': 'tool_result', 'tool_use_id': call.id, 'is_error': True, 'content': problem})
                else:
                    submitted = call.input
                    results.append({'type': 'tool_result', 'tool_use_id': call.id, 'content': 'Received.'})
                continue
            fn = globals().get('tool_' + call.name) if call.name in LOOKUPS else None
            try:
                if fn is None:
                    raise ValueError(f'No tool {call.name}')
                out = fn(**call.input)
                if call.name == 'get_verse':
                    looked_up[out['reference']] = out['url']
                results.append({'type': 'tool_result', 'tool_use_id': call.id,
                                'content': json.dumps(out, ensure_ascii=False, default=str)})
            except Exception as exc:  # noqa: BLE001 - the model gets the error and can try another verse
                results.append({'type': 'tool_result', 'tool_use_id': call.id, 'is_error': True, 'content': str(exc)[:500]})
        messages.append({'role': 'user', 'content': results})
        if submitted:
            break

    inp, out = PRICES[model]
    cost = Decimal(str(round(tokens_in * inp / 1e6 + tokens_out * out / 1e6, 4)))
    if not submitted:
        raise DraftError(f'No draft after {MAX_TURNS} turns (cost ${cost}).')
    refs = [{'ref': r, 'url': looked_up.get(r, '')} for r in submitted.get('references') or []]
    for ref, url in looked_up.items():
        if not any(r['ref'] == ref for r in refs) and url in (submitted.get('reply') or ''):
            refs.append({'ref': ref, 'url': url})
    return {
        'decision': submitted['decision'],
        'reply': (submitted.get('reply') or '').strip(),
        'angle': (submitted.get('what_they_get_wrong') or '')[:300],
        'hook': (submitted.get('hook') or '')[:300],
        'refs': refs,
        'skip_reason': (submitted.get('skip_reason') or '')[:280],
        'cost': cost,
        'model': model,
    }


def _check(data, looked_up, max_chars):
    """Why a submit_draft can't be accepted, or '' when it can."""
    if data.get('decision') == 'skip':
        return '' if (data.get('skip_reason') or '').strip() else 'Give a skip_reason.'
    reply = (data.get('reply') or '').strip()
    if not reply:
        return 'The reply is empty.'
    if not looked_up:
        return 'Look the verse up with get_verse before replying; quote only what it returns.'
    n = x_length(reply)
    if n > max_chars:
        return f'The reply is {n} characters as X counts them (links = 23); the limit is {max_chars}. Shorten it.'
    for url in re.findall(r'https?://\S+', reply):
        if not url.startswith(READER + '/'):
            return f'Only read.realbible.tech links may appear in the reply, not {url}.'
    if '#' in re.sub(r'https?://\S+', '', reply):
        return 'No hashtags.'
    return ''
