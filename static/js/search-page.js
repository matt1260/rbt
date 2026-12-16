/*
 * The search page (search/templates/search_input.html).
 *
 * Asks /api/find/ as you type (search/views/find_views.py) and draws: go-to cards for
 * references and Strong's numbers, word cards, verses or footnotes with the matches marked, a
 * ribbon of the books showing where the verses are, and "Other languages" from /api/live/.
 * The address bar follows the search, so Back, reload and shared links all work.
 *
 * Keys: "/" focuses the box; Enter opens a reference ("ps 23") or keeps the search in the
 * history; Down moves into the results, Up/Down between them, Escape back to the box.
 */
(function () {
    'use strict';

    var root = document.getElementById('sx');
    if (!root) return;

    var $ = function (id) { return document.getElementById(id); };
    var input = $('sxInput'), form = $('sxForm'), clearBtn = $('sxClear');
    var tools = $('sxTools'), canon = $('sxCanon'), readout = $('sxReadout');
    var statusEl = $('sxStatus'), goEl = $('sxGo'), wordsEl = $('sxWords'), wordGrid = $('sxWordGrid');
    var list = $('sxResults'), more = $('sxMore'), empty = $('sxEmpty'), start = $('sxStart');
    var bookChip = $('sxBookChip');
    var BOOKS = JSON.parse($('sxBooks').textContent || '[]');
    var BOOK = {};
    BOOKS.forEach(function (b, i) { b.i = i; BOOK[b.slug] = b; });

    var PAGE = 30;
    var state = {
        q: input.value.trim(), tab: root.dataset.tab || 'verses', t: root.dataset.t || 'all',
        book: root.dataset.book || '', offset: 0, total: 0, data: null,
        lastBook: null, lastTier: null, langPage: 1
    };
    var timer = null, controller = null, seq = 0, retryTimer = null;

    var HEBREW = /[֐-׿]/, GREEK = /[Ͱ-Ͽἀ-῿]/;
    var LANGUAGE_NAMES = null;
    try { LANGUAGE_NAMES = new Intl.DisplayNames(['en'], { type: 'language' }); } catch (e) {}

    // ---------------------------------------------------------------- helpers
    function esc(text) {
        return String(text == null ? '' : text).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }
    function fmt(n) { return (n || 0).toLocaleString('en'); }
    function plural(n, one, many) { return fmt(n) + ' ' + (n === 1 ? one : (many || one + 's')); }
    function el(tag, cls, html) {
        var node = document.createElement(tag);
        if (cls) node.className = cls;
        if (html != null) node.innerHTML = html;
        return node;
    }
    // text with only <mark> kept (the older translations API sends HTML from the database)
    function onlyMarks(html) {
        var doc = new DOMParser().parseFromString('<div>' + (html || '') + '</div>', 'text/html');
        var out = '';
        (function walk(node) {
            node.childNodes.forEach(function (child) {
                if (child.nodeType === 3) out += esc(child.nodeValue);
                else if (child.nodeType === 1) {
                    var tag = child.tagName.toLowerCase();
                    if (tag === 'script' || tag === 'style') return;
                    if (tag === 'mark') out += '<mark>';
                    else if (tag === 'br' || tag === 'p' || tag === 'div') out += ' ';
                    walk(child);
                    if (tag === 'mark') out += '</mark>';
                }
            });
        })(doc.body.firstChild);
        return out.replace(/\s+/g, ' ').trim();
    }
    function scriptClass(text) {
        if (HEBREW.test(text)) return 'he';
        if (GREEK.test(text)) return 'gr';
        return '';
    }
    function setLoading(on) { root.classList.toggle('loading', !!on); }

    // ---------------------------------------------------------------- address bar
    function urlFor(s) {
        var p = new URLSearchParams();
        if (s.q) p.set('q', s.q);
        if (s.q && s.tab !== 'verses') p.set('tab', s.tab);
        if (s.q && s.t !== 'all') p.set('t', s.t);
        if (s.q && s.book) p.set('book', s.book);
        var qs = p.toString();
        return '/search/' + (qs ? '?' + qs : '');
    }
    function remember(push) {
        var url = urlFor(state);
        if (url === location.pathname + location.search) return;
        var entry = { q: state.q, tab: state.tab, t: state.t, book: state.book };
        if (push) history.pushState(entry, '', url); else history.replaceState(entry, '', url);
        document.title = state.q ? '“' + state.q + '” — Search the Real Bible Translation'
                                 : 'Search the Real Bible Translation';
    }
    window.addEventListener('popstate', function () {
        var p = new URLSearchParams(location.search);
        state.q = (p.get('q') || '').trim();
        state.tab = p.get('tab') || 'verses';
        state.t = p.get('t') || 'all';
        state.book = p.get('book') || '';
        input.value = state.q;
        syncInput();
        run({ fresh: true, keepUrl: true });
    });

    // ---------------------------------------------------------------- the box
    function syncInput() {
        var v = input.value;
        input.parentNode.classList.toggle('has-text', v.length > 0);
        input.classList.toggle('he', HEBREW.test(v));
        input.classList.toggle('gr', !HEBREW.test(v) && GREEK.test(v));
    }
    input.addEventListener('input', function () {
        syncInput();
        clearTimeout(timer);
        var q = input.value.trim();
        timer = setTimeout(function () {
            if (q === state.q) return;
            state.q = q;
            state.book = '';
            state.t = 'all';
            run({ fresh: true });
        }, q.length < 3 ? 260 : 170);
    });
    form.addEventListener('submit', function (e) {
        e.preventDefault();
        clearTimeout(timer);
        var q = input.value.trim();
        var go = state.data && state.data.q === q && state.data.go && state.data.go[0];
        if (go && (/\d/.test(q) || go.kind === 'word')) { location.href = go.url; return; }
        if (q !== state.q || !state.data) {
            state.q = q; state.book = ''; state.t = 'all';
            run({ fresh: true, push: true }).then(function () {
                var g = state.data && state.data.go && state.data.go[0];
                if (g && state.q === q && (/\d/.test(q) || g.kind === 'word')) location.href = g.url;
            });
        } else {
            remember(true);
        }
        if (window.matchMedia('(max-width: 640px)').matches) input.blur();
    });
    clearBtn.addEventListener('click', function () {
        input.value = '';
        syncInput();
        state.q = '';
        run({ fresh: true, push: true });
        input.focus();
    });
    document.addEventListener('keydown', function (e) {
        var t = e.target;
        var typing = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable);
        if (e.key === '/' && !typing && !e.metaKey && !e.ctrlKey && !e.altKey) {
            e.preventDefault();
            input.focus();
            input.select();
        }
    });
    input.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowDown') {
            var first = goEl.querySelector('a') || list.querySelector('.sx-hit a') || wordGrid.querySelector('a');
            if (first) { e.preventDefault(); first.focus(); }
        } else if (e.key === 'Escape' && input.value) {
            e.preventDefault();
            clearBtn.click();
        }
    });
    root.addEventListener('keydown', function (e) {
        if (e.target === input || !e.target.closest) return;
        var link = e.target.closest('.sx-go a, .sx-word, .sx-hit a');
        if (!link) return;
        var links = Array.prototype.slice.call(root.querySelectorAll('.sx-go a, .sx-hit a'));
        var at = links.indexOf(link);
        if (e.key === 'ArrowDown' && at > -1 && at < links.length - 1) { e.preventDefault(); links[at + 1].focus(); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); if (at > 0) links[at - 1].focus(); else input.focus(); }
        else if (e.key === 'Escape') { e.preventDefault(); input.focus(); }
    });

    // examples
    root.querySelectorAll('.sx-try button').forEach(function (b) {
        b.addEventListener('click', function () {
            input.value = b.textContent.trim();
            syncInput();
            state.q = input.value; state.book = ''; state.t = 'all'; state.tab = 'verses';
            run({ fresh: true, push: true });
            input.focus();
        });
    });

    // ---------------------------------------------------------------- keyboards
    var LAYOUTS = {
        hebrew: ['קראטוןםפ', 'שדגכעיחלךף', 'זסבהנמצתץ'],
        greek: ['ςερτυθιοπ', 'ασδφγηξκλ', 'ζχψωβνμ']
    };
    root.querySelectorAll('.sx-kb').forEach(function (pad) {
        var name = pad.dataset.kb;
        LAYOUTS[name].forEach(function (row) {
            var r = el('div', 'sx-kb-row');
            Array.from(row).forEach(function (c) {
                var b = el('button', '', esc(c));
                b.type = 'button';
                b.dataset.c = c;
                b.setAttribute('aria-label', c);
                r.appendChild(b);
            });
            pad.appendChild(r);
        });
        var r = el('div', 'sx-kb-row');
        [['space', 'Space'], ['back', '⌫ Delete'], ['clear', 'Clear']].forEach(function (k) {
            var b = el('button', 'wide', esc(k[1]));
            b.type = 'button';
            b.dataset.act = k[0];
            r.appendChild(b);
        });
        pad.appendChild(r);
        pad.addEventListener('mousedown', function (e) { e.preventDefault(); });   // keep the caret
        pad.addEventListener('click', function (e) {
            var b = e.target.closest('button');
            if (!b) return;
            var v = input.value, s = input.selectionStart == null ? v.length : input.selectionStart;
            var en = input.selectionEnd == null ? v.length : input.selectionEnd;
            if (b.dataset.act === 'clear') { v = ''; s = en = 0; }
            else if (b.dataset.act === 'back') {
                if (s === en && s > 0) s -= 1;
                v = v.slice(0, s) + v.slice(en); en = s;
            } else {
                var c = b.dataset.act === 'space' ? ' ' : b.dataset.c;
                v = v.slice(0, s) + c + v.slice(en); s = en = s + c.length;
            }
            input.value = v;
            input.focus();
            try { input.setSelectionRange(s, s); } catch (err) {}
            input.dispatchEvent(new Event('input'));
        });
    });
    root.querySelectorAll('.sx-keys button').forEach(function (b) {
        b.addEventListener('click', function () {
            var pad = $(b.getAttribute('aria-controls'));
            var open = pad.hidden;
            root.querySelectorAll('.sx-kb').forEach(function (p) { p.hidden = true; });
            root.querySelectorAll('.sx-keys button').forEach(function (x) { x.setAttribute('aria-pressed', 'false'); });
            pad.hidden = !open;
            b.setAttribute('aria-pressed', open ? 'true' : 'false');
            input.focus();
        });
    });

    // ---------------------------------------------------------------- tabs and filters
    root.querySelectorAll('.sx-tabs button').forEach(function (b) {
        b.addEventListener('click', function () {
            if (state.tab === b.dataset.tab) return;
            state.tab = b.dataset.tab;
            run({ fresh: true, push: true });
        });
    });
    root.querySelectorAll('.sx-filters button[data-t]').forEach(function (b) {
        b.addEventListener('click', function () {
            if (b.disabled || (state.t === b.dataset.t && !state.book)) return;
            state.t = b.dataset.t;
            state.book = '';
            run({ fresh: true, push: true });
        });
    });
    bookChip.addEventListener('click', function () {
        state.book = '';
        run({ fresh: true, push: true });
    });

    // the books ribbon: each book as wide as the square root of its chapters
    (function buildCanon() {
        var parts = ['ot', 'nt', 'apoc'];
        parts.forEach(function (part, pi) {
            if (pi) canon.appendChild(el('span', 'gap'));
            BOOKS.filter(function (b) { return b.t === part; }).forEach(function (b) {
                var btn = el('button', '', '<i></i>');
                btn.type = 'button';
                btn.dataset.slug = b.slug;
                btn.style.setProperty('--w', Math.sqrt(Math.max(b.chapters, 4)).toFixed(2));
                btn.setAttribute('aria-label', b.name);
                btn.tabIndex = -1;
                b.btn = btn;
                canon.appendChild(btn);
            });
        });
        var label = el('span');
        readout.appendChild(label);
        function show(btn) {
            var b = BOOK[btn.dataset.slug];
            var n = btn.dataset.count ? ' · ' + plural(+btn.dataset.count, 'verse') : '';
            label.textContent = b.name + n;
            var box = canon.getBoundingClientRect(), r = btn.getBoundingClientRect();
            var x = r.left + r.width / 2 - box.left;
            label.className = x < 70 ? 'edge-l' : (x > box.width - 70 ? 'edge-r' : '');
            label.style.setProperty('--x', (label.className === 'edge-l' ? 0 : label.className === 'edge-r' ? box.width : x) + 'px');
        }
        function settle() {
            var on = state.book && BOOK[state.book] && BOOK[state.book].btn;
            if (on) show(on); else label.textContent = '';
        }
        canon.addEventListener('mouseover', function (e) { var b = e.target.closest('button'); if (b) show(b); });
        canon.addEventListener('mouseleave', settle);
        canon.addEventListener('focusin', function (e) { var b = e.target.closest('button'); if (b) show(b); });
        canon.addEventListener('focusout', settle);
        canon.addEventListener('click', function (e) {
            var b = e.target.closest('button');
            if (!b || !b.classList.contains('hit')) return;
            state.book = state.book === b.dataset.slug ? '' : b.dataset.slug;
            if (state.book) state.t = 'all';
            if (state.tab === 'languages') state.tab = 'verses';
            run({ fresh: true, push: true });
        });
        canon.settle = settle;
    })();

    function drawTools(data) {
        var verses = data.verses || {}, notes = data.notes || {}, byT = data.by_t || {};
        var tabs = root.querySelectorAll('.sx-tabs button');
        tabs.forEach(function (b) {
            b.setAttribute('aria-selected', b.dataset.tab === state.tab ? 'true' : 'false');
            var n = b.querySelector('.n');
            if (!n) return;
            n.textContent = b.dataset.tab === 'verses' ? fmt(verses.total) : fmt(notes.total);
        });
        var filters = $('sxFilters');
        filters.hidden = state.tab === 'languages';
        filters.querySelectorAll('button[data-t]').forEach(function (b) {
            var n = byT[b.dataset.t] || 0;
            b.querySelector('.n').textContent = fmt(n);
            b.setAttribute('aria-pressed', !state.book && state.t === b.dataset.t ? 'true' : 'false');
            b.disabled = !n && b.dataset.t !== 'all';
        });
        if (state.book && BOOK[state.book]) {
            bookChip.hidden = false;
            bookChip.innerHTML = esc(BOOK[state.book].name) + ' <span aria-hidden="true">×</span>';
        } else bookChip.hidden = true;
        var counts = {};
        (data.books || []).forEach(function (b) { counts[b.slug] = b.count; });
        var max = Math.max.apply(null, [1].concat((data.books || []).map(function (b) { return b.count; })));
        BOOKS.forEach(function (b) {
            if (!b.btn) return;
            var n = counts[b.slug] || 0;
            b.btn.classList.toggle('hit', n > 0);
            b.btn.classList.toggle('on', state.book === b.slug);
            b.btn.dataset.count = n || '';
            b.btn.tabIndex = n > 0 ? 0 : -1;
            b.btn.setAttribute('aria-label', b.name + (n ? ', ' + plural(n, 'verse') : ', no verses'));
            b.btn.style.setProperty('--h', n ? (5 + 17 * Math.log(1 + n) / Math.log(1 + max)).toFixed(1) + 'px' : '3px');
        });
        canon.hidden = readout.hidden = state.tab === 'languages' || !verses.total && !state.book;
        canon.settle();
    }

    // ---------------------------------------------------------------- drawing
    function drawGo(go, q) {
        goEl.innerHTML = '';
        goEl.classList.remove('books');
        var refLike = /\d/.test(q) || (go && go[0] && go[0].kind === 'word');
        if (go && go.length && !refLike) {
            // a plain word that is also the start of a book's name ("light" -> Luke, Light Giver)
            goEl.classList.add('books');
            goEl.appendChild(el('span', 'lead', go.length > 1 ? 'Books' : 'Book'));
            go.forEach(function (g) {
                var a = el('a', 'chip');
                a.href = g.url;
                a.innerHTML = esc(g.label) + (g.sub ? ' <small>' + esc(g.sub) + '</small>' : '') + ' <span aria-hidden="true">→</span>';
                goEl.appendChild(a);
            });
            return;
        }
        (go || []).forEach(function (g, i) {
            var a = el('a', i === 0 ? 'main' : 'minor');
            a.href = g.url;
            var pre = g.preview && g.preview.text ? '<p class="pre">' + esc(g.preview.text) + '</p>' : '';
            a.innerHTML = '<span class="arrow" aria-hidden="true">→</span><span class="body"><b>' + esc(g.label) + '</b>' +
                (g.sub ? '<small>' + esc(g.sub) + '</small>' : '') + pre + '</span>' +
                (i === 0 ? '<kbd aria-hidden="true">Enter</kbd>' : '');
            goEl.appendChild(a);
        });
    }

    var WORDS_SHOWN = 4;
    function drawWords(words) {
        wordGrid.innerHTML = '';
        wordsEl.hidden = !(words && words.length) || state.tab === 'languages';
        var toggle = $('sxWordsMore');
        if (toggle) toggle.remove();
        (words || []).forEach(function (w, n) {
            var a = el('a', 'sx-word');
            a.href = w.url;
            var lemmaCls = w.lang === 'hebrew' ? 'he' : 'gr';
            var renders = (w.renders || []).filter(function (r) { return r; }).slice(0, 3);
            a.innerHTML =
                '<div class="sx-word-top"><span class="lemma ' + lemmaCls + '" lang="' + (w.lang === 'hebrew' ? 'he' : 'grc') + '">' +
                esc(w.lemma) + '</span><span class="num">' + esc(w.strongs) + '</span></div>' +
                (w.translit ? '<div class="tr">' + esc(w.translit) + '</div>' : '') +
                (renders.length ? '<div class="rend">' + renders.map(esc).join(' · ') + '</div>' : '') +
                '<div class="count">' + plural(w.count, 'occurrence') + ' →</div>';
            a.setAttribute('aria-label', w.lemma + ', ' + w.strongs + (renders[0] ? ', ' + renders[0] : '') + ', ' + plural(w.count, 'occurrence'));
            if (n >= WORDS_SHOWN) a.hidden = true;
            wordGrid.appendChild(a);
        });
        if (words && words.length > WORDS_SHOWN) {
            var rest = words.length - WORDS_SHOWN;
            var b = el('button', 'sx-link sx-words-more', 'Show ' + rest + ' more ' + (rest === 1 ? 'word' : 'words'));
            b.type = 'button';
            b.id = 'sxWordsMore';
            b.addEventListener('click', function () {
                wordGrid.querySelectorAll('.sx-word[hidden]').forEach(function (x) { x.hidden = false; });
                b.remove();
            });
            wordsEl.appendChild(b);
        }
    }

    function sep(text, small, cls) {
        var li = el('li', 'sx-sep' + (cls ? ' ' + cls : ''));
        li.setAttribute('role', 'presentation');
        li.innerHTML = esc(text) + (small ? ' <small>' + esc(small) + '</small>' : '');
        return li;
    }

    function drawVerses(data, append) {
        var v = data.verses || {};
        var multi = v.phrase_total > 0 && v.phrase_total < v.total;
        var perBook = {};
        (data.books || []).forEach(function (b) { perBook[b.slug] = b.count; });
        (v.items || []).forEach(function (it) {
            var tier = it.phrase ? 'phrase' : 'rest';
            if (multi && tier !== state.lastTier) {
                list.appendChild(sep(tier === 'phrase' ? 'The words together' : 'All the words, apart',
                    tier === 'phrase' ? plural(v.phrase_total, 'verse') : plural(v.total - v.phrase_total, 'verse')));
                state.lastTier = tier;
                state.lastBook = null;
            }
            if (!state.book && it.book !== state.lastBook && !(multi && tier === 'phrase')) {
                list.appendChild(sep(BOOK[it.book] ? BOOK[it.book].name : it.book,
                    !multi && perBook[it.book] ? plural(perBook[it.book], 'verse') : '', 'book'));
                state.lastBook = it.book;
            }
            var li = el('li', 'sx-hit');
            var a = el('a');
            a.href = it.url;
            var html = '<div class="sx-ref"><b>' + esc(it.ref) + '</b>' +
                (it.title ? '<small>' + esc(it.title) + '</small>' : '') +
                (multi && it.phrase && v.phrase_total ? '' : '') + '</div>';
            (it.texts || []).forEach(function (tx) {
                var cls = tx.script === 'hebrew' ? 'he' : (tx.script === 'greek' ? 'gr' : '');
                var lang = tx.script === 'hebrew' ? ' lang="he" dir="rtl"' : (tx.script === 'greek' ? ' lang="grc"' : '');
                html += '<div class="sx-text"><span class="lab">' + esc(tx.label) + '</span><span class="snip ' + cls + '"' + lang + '>' + tx.html + '</span></div>';
            });
            a.innerHTML = html;
            li.appendChild(a);
            list.appendChild(li);
        });
    }

    function drawNotes(data) {
        (data.notes.items || []).forEach(function (it) {
            if (!state.book && it.book !== state.lastBook) {
                list.appendChild(sep(BOOK[it.book] ? BOOK[it.book].name : it.book, '', 'book'));
                state.lastBook = it.book;
            }
            var li = el('li', 'sx-hit');
            var a = el('a');
            a.href = it.url;
            a.innerHTML = '<div class="sx-ref"><b>' + esc(it.ref) + '</b></div>' +
                '<div class="sx-text"><span class="lab">Footnote</span><span class="snip note">' + it.html + '</span></div>';
            li.appendChild(a);
            list.appendChild(li);
        });
    }

    function drawLanguages(data, append) {
        var items = (data.results && data.results.translations) || [];
        items.forEach(function (r) {
            var li = el('li', 'sx-hit');
            var a = el('a');
            a.href = r.url || '#';
            var code = (r.language || '').toLowerCase();
            var name = code;
            try { name = (LANGUAGE_NAMES && LANGUAGE_NAMES.of(code)) || code; } catch (e) {}
            var text = onlyMarks(r.text);
            var rtl = /^(he|ar|fa|ur|yi)/.test(code);
            a.innerHTML = '<div class="sx-ref"><b>' + esc(r.book + ' ' + r.chapter + ':' + r.verse) + '</b><em>' + esc(name) + '</em></div>' +
                '<div class="sx-text"><span class="lab">' + esc(code.toUpperCase()) + '</span><span class="snip" lang="' + esc(code) + '"' + (rtl ? ' dir="rtl"' : '') + '>' + text + '</span></div>';
            li.appendChild(a);
            list.appendChild(li);
        });
    }

    function drawStatus(data) {
        var v = data.verses || {}, n = data.notes || {};
        var where = state.book && BOOK[state.book] ? ' in ' + BOOK[state.book].name :
            ({ ot: ' in the Hebrew Scriptures', nt: ' in the New Testament', apoc: ' beyond the canon' }[state.t] || '');
        var parts = [];
        if (state.tab === 'notes') parts.push('<strong>' + plural(n.total, 'footnote') + '</strong>' + where);
        else parts.push('<strong>' + plural(v.total, 'verse') + '</strong>' + where);
        if (state.tab === 'verses' && n.total) parts.push(plural(n.total, 'footnote'));
        if (state.tab === 'notes' && v.total) parts.push(plural(v.total, 'verse'));
        statusEl.innerHTML = parts.join(' · ') + (data.took_ms != null ? ' <span class="ms">· ' + Math.max(1, Math.round(data.took_ms)) + ' ms</span>' : '');
    }

    function drawEmpty(data) {
        var q = state.q;
        var words = q.split(/\s+/).filter(Boolean);
        var tips = [];
        if (state.book || state.t !== 'all') tips.push('<li>Look <button type="button" data-do="everywhere">everywhere</button> instead of only' + (state.book ? ' in ' + esc(BOOK[state.book].name) : ' in part of the Bible') + '.</li>');
        if (/"/.test(q)) tips.push('<li>Take away the quotation marks to find the words apart: <button type="button" data-do="unquote">' + esc(q.replace(/"/g, '')) + '</button>.</li>');
        if (words.length > 1 && !/"/.test(q)) tips.push('<li>Try fewer words; every word has to be in the verse.</li>');
        if (state.tab !== 'notes' && data.notes && data.notes.total) tips.push('<li>It is in <button type="button" data-do="notes">' + plural(data.notes.total, 'footnote') + '</button>.</li>');
        if (!HEBREW.test(q) && !GREEK.test(q)) tips.push('<li>Look in the <button type="button" data-do="languages">other languages</button> the translation is read in.</li>');
        var word = (data.words || []).filter(function (w) { return w.exact; })[0];
        if (word && state.tab === 'verses') {
            // a transliteration ("hayah"): the English renders the word, so send them to it
            var he = word.lang === 'hebrew';
            var renders = (word.renders || []).filter(Boolean).slice(0, 2);
            empty.innerHTML = '<h2>“' + esc(q) + '” is the ' + (he ? 'Hebrew' : 'Greek') + ' word <span class="' + (he ? 'he' : 'gr') +
                '" lang="' + (he ? 'he' : 'grc') + '">' + esc(word.lemma) + '</span></h2>' +
                '<p>The translation puts it into English' + (renders.length ? ' (“' + renders.map(esc).join('”, “') + '”)' : '') +
                ', so its letters are not in the verses' + (state.book || state.t !== 'all' ? ' here' : '') + '. ' +
                '<a class="sx-link" href="' + esc(word.url) + '">See all ' + plural(word.count, 'place') + ' it stands →</a></p>' +
                (tips.length ? '<ul>' + tips.join('') + '</ul>' : '');
            empty.hidden = false;
            return;
        }
        tips.push('<li>The RBT often renders a word differently from other Bibles; try the Hebrew or Greek word, or its transliteration: <button type="button" data-do="try">hayah</button>, <button type="button" data-do="try">logos</button>.</li>');
        empty.innerHTML = '<h2>Nothing for “' + esc(q) + '”' + (state.tab === 'notes' ? ' in the footnotes' : '') + '</h2><ul>' + tips.join('') + '</ul>';
        empty.hidden = false;
    }
    empty.addEventListener('click', function (e) {
        var b = e.target.closest('button[data-do]');
        if (!b) return;
        var act = b.dataset.do;
        if (act === 'everywhere') { state.book = ''; state.t = 'all'; }
        else if (act === 'unquote') { input.value = state.q = state.q.replace(/"/g, ''); syncInput(); }
        else if (act === 'notes') state.tab = 'notes';
        else if (act === 'languages') state.tab = 'languages';
        else if (act === 'try') { input.value = state.q = b.textContent.trim(); state.book = ''; state.t = 'all'; state.tab = 'verses'; syncInput(); }
        run({ fresh: true, push: true });
    });

    // ---------------------------------------------------------------- fetching
    function reset() {
        list.innerHTML = '';
        empty.hidden = true;
        more.hidden = true;
        state.offset = 0;
        state.lastBook = null;
        state.lastTier = null;
        state.langPage = 1;
    }

    function apiUrl(offset) {
        if (state.tab === 'languages') {
            var p = new URLSearchParams({ q: state.q, translations_only: '1', limit: String(PAGE), page: String(state.langPage) });
            return '/api/live/?' + p.toString();
        }
        var p2 = new URLSearchParams({ q: state.q, tab: state.tab, t: state.t, offset: String(offset), limit: String(PAGE) });
        if (state.book) p2.set('book', state.book);
        return '/api/find/?' + p2.toString();
    }

    function run(opts) {
        opts = opts || {};
        clearTimeout(retryTimer);
        if (!opts.keepUrl) remember(!!opts.push);
        if (!state.q) {
            if (controller) controller.abort();
            setLoading(false);
            reset();
            state.data = null;
            tools.hidden = true;
            goEl.innerHTML = '';
            wordsEl.hidden = true;
            statusEl.textContent = '';
            start.hidden = false;
            return Promise.resolve();
        }
        start.hidden = true;
        if (controller) controller.abort();
        controller = new AbortController();
        var mine = ++seq;
        var append = !!opts.append;
        setLoading(true);
        return fetch(apiUrl(append ? state.offset : 0), { signal: controller.signal, headers: { Accept: 'application/json' } })
            .then(function (r) {
                return r.json().catch(function () { return { error: 'The search answered with an error (' + r.status + ').' }; });
            })
            .then(function (data) {
                if (mine !== seq) return;
                setLoading(false);
                if (data.warming) {
                    statusEl.innerHTML = 'Preparing the search index. This takes a few seconds the first time…';
                    drawGo(data.go, state.q);
                    retryTimer = setTimeout(function () { run({ fresh: true, keepUrl: true }); }, 2000);
                    return;
                }
                if (data.error) {
                    statusEl.innerHTML = '<span class="sx-error">' + esc(data.error) + ' <button type="button" class="sx-link" id="sxRetry">Try again</button></span>';
                    var retry = $('sxRetry');
                    if (retry) retry.addEventListener('click', function () { run({ fresh: true, keepUrl: true }); });
                    return;
                }
                show(data, append);
            })
            .catch(function (err) {
                if (err && err.name === 'AbortError') return;
                if (mine !== seq) return;
                setLoading(false);
                statusEl.innerHTML = '<span class="sx-error">The search could not be reached. <button type="button" class="sx-link" id="sxRetry">Try again</button></span>';
                var retry = $('sxRetry');
                if (retry) retry.addEventListener('click', function () { run({ fresh: true, keepUrl: true }); });
            });
    }

    function show(data, append) {
        if (state.tab === 'languages') {
            if (!append) {
                reset();
                tools.hidden = false;
                drawTools(state.data || { verses: {}, notes: {} });
                goEl.innerHTML = '';
                wordsEl.hidden = true;
            }
            drawLanguages(data, append);
            var total = data.total || 0;
            var shown = list.querySelectorAll('.sx-hit').length;
            statusEl.innerHTML = '<strong>' + plural(total, 'verse') + '</strong> in other languages';
            more.hidden = shown >= total;
            if (!total) {
                empty.innerHTML = '<h2>Nothing for “' + esc(state.q) + '” in other languages</h2>' +
                    '<p>Other languages are searched for the words as typed. <button type="button" data-do="everywhere">Back to the verses</button></p>';
                empty.querySelector('button').addEventListener('click', function (e) { e.stopPropagation(); state.tab = 'verses'; run({ fresh: true, push: true }); });
                empty.hidden = false;
            }
            return;
        }
        if (!append) {
            reset();
            state.data = data;
            tools.hidden = !data.query_ok;
            drawGo(data.go, state.q);
            drawWords(data.words);
            drawTools(data);
        }
        var section = state.tab === 'notes' ? data.notes : data.verses;
        if (state.tab === 'notes') drawNotes(data); else drawVerses(data, append);
        state.offset = (append ? state.offset : 0) + (section.items || []).length;
        state.total = section.total || 0;
        more.hidden = state.offset >= state.total;
        more.textContent = 'Show more (' + fmt(state.total - state.offset) + ' left)';
        if (!append) {
            if (!data.query_ok) {
                statusEl.innerHTML = state.q.length < 2 ? 'Keep typing…' : '';
                tools.hidden = true;
            } else {
                drawStatus(data);
                if (!state.total && !(data.go || []).length && !(data.words || []).length) drawEmpty(data);
                else if (!state.total) drawEmpty(data);
            }
            if ((data.go || []).length && /\d/.test(state.q) && !state.total) {
                tools.hidden = true;
                empty.hidden = true;
                statusEl.textContent = '';
            }
        }
    }

    function loadMore() {
        if (more.hidden || root.classList.contains('loading')) return;
        if (state.tab === 'languages') state.langPage += 1;
        run({ append: true, keepUrl: true });
    }
    more.addEventListener('click', loadMore);
    if ('IntersectionObserver' in window) {
        new IntersectionObserver(function (entries) {
            if (entries.some(function (e) { return e.isIntersecting; })) loadMore();
        }, { rootMargin: '600px 0px' }).observe(more);
    }

    // ---------------------------------------------------------------- first paint
    syncInput();
    var initial = null;
    try { initial = JSON.parse($('sxInitial').textContent || 'null'); } catch (e) {}
    if (state.q) {
        if (initial && initial.q === state.q) {
            history.replaceState({ q: state.q, tab: state.tab, t: state.t, book: state.book }, '', urlFor(state));
            show(initial, false);
        } else {
            run({ fresh: true });
        }
    }
})();
