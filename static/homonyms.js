// The Homonyms page (search/templates/homonyms.html, data from search/library.py homonym_sets).
//
// Each set of Klein homonyms is a card with a map: Klein's words on the left, the Strong's numbers
// they are linked to on the right, a line for each link. Rows have a fixed height (--row), so the
// lines are drawn from row positions without measuring the page. A Strong's number reached by two
// or more of Klein's words is a "merge" and is drawn in red. Cards are drawn 40 at a time.
(function () {
    'use strict';
    var root = document.getElementById('homonyms');
    var dataEl = document.getElementById('hmData');
    if (!root || !dataEl) return;
    var DATA = JSON.parse(dataEl.textContent);
    var SETS = DATA.sets || [];
    var ROW = 34, BATCH = 40;
    var LANG = { PBH: 'Post-Biblical Hebrew', MH: 'Medieval Hebrew', NH: 'Modern Hebrew', FW: 'Foreign word' };

    var list = document.getElementById('hmList');
    var more = document.getElementById('hmMore');
    var empty = document.getElementById('hmEmpty');
    var count = document.getElementById('hmCount');
    var search = document.getElementById('hmSearch');
    var state = { q: search.value.trim(), filter: 'all', sort: 'freq', shown: 0, rows: [] };

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
        });
    }
    // Hebrew compared without points, so בר finds בַּר, בֹּר and ברא's roots
    function bare(s) { return String(s || '').normalize('NFD').replace(/[\u0591-\u05C7]/g, ''); }

    // search text for each set: its consonants, glosses and Strong's numbers
    SETS.forEach(function (s) {
        s._t = [s.k, bare(s.h)].concat(s.m.map(function (m) { return m.g; }))
            .concat(s.S.map(function (x) { return 'h' + x.n + ' ' + x.g; })).join(' ').toLowerCase();
    });

    function matches(s, q) {
        if (!q) return true;
        var heb = /[\u05D0-\u05EA]/.test(q);
        if (heb) return s.k.indexOf(bare(q).replace(/[^\u05D0-\u05EA]/g, '')) >= 0;
        return q.toLowerCase().split(/\s+/).every(function (w) { return s._t.indexOf(w) >= 0; });
    }

    function card(s) {
        var merged = {};
        s.S.forEach(function (x) {
            merged[x.n] = s.m.filter(function (m) { return m.s.indexOf(x.n) >= 0; }).length > 1;
        });
        var rows = Math.max(s.m.length, s.S.length, 1);
        var h = rows * ROW;
        var right = {};
        s.S.forEach(function (x, j) { right[x.n] = j; });
        var lines = '';
        s.m.forEach(function (m, i) {
            m.s.forEach(function (n) {
                var j = right[n];
                if (j == null) return;
                var y1 = i * ROW + ROW / 2, y2 = j * ROW + ROW / 2;
                var cls = (merged[n] ? 'is-merge' : '') + (m.e.indexOf(n) < 0 ? ' is-guess' : '');
                lines += '<path class="' + cls + '" d="M0 ' + y1 + ' C50 ' + y1 + ' 50 ' + y2 + ' 100 ' + y2 + '"/>';
            });
            if (m.s.length) lines += '<circle cx="0" cy="' + (i * ROW + ROW / 2) + '" r="2.6"/>';
        });
        s.S.forEach(function (x, j) {
            lines += '<circle' + (merged[x.n] ? ' class="is-merge"' : '') + ' cx="100" cy="' + (j * ROW + ROW / 2) + '" r="2.6"/>';
        });
        var nMerged = s.S.filter(function (x) { return merged[x.n]; }).length;
        return '<article class="hm-card' + (s.x ? ' is-merge' : '') + '" id="set-' + esc(s.k) + '">' +
            '<div class="hm-card__h"><span class="hm-card__w" lang="he" dir="rtl">' + esc(s.h) + '</span>' +
                '<span class="hm-card__meta">' + s.m.length + ' words in Klein · ' + s.f.toLocaleString() + ' in the Bible</span>' +
                (s.x ? '<span class="hm-card__badge" title="One Strong\u2019s number holds two or more of Klein\u2019s words">merged in Strong\u2019s' + (nMerged > 1 ? ' \u00d7' + nMerged : '') + '</span>' : '') +
            '</div>' +
            '<div class="hm-map" style="--row:' + ROW + 'px">' +
                '<ol class="hm-col hm-k">' + s.m.map(function (m) {
                    return '<li' + (m.s.length ? '' : ' class="is-off" title="Not linked to a word of the Bible"') + '><b>' + esc(m.n) + '</b>' +
                        '<span class="g" title="' + esc(m.g) + '">' + esc(m.g) + '</span>' +
                        (m.l ? '<span class="hm-lang" title="' + esc(LANG[m.l] || m.l) + '">' + esc(m.l) + '</span>' : '') + '</li>';
                }).join('') + '</ol>' +
                '<svg class="hm-lines" viewBox="0 0 100 ' + h + '" preserveAspectRatio="none" style="height:' + h + 'px" aria-hidden="true">' + lines + '</svg>' +
                '<ol class="hm-col hm-s">' + s.S.map(function (x) {
                    return '<li' + (merged[x.n] ? ' class="is-merge"' : '') + '><a href="/word/hebrew/' + x.n + '/" title="Every occurrence of H' + x.n + '">H' + x.n + '</a>' +
                        '<span class="g" title="' + esc(x.g) + '">' + esc(x.g) + '</span>' +
                        '<span class="c">' + (x.c ? x.c.toLocaleString() + '\u00d7' : '') + '</span></li>';
                }).join('') + '</ol>' +
            '</div></article>';
    }

    function apply() {
        var q = state.q;
        var rows = SETS.filter(function (s) { return (state.filter === 'all' || s.x) && matches(s, q); });
        if (state.sort === 'alpha') rows = rows.slice().sort(function (a, b) { return a.k < b.k ? -1 : a.k > b.k ? 1 : 0; });
        // a Hebrew search lists the spelling itself first, then words that begin with it, then the rest
        var hq = /[\u05D0-\u05EA]/.test(q) ? bare(q).replace(/[^\u05D0-\u05EA]/g, '') : '';
        if (hq) {
            var rank = function (s) { return s.k === hq ? 0 : s.k.indexOf(hq) === 0 ? 1 : 2; };
            rows = rows.map(function (s, i) { return [rank(s), i, s]; })
                .sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; }).map(function (x) { return x[2]; });
        }
        state.rows = rows;
        state.shown = 0;
        list.innerHTML = '';
        count.textContent = rows.length.toLocaleString() + (rows.length === 1 ? ' set' : ' sets');
        empty.hidden = rows.length > 0;
        draw();
    }

    function draw() {
        var next = state.rows.slice(state.shown, state.shown + BATCH);
        list.insertAdjacentHTML('beforeend', next.map(card).join(''));
        state.shown += next.length;
        more.hidden = state.shown >= state.rows.length;
    }

    function remember() {
        var url = new URL(window.location.href);
        if (state.q) url.searchParams.set('q', state.q); else url.searchParams.delete('q');
        window.history.replaceState(null, '', url.pathname + url.search);
    }

    var timer = null;
    search.addEventListener('input', function () {
        clearTimeout(timer);
        timer = setTimeout(function () { state.q = search.value.trim(); apply(); remember(); }, 150);
    });
    root.addEventListener('click', function (e) {
        var b = e.target.closest('[data-filter], [data-sort]');
        if (!b) return;
        var key = b.dataset.filter ? 'filter' : 'sort';
        state[key] = b.dataset[key];
        b.parentElement.querySelectorAll('button').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
        apply();
    });
    more.addEventListener('click', draw);
    // draw the next batch before the reader reaches the end of the list
    if ('IntersectionObserver' in window) {
        new IntersectionObserver(function (entries) {
            if (entries[0].isIntersecting && !more.hidden) draw();
        }, { rootMargin: '600px' }).observe(more);
    }
    apply();
})();
