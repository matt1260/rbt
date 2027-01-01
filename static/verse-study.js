// Verse page word inspector (search/templates/verse.html, static/verse-study.css).
//
// Each word column (.vs-w) carries its data in data-* attributes and two <template>s: the
// lexicon popups the server renders for the OT (Strong's, Fürst, Gesenius, BDB) and the LXX
// statistics. Selecting a word fills the inspector from them. Hovering a word lights up the
// same word in the Hebrew line. How the RBT renders each word elsewhere comes from one
// request per page (/word/<language>/renderings/?n=...), made after the page has loaded; so does
// the OT Etymology section (/word/hebrew/etymology/?n=..., Klein's dictionary, search/library.py).
//
// The OT verse editor (translate/templates/ot_editor.html) uses this script as it is, so what is
// added here appears there too. Its root has data-editor: the inspector then leaves an empty
// [data-slot="edit"] under the word, announces 'vs:before-render' and 'vs:render' on the root, and
// listens there for 'vs:select' {index} and 'vs:refresh' {index, parts} (static/ot-editor.js).
//
// Under the word the inspector is one row of tabs (wordTabs() below): Edit (editor), Word parts, Lexicons,
// Etymology, Renderings and, when the verse has any, Commentators and Scrolls. Every pane is in the
// page and the closed ones are hidden, so changing tabs never redraws a field being edited.
(function () {
    'use strict';

    // Verse strip: bring the current verse into view in long chapters (sideways only, so the page does not jump).
    var strip = document.getElementById('vsVerseStrip');
    var stripCurrent = strip && strip.querySelector('.is-current');
    if (stripCurrent) strip.scrollLeft = stripCurrent.offsetLeft - strip.offsetLeft - (strip.clientWidth - stripCurrent.offsetWidth) / 2;

    var root = document.getElementById('verseStudy');
    var body = document.getElementById('vsInspectorBody');
    var aside = document.getElementById('vsInspector');
    if (!root || !body) return;

    // The side columns scroll on their own, so each must end at the bottom of the window.
    // Before the page is scrolled they start below the header; a fixed 100vh height would push
    // their last sections (e.g. "How the RBT renders it") out of reach until the page scrolls.
    var panes = Array.prototype.slice.call(root.querySelectorAll('.vs-texts__in, .vs-insp__in'));
    var fitting = false;
    function fit() {
        fitting = false;
        panes.forEach(function (el) {
            if (getComputedStyle(el).position !== 'sticky') { el.style.maxHeight = ''; return; }
            var top = Math.max(0, el.getBoundingClientRect().top);
            el.style.maxHeight = Math.max(200, window.innerHeight - top) + 'px';
        });
    }
    function queueFit() { if (!fitting) { fitting = true; window.requestAnimationFrame(fit); } }
    window.addEventListener('scroll', queueFit, { passive: true });
    window.addEventListener('resize', queueFit);
    window.addEventListener('load', queueFit);
    fit();
    var words = Array.prototype.slice.call(root.querySelectorAll('.vs-w[data-w]'));   // not the guide's sample card
    if (!words.length) { if (aside) aside.hidden = true; return; }

    var isNT = root.classList.contains('vs--nt');
    var language = root.dataset.lang;
    var NAMES = { STRONGS: "Strong's", 'STRONG\'S': "Strong's", 'FÜRST': 'Fürst', FURST: 'Fürst', GESENIUS: 'Gesenius', BDB: 'BDB' };
    var state = { sel: -1, sec: null, tab: null, renderings: null, etym: null, buhl: null, fuerst: null, parkhurst: null, jastrow: null, dss: null, qumran: null, notes: null, greek: {} };
    var etymUrl = isNT ? '' : (root.dataset.etymology || '');
    // Gesenius-Buhl in English (/word/hebrew/gesenius-buhl/?n=..., search/library.py buhl_for_words)
    var buhlUrl = etymUrl ? etymUrl.replace(/etymology\/$/, 'gesenius-buhl/') : '';
    // Fürst's articles (/word/hebrew/fuerst/?n=..., search/fuerst.py for_words)
    var fuerstUrl = etymUrl ? etymUrl.replace(/etymology\/$/, 'fuerst/') : '';
    // Parkhurst's lexicon without points (/word/hebrew/parkhurst/?n=..., search/parkhurst.py for_words)
    var parkhurstUrl = etymUrl ? etymUrl.replace(/etymology\/$/, 'parkhurst/') : '';
    // Jastrow on the Talmud and Midrash (/word/hebrew/jastrow/?n=..., search/library.py jastrow_for_words)
    var jastrowUrl = etymUrl ? etymUrl.replace(/etymology\/$/, 'jastrow/') : '';
    // the Dead Sea Scrolls that have this verse (/word/hebrew/scrolls/?slug=&c=&v=, search/scrolls.py)
    var dssUrl = etymUrl ? etymUrl.replace(/etymology\/$/, 'scrolls/') : '';
    var gkcUrl = etymUrl ? etymUrl.replace(/etymology\/$/, 'grammar/') : '';
    // the word in the non-biblical Dead Sea Scrolls (/word/hebrew/qumran/?n=..., search/qumran.py)
    var qumranUrl = etymUrl ? etymUrl.replace(/etymology\/$/, 'qumran/') : '';
    // Rashi, Ibn Ezra and Radak on this verse's words (/word/hebrew/notes/?slug=&c=&v=, search/commentators.py)
    var notesUrl = etymUrl ? etymUrl.replace(/etymology\/$/, 'notes/') : '';
    // the Greek dictionaries on one word (/word/greek/entries/?n=..., search/greek_lexicon.py), asked for when it is opened
    var greekUrl = isNT && root.dataset.renderings ? root.dataset.renderings.replace(/renderings\/$/, 'entries/') : '';
    var editor = root.hasAttribute('data-editor');
    // slug, chapter and verse: from the root's data-* (the editor), otherwise from the address
    var verseAt = root.dataset.slug ? [root.dataset.slug, root.dataset.chapter, root.dataset.verse]
        : (location.pathname.match(/\/([a-z0-9-]+)\/(\d+)\/(\d+)\/?$/) || []).slice(1);
    var verseQuery = verseAt.length ? '?slug=' + encodeURIComponent(verseAt[0]) + '&c=' + verseAt[1] + '&v=' + verseAt[2] : '';
    var mobile = window.matchMedia('(max-width: 760px)');
    // the open tab is remembered, separately for reading and editing
    var SEC_KEY = editor ? 'rbt-word-tab-edit' : 'rbt-word-tab';
    try { state.sec = window.localStorage.getItem(SEC_KEY); } catch (e) {}
    state.sec = state.sec || (editor ? 'edit' : 'parts');

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
        });
    }

    // ---- data from a word column -----------------------------------------------------
    // Every Strong's number of the word, its main one first. A word read from two roots has two
    // (Dan 2:10 ענו = H6030 and H6032), and the server renders a Fürst popup for each.
    function wordNumbers(w) {
        if (w._numbers) return w._numbers;
        var found = [strongsKey(w.dataset.number)];
        var tpl = w.querySelector('template.vs-w__lex');
        if (tpl) tpl.content.querySelectorAll('.strong-citation a[href^="/lexicon/hebrew/h"]').forEach(function (a) {
            var n = strongsKey(a.getAttribute('href'));
            if (+n < 9000) found.push(n);      // not the prefixes and suffixes
        });
        return (w._numbers = Array.from(new Set(found.filter(Boolean))));
    }
    // A second popup of the same lexicon: its entries go under the first's, without repeats.
    function mergeEntries(html, content) {
        var box = document.createElement('template');
        box.innerHTML = html;
        var key = function (n) { return n.textContent.replace(/\s+/g, ' ').trim(); };
        var seen = Array.from(box.content.children).map(key);
        Array.from(content.children).forEach(function (n) {
            if (seen.indexOf(key(n)) < 0) box.content.appendChild(n.cloneNode(true));
        });
        return box.innerHTML;
    }

    function lexicons(w) {
        var list = [];
        var tpl = w.querySelector('template.vs-w__lex');
        if (tpl) {
            var frag = tpl.content;
            frag.querySelectorAll('.popup-container').forEach(function (box) {
                if (box.parentElement && box.parentElement.closest('.popup-container')) return;
                var trigger = box.firstElementChild;
                var content = box.querySelector('.popup-content');
                if (!trigger || !content) return;
                var raw = trigger.textContent.trim();
                var label = NAMES[raw.toUpperCase()] || raw;
                var same = list.find(function (x) { return x.label === label; });
                if (same) same.html = mergeEntries(same.html, content);     // one tab per lexicon
                else list.push({ label: label, html: content.innerHTML });
            });
        }
        var buhl = buhlHTML(w);
        if (buhl) list.push({ label: 'Buhl', html: buhl });
        var fur = fuerstHTML(w);     // the whole article takes the place of the short definitions
        if (fur) {
            var at = list.findIndex(function (x) { return x.label === 'Fürst'; });
            if (at < 0) list.push({ label: 'Fürst', html: fur.html });
            else list[at].html = fur.complete ? fur.html : fur.html + list[at].html;
        }
        var par = parkhurstHTML(w);
        if (par) list.push({ label: 'Parkhurst', html: par });
        var jas = jastrowHTML(w);
        if (jas) list.push({ label: 'Jastrow', html: jas });
        var qum = qumranHTML(w);
        if (qum) list.push({ label: 'Qumran', html: qum });
        greekTabs(w).forEach(function (t) { list.push(t); });
        var links = w.querySelector('template.vs-w__links');
        if (links) list.push({ label: 'Links', html: links.innerHTML });
        return list;
    }

    function chips(w) {
        var g = function (t) { return /feminine/i.test(t) ? ' g-f' : /masculine/i.test(t) ? ' g-m' : ''; };
        if (isNT) {
            var parts = (w.dataset.morphDesc || '').split(' - ').filter(Boolean);
            return parts.map(function (seg, i) {
                var bits = i === 0 ? [seg] : seg
                    .replace(/(\d\w\w) Person/, '$1 person')
                    .replace('Middle or Passive', 'Middle or Passive')
                    .replace(/ \/ /g, ' / ')
                    .split(' ');
                return bits.map(function (b) { return '<span class="vs-chip' + g(b) + '">' + esc(b.replace(/ /g, ' ')) + '</span>'; }).join('');
            }).join('');
        }
        var segs = (w.dataset.morph || '').split(',').map(function (s) { return s.trim(); }).filter(Boolean);
        return segs.map(function (seg, si) {
            return otChips(seg) + (si < segs.length - 1 ? '<span class="vs-plus">+</span>' : '');
        }).join('');
    }

    // one segment of an OT parse ('Verb Qal infinitive construct common') as chips
    function otChips(seg) {
        var g = function (t) { return /feminine/i.test(t) ? ' g-f' : /masculine/i.test(t) ? ' g-m' : ''; };
        var parts;
        if (/^Particle definite article/.test(seg)) parts = ['Definite article'];
        else {
            seg = seg.replace('third person', '3rd person').replace('second person', '2nd person')
                .replace('first person', '1st person').replace(/^Noun common/, 'Noun').replace(/ both /, ' common-gender ');
            parts = seg.split(/\s+(?=(?:Qal|Piel|Pual|Niphal|Hiphil|Hophal|Hithpael|perfect|imperfect|sequential|participle|infinitive|imperative|jussive|cohortative|active|passive|[123](?:st|nd|rd) person|masculine|feminine|common-gender|singular|plural|dual|absolute|construct)\b)/);
        }
        return parts.map(function (p) {
            return '<span class="vs-chip' + g(p) + '">' + esc(p.replace('common-gender', 'common gender')) + '</span>';
        }).join('');
    }

    // ---- word explosion: prefixes / stem / suffixes (search/verse_study.word_parts) ---------
    var partsData = [];
    try { partsData = JSON.parse((document.getElementById('vsParts') || {}).textContent || '[]') || []; } catch (e) { partsData = []; }
    var KIND = { prefix: 'Prefix', stem: 'Stem', suffix: 'Suffix' };

    function hebSpans(p) {
        // both scripts, so the Paleo and Niqqud switches apply as they do to the cards
        return '<span class="hebrew-no-niqqud">' + esc(p.plain) + '</span><span class="hebrew-with-niqqud">' + esc(p.heb) + '</span>';
    }

    function pieceRow(parts, cls) {
        return '<div class="vx-row ' + (cls || '') + '" dir="rtl">' + parts.map(function (p, k) {
            return (k ? '<span class="vx-join" aria-hidden="true">+</span>' : '') +
                '<span class="vx-piece vx--' + p.kind + '" data-p="' + k + '">' +
                    '<span class="vx-heb" lang="he">' + hebSpans(p) + '</span>' +
                    '<i class="vx-bar" aria-hidden="true"></i>' +
                    '<span class="vx-tag' + (p.gender ? ' g-' + p.gender : '') + '">' + esc(p.gloss || KIND[p.kind]) + '</span>' +
                '</span>';
        }).join('') + '</div>';
    }

    function explodeHTML(i, burst) {
        var parts = partsData[i];
        // two or more pieces, or one stem the RBT reads as several roots
        if (!parts || !parts.length || (parts.length < 2 && !(parts[0].roots && parts[0].roots.length > 1))) return '';
        var shape = parts.map(function (p) { return KIND[p.kind].toLowerCase(); }).join(' + ');
        var list = parts.map(function (p, k) {
            var roots = p.roots && p.roots.length ? p.roots.map(function (r) {
                return '<div class="vx-root">' +
                    (r.lemma ? '<span class="vx-root__lemma" lang="he">' + esc(r.lemma) + '</span>' : '') +
                    '<span class="vx-root__gloss">' + esc(r.gloss) + (r.sense ? ' <em>· ' + esc(r.sense) + '</em>' : '') + '</span>' +
                    '<span class="vx-root__meta">' +
                        (r.lex != null ? '<button type="button" class="vx-lexbtn" data-lex="' + r.lex + '">' + esc(r.code) + '</button>' : esc(r.code)) +
                        (r.link ? '<a href="' + esc(r.link) + '">every occurrence →</a>' : '') +
                    '</span></div>';
            }).join('') : '';
            return '<li class="vx-item vx--' + p.kind + '" data-p="' + k + '">' +
                '<span class="vx-item__heb" lang="he">' + esc(p.heb) + '</span>' +
                '<div class="vx-item__body">' +
                    '<div class="vx-item__role">' + esc(p.role) + (p.pgn ? ' <span>· ' + esc(p.pgn) + '</span>' : '') +
                        (p.kind !== 'stem' && p.lex != null ? '<button type="button" class="vx-lexbtn" data-lex="' + p.lex + '">H' + esc(p.number) + '</button>' : '') +
                    '</div>' +
                    (p.kind === 'stem' ? roots : (p.gloss ? '<div class="vx-item__gloss' + (p.gender ? ' g-' + p.gender : '') + '">“' + esc(p.gloss) + '”</div>' : '')) +
                    // prefixes and suffixes say it all in their role line; the stem gets its parse
                    (p.morph && p.kind === 'stem' ? '<div class="vs-chips vx-item__parse">' + otChips(p.morph) + '</div>' : '') +
                '</div></li>';
        }).join('');
        return '<div class="vs-insp__sec vx" data-part="explode">' +
            '<div class="vs-insp__lbl">' + esc(shape) + '</div>' +
            pieceRow(parts, burst ? '' : 'is-burst') +
            '<ol class="vx-list">' + list + '</ol></div>';
    }

    function explodedParse(i) {
        // the parts list carries the parse; the Parse section only shows when it can't
        var parts = partsData[i];
        return !!(parts && explodeHTML(i, false) && parts.every(function (p) { return p.morph; }));
    }

    function jumpToLexicon(index) {
        var lexName = "Strong's";
        if (state.tab !== lexName) {
            var top = body.parentElement.scrollTop;
            state.tab = lexName;
            render();
            body.parentElement.scrollTop = top;
        }
        showPane('lexicons');
        var entries = body.querySelectorAll('.vs-lex .strongs-entry');
        var entry = entries[index];
        if (!entry) return;
        var pane = body.parentElement;
        var head = body.querySelector('.vs-insp__head');
        var offset = entry.getBoundingClientRect().top - pane.getBoundingClientRect().top - (head ? head.offsetHeight : 0) - 12;
        pane.scrollTo({ top: pane.scrollTop + offset, behavior: 'smooth' });
        body.querySelectorAll('.strongs-entry.vx-flash').forEach(function (x) { x.classList.remove('vx-flash'); });
        entry.classList.add('vx-flash');
    }

    // Interlinear: every card split at once
    var explodeBtn = document.getElementById('vxToggle');
    var il = root.querySelector('.vs-il');
    function setExploded(on) {
        if (!il) return;
        if (on && !il.dataset.vxBuilt) {
            words.forEach(function (w, k) {
                var parts = partsData[k];
                if (!parts || !parts.length) return;
                var o = w.querySelector('.vs-w__o');
                if (o) o.insertAdjacentHTML('afterend', pieceRow(parts, 'vx-row--card'));
                w.classList.add('vx-has');
            });
            il.dataset.vxBuilt = '1';
        }
        il.classList.toggle('is-exploded', on);
        if (on) window.requestAnimationFrame(function () { window.requestAnimationFrame(function () {
            il.querySelectorAll('.vx-row--card').forEach(function (r) { r.classList.add('is-burst'); });
        }); });
        else il.querySelectorAll('.vx-row--card').forEach(function (r) { r.classList.remove('is-burst'); });
        if (explodeBtn) explodeBtn.setAttribute('aria-pressed', String(on));
        try { window.localStorage.setItem('rbt-explode', on ? '1' : '0'); } catch (e) {}
        queueFit();
    }

    function lxxBars(w) {
        var tpl = w.querySelector('template.vs-w__lxx');
        if (!tpl) return '';
        var rows = [];
        tpl.content.querySelectorAll('.lxx-stats-row').forEach(function (r) {
            var label = r.querySelector('.stat-label');
            var info = r.querySelector('.stat-info');
            var m = info && info.textContent.match(/([\d.]+)%/);
            if (label && m) rows.push({ w: label.textContent.trim(), p: parseFloat(m[1]), href: (label.querySelector('a') || {}).href });
        });
        if (!rows.length) {
            var plain = tpl.content.textContent.replace(/\s+/g, ' ').trim();
            return plain ? '<div class="vs-lex">' + esc(plain) + '</div>' : '';
        }
        var max = Math.max.apply(null, rows.map(function (r) { return r.p; })) || 1;
        return '<div class="vs-bars vs-bars--lxx">' + rows.slice(0, 6).map(function (r) {
            var t = r.href ? '<a href="' + esc(r.href) + '" target="_blank" rel="noopener" style="color:inherit;text-decoration:none">' + esc(r.w) + '</a>' : esc(r.w);
            return '<div class="vs-bar"><span class="vs-bar__t" style="--w:' + Math.max(4, r.p / max * 100) + '%">' + t + '</span><span class="vs-bar__n">' + r.p + '%</span></div>';
        }).join('') + '</div>';
    }

    function glossText(w) {
        var g = w.querySelector('.vs-w__gl:not(.vs-w__gl--lex)');    // a stand-in Strong's meaning is not "this verse's rendering"
        return g ?g.textContent.replace(/\s+/g, ' ').trim().toLowerCase() : '';
    }

    function renderingsHTML(w) {
        var n = w.dataset.number;
        if (!n) return '<div class="vs-empty">No Strong’s number for this word.</div>';
        if (!state.renderings) return '<div class="vs-empty">Loading…</div>';
        var r = state.renderings[n];
        if (!r || !r.rows.length) return '<div class="vs-empty">No other renderings tagged yet.</div>';
        var max = Math.max.apply(null, r.rows.map(function (x) { return x[1]; })) || 1;
        var here = glossText(w);
        return '<div class="vs-bars">' + r.rows.map(function (x) {
            return '<div class="vs-bar' + (x[0] === here ? ' is-cur' : '') + '"' + (x[0] === here ? ' title="The rendering in this verse"' : '') +
                '><span class="vs-bar__t" style="--w:' + Math.max(4, x[1] / max * 100) + '%">' + esc(x[0]) +
                '</span><span class="vs-bar__n">' + x[1].toLocaleString() + '</span></div>';
        }).join('') + '</div>';
    }

    function renderingsLabel(w) {
        var n = w.dataset.number;
        var r = n && state.renderings && state.renderings[n];
        var meta = r ? '<small>' + r.verses.toLocaleString() + ' verses · ' + r.forms.toLocaleString() + ' renderings</small>' : '';
        return '<div class="vs-insp__lbl">How the RBT renders it' + meta + '</div>';
    }

    // ---- Gesenius-Buhl ----------------------------------------------------------------
    // Entry HTML was built on the server from escaped text (search/library.py buhl_html).
    function buhlHTML(w) {
        var n = w.dataset.number;
        var list = n && state.buhl && state.buhl.words && state.buhl.words[n];
        if (!list || !list.length) return '';
        return '<div class="lib-b__title">Gesenius\u2013Buhl \u00b7 Hebrew and Aramaic Dictionary, 1915 \u00b7 in English</div>' + list.map(function (e) {
            var long = e.body.length > 2200;
            return '<div class="lib-b">' +
                '<div class="lib-b__head"><span class="lib-e__hw" lang="he" dir="rtl">' + esc(e.headword) + '</span>' +
                    (e.homonym ? '<sup class="lib-e__hom" title="Buhl\u2019s homonym number">' + esc(e.homonym) + '</sup>' : '') +
                    (e.note ? '<span class="lib-e__match" title="' + esc(e.note) + '">' + (/inside/.test(e.note) ? 'related entry' : 'matched by meaning') + '</span>' : '') +
                    '<span class="lib-b__pages">' + (e.pages || []).map(function (p) {
                        return '<a href="' + esc(p.href) + '" title="Page ' + esc(p.printed) + ' of Gesenius\u2013Buhl, in English beside the German and the printed page">p. ' + esc(p.printed) + '</a>';
                    }).join(' ') + '</span></div>' +
                '<div class="lib-b__body' + (long ? ' is-long' : '') + '">' + e.body + '</div>' +
                (long ? '<button type="button" class="lib-b__more">Show the whole entry</button>' : '') +
                '</div>';
        }).join('') +
            '<p class="lib-credit"><a href="/library/gesenius-buhl/">Gesenius\u2013Buhl page by page</a>' +
            (state.buhl.credit ? ' \u00b7 ' + state.buhl.credit : '') + '</p>';
    }

    // ---- The Greek dictionaries (NT) ----------------------------------------------------
    // One tab per dictionary. Entry HTML was cleaned when it was imported; .gl-fold holds the tail of a long run of citations.
    function greekEntry(e) {
        var long = e.html.length > 3600 && e.html.indexOf('class="gl-u"') < 0;     // example uses are a list to read through
        return '<div class="lib-b gl">' +
            '<div class="lib-b__head"><span class="lib-e__hw" lang="grc">' + esc(e.headword) + '</span>' +
                (e.note ? '<span class="lib-e__match">' + esc(e.note) + '</span>' : '') +
                (e.page && e.link ? '<span class="lib-b__pages"><a href="' + esc(e.link) + '" target="_blank" rel="noopener">p. ' + esc(e.page) + ' \u2197</a></span>' : '') + '</div>' +
            '<div class="lib-b__body' + (long ? ' is-long' : '') + '">' +
                e.html.replace(/<span class="gl-fold" data-n="(\d+)">/g, '<button type="button" class="gl-more">+$1 citations</button> <span class="gl-fold" hidden>') + '</div>' +
            (long ? '<button type="button" class="lib-b__more">Show the whole entry</button>' : '') +
            (e.original ? '<details class="gl-orig"><summary>' + esc(e.original_title) + '</summary><div lang="' + esc(e.original_lang) + '">' + e.original + '</div></details>' : '') +
            '</div>';
    }
    function greekTabs(w) {
        var n = w.dataset.number;
        if (!greekUrl || !n) return [];
        var works = state.greek[n];
        if (!works) return [{ label: '\u2026', html: '<p class="gl-wait">Opening the dictionaries\u2026</p>' }];
        return works.map(function (k) {
            return { label: k.label, html: '<div class="lib-b__title">' + esc(k.title) + '</div>' + k.entries.map(greekEntry).join('') +
                (k.credit ? '<p class="lib-credit">' + k.credit + '</p>' : '') };
        });
    }
    function loadGreek(w) {
        var n = w.dataset.number;
        if (!greekUrl || !n || state.greek[n] || !window.fetch) return;
        fetch(greekUrl + '?n=' + n, { credentials: 'same-origin', cache: 'no-cache' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                state.greek[n] = (data.words || {})[n] || [];
                if (state.sel >= 0 && words[state.sel].dataset.number === n) rerender();
            });
    }

    // ---- Fürst ------------------------------------------------------------------------
    // Entry HTML was built when it was imported (search/fuerst.py Renderer).
    // {html, complete}: complete when every number of the word has its article, so the short
    // definitions can go. Null without an article.
    function fuerstHTML(w) {
        var all = state.fuerst && state.fuerst.words, list = [], seen = {}, complete = true;
        if (!all) return null;
        wordNumbers(w).forEach(function (n) {
            if (!all[n] || !all[n].length) { complete = false; return; }
            all[n].forEach(function (e) {
                var key = e.headword + '|' + (e.homonym || '') + '|' + e.html;
                if (!seen[key]) { seen[key] = true; list.push(e); }
            });
        });
        if (!list.length) return null;
        var html = '<div class="lib-b__title">F\u00fcrst \u00b7 Hebrew and Chaldee Lexicon, 1867</div>' + list.map(function (e) {
            var long = e.html.length > 2200;
            return '<div class="lib-b">' +
                '<div class="lib-b__head"><span class="lib-e__hw" lang="he" dir="rtl">' + esc(e.headword) + '</span>' +
                    (e.homonym ? '<sup class="lib-e__hom" title="F\u00fcrst\u2019s number for words spelled alike">' + esc(e.homonym) + '</sup>' : '') +
                    (e.note ? '<span class="lib-e__match" title="' + esc(e.note) + '">' + (/inside/.test(e.note) ? 'related entry' : 'matched by meaning') + '</span>' : '') +
                    '<span class="lib-b__pages">' + (e.pages || []).map(function (p) {
                        return '<a href="' + esc(p.href) + '" title="Page ' + esc(p.label) + ' of F\u00fcrst beside the printed page">p. ' + esc(p.label) + '</a>';
                    }).join(' ') + '</span></div>' +
                '<div class="lib-b__body' + (long ? ' is-long' : '') + '">' + e.html + '</div>' +
                (long ? '<button type="button" class="lib-b__more">Show the whole entry</button>' : '') +
                '</div>';
        }).join('') +
            '<p class="lib-credit"><a href="/library/fuerst/">F\u00fcrst page by page</a>' +
            (state.fuerst.credit ? ' \u00b7 ' + state.fuerst.credit : '') + '</p>';
        return { html: html, complete: complete };
    }

    // ---- Parkhurst --------------------------------------------------------------------
    // Entry HTML was built when it was imported (search/parkhurst.py Renderer); .pk-e styles are in verse-study.css.
    function parkhurstHTML(w) {
        var data = state.parkhurst, list = [], seen = {};
        if (!data || !data.words || !data.entries) return '';
        wordNumbers(w).forEach(function (n) {
            (data.words[n] || []).forEach(function (x) {
                if (seen[x[0]] || !data.entries[x[0]]) return;
                seen[x[0]] = true;
                list.push({ e: data.entries[x[0]], sense: x[1], root: x[2] });
            });
        });
        if (!list.length) return '';
        return '<div class="lib-b__title">Parkhurst \u00b7 Hebrew and English Lexicon, without Points, 1823</div>' +
            '<p class="pk-label">' + esc(data.label) + '. <a href="/library/parkhurst/introduction/">About his method</a></p>' + list.map(function (x) {
            var e = x.e, long = e.html.length > 2600;
            return '<div class="lib-b">' +
                '<div class="lib-b__head"><span class="lib-e__hw" lang="he" dir="rtl">' + esc(e.headword) + '</span>' +
                    (x.sense ? '<span class="lib-e__match" title="Where he names this word">under ' + esc(x.sense) + '</span>' : '') +
                    (x.root ? '<span class="lib-e__match" title="He does not name this word; this is the root it is formed from">its root</span>' : '') +
                    '<span class="lib-b__pages">' + e.pages.slice(0, 3).map(function (p) {
                        return '<a href="' + esc(p.href) + '" title="Page ' + esc(p.label) + ' of Parkhurst beside the printed page">p. ' + esc(p.label) + '</a>';
                    }).join(' ') + (e.pages.length > 3 ? ' \u2026' : '') + '</span></div>' +
                '<div class="lib-b__body pk-e' + (long ? ' is-long' : '') + '">' + e.html + '</div>' +
                (long ? '<button type="button" class="lib-b__more">Show the whole entry</button>' : '') +
                '</div>';
        }).join('') +
            '<p class="lib-credit"><a href="/library/parkhurst/">Parkhurst page by page</a>' + (data.credit ? ' \u00b7 ' + data.credit : '') + '</p>';
    }

    // ---- Jastrow ------------------------------------------------------------------------
    // Entry HTML was cleaned when it was imported (search/library.py clean_html).
    function jastrowHTML(w) {
        var n = w.dataset.number;
        var list = n && state.jastrow && state.jastrow.words && state.jastrow.words[n];
        if (!list || !list.length) return '';
        return '<div class="lib-b__title">Jastrow \u00b7 the word in the Targums, Talmud and Midrash, 1903</div>' + list.map(function (e) {
            var long = e.body.length > 2200;
            return '<div class="lib-b">' +
                '<div class="lib-b__head"><span class="lib-e__hw" lang="he" dir="rtl">' + esc(e.headword) + '</span>' +
                    (e.morph ? '<span class="lib-e__pos">' + esc(e.morph) + '</span>' : '') +
                    (e.aramaic ? '<span class="lib-e__match" title="Jastrow marks this word as Aramaic (ch.)">Aramaic</span>' : '') +
                    (e.note ? '<span class="lib-e__match" title="' + esc(e.note) + '">matched by meaning</span>' : '') +
                    (e.link ? '<span class="lib-b__pages"><a href="' + esc(e.link) + '" target="_blank" rel="noopener" title="This entry on Sefaria">Sefaria \u2197</a></span>' : '') +
                '</div>' +
                '<div class="lib-b__body' + (long ? ' is-long' : '') + '">' + e.body + '</div>' +
                (long ? '<button type="button" class="lib-b__more">Show the whole entry</button>' : '') +
                '</div>';
        }).join('') + (state.jastrow.credit ? '<p class="lib-credit">' + state.jastrow.credit + '</p>' : '');
    }

    function strongsKey(n) {
        var m = String(n || '').match(/\d+/);
        return m ? String(+m[0]) : '';
    }
    function qumranHTML(w) {
        var u = state.qumran && state.qumran.words && state.qumran.words[strongsKey(w.dataset.number)];
        if (!u) return '';
        return '<div class="lib-b__title">The Dead Sea Scrolls \u00b7 the writings beyond the Bible</div>' +
            '<p class="vs-qum__sum">Used <b>' + u.count + '</b> time' + (u.count > 1 ? 's' : '') + ' in <b>' + u.scroll_count +
                '</b> scroll' + (u.scroll_count > 1 ? 's' : '') +
                (u.restored ? ' (' + u.restored + ' more restored by editors, not counted)' : '') + ': ' +
                u.scrolls.slice(0, 6).map(function (s) {
                    return '<a href="' + esc(s.href) + '" title="' + esc(s.name_html.replace(/<[^>]+>/g, '')) + '">' + esc(s.scroll) + '</a>\u00a0' + s.count;
                }).join(', ') + (u.scrolls.length > 6 ? ' \u2026' : '') + '</p>' +
            u.samples.map(function (x) {
                return '<div class="vs-qum__line"><a class="vs-qum__cite" href="' + esc(x.href) + '">' + esc(x.cite) +
                    (x.name_html ? '<small>' + x.name_html + '</small>' : '') + '</a>' +
                    '<div class="vs-qum__tx" dir="rtl" lang="he">' + x.html + '</div></div>';
            }).join('') +
            '<p class="vs-qum__more"><a href="/lexicon/hebrew/h' + strongsKey(w.dataset.number) + '/#qumran">More lines on the lexicon page</a> \u00b7 <a href="/library/scrolls/">All the scrolls</a></p>' +
            (state.qumran.credit ? '<p class="lib-credit">' + state.qumran.credit + '</p>' : '');
    }

    // ---- Dead Sea Scrolls ------------------------------------------------------------
    // Each scroll's words come lined up with this verse's words (search/scrolls.py): k is how the word
    // compares, i the interlinear word it stands for, m a letter mask (p kept, u uncertain, r filled in).
    var DSS_KIND = {
        same: 'Same letters as the Masoretic text',
        spelling: 'Spelled differently: vowel letters only',
        different: 'A different reading',
        plus: 'Not in the Masoretic text',
        minus: 'Left out by the scroll',
        division: 'The same letters, divided into words differently',
        lost: 'Not preserved: filled in by the modern editor'
    };
    var DSS_SHORT = { same: 'same', spelling: 'spelling', different: 'different reading', plus: 'extra word',
        minus: 'left out', division: 'word division', lost: 'not preserved' };
    function dssLetters(t) {
        var out = '', run = '', kind = '';
        function flush() {
            if (!run) return;
            if (kind === 'x') run = run.replace(/\?/g, '\u25CC');      // a letter that cannot be read
            out += kind === 'p' ? esc(run) : '<span class="dss-' + kind + '">' + esc(run) + '</span>';
            run = '';
        }
        for (var n = 0; n < t.t.length; n++) {
            var k = (t.m || '')[n] || 'p';
            if (k !== kind) { flush(); kind = k; }
            run += t.t[n];
        }
        flush();
        return out;
    }
    function dssToken(t) {
        var title = DSS_KIND[t.k] || '';
        if (t.mt && (t.k === 'spelling' || t.k === 'different' || t.k === 'division')) title += ' \u00b7 Masoretic: ' + t.mt;
        if (t.partial) title += ' \u00b7 some letters filled in by the editor';
        if (t.paleo) title += ' \u00b7 written in Paleo-Hebrew letters';
        var inner = t.k === 'minus' ? '<s>' + esc(t.mt) + '</s>' : dssLetters(t);
        return '<span class="dss-t dss-t--' + t.k + (t.paleo ? ' dss-paleo' : '') + '"' +
            (t.i !== null && t.i !== undefined ? ' data-w="' + t.i + '"' : '') + ' title="' + esc(title) + '">' + inner + '</span>';
    }
    function dssSummary(w) {
        var c = w.counts || {}, bits = [];
        var n = function (x) { return c[x] || 0; };
        if (n('same')) bits.push(n('same') + ' identical');
        if (n('spelling')) bits.push(n('spelling') + ' spelled differently');
        if (n('different')) bits.push(n('different') + ' different reading' + (n('different') > 1 ? 's' : ''));
        if (n('division')) bits.push(n('division') + ' divided differently');
        if (n('plus')) bits.push(n('plus') + ' extra word' + (n('plus') > 1 ? 's' : ''));
        if (n('minus')) bits.push(n('minus') + ' left out');
        return w.extant + ' word' + (w.extant > 1 ? 's' : '') + ' survive' + (w.extant > 1 ? '' : 's') + ': ' + bits.join(', ') +
            (n('lost') ? ' \u00b7 ' + n('lost') + ' not preserved' : '');
    }
    function dssWitness(w) {
        return '<div class="dss-w">' +
            '<div class="dss-w__h"><b>' + esc(w.scroll) + '</b><span>' + esc(w.name) + '</span>' +
                '<small>' + esc(w.where) + '</small>' +
                (w.url ? '<a href="' + esc(w.url) + '" target="_blank" rel="noopener" title="Photographs of this scroll at the Leon Levy Dead Sea Scrolls Digital Library">Images \u2197</a>' : '') +
            '</div>' +
            '<div class="dss-w__t" dir="rtl" lang="he">' + w.tokens.map(dssToken).join(' ') + '</div>' +
            '<div class="dss-w__s">' + esc(dssSummary(w)) + '</div></div>';
    }
    function dssBlock(data) {
        var ws = data.witnesses || [];
        var used = {};
        ws.forEach(function (w) { (w.tokens || []).forEach(function (t) { used[t.k] = 1; }); });
        var legend = ['same', 'spelling', 'different', 'plus', 'minus', 'division', 'lost'].filter(function (k) { return used[k]; })
            .map(function (k) { return '<span class="dss-key dss-t--' + k + '" title="' + esc(DSS_KIND[k]) + '">' + esc(DSS_SHORT[k]) + '</span>'; }).join('');
        var first = ws.slice(0, 3), rest = ws.slice(3);
        return '<h2 class="vs-label">Dead Sea Scrolls<small>' + ws.length + ' manuscript' + (ws.length > 1 ? 's' : '') + '</small></h2>' +
            '<p class="dss-intro">Copies made between about 250 BC and AD 135, a thousand years before the oldest complete Masoretic manuscripts, set word by word against the Hebrew text above.</p>' +
            '<div class="dss-legend">' + legend + '</div>' +
            first.map(dssWitness).join('') +
            (rest.length ? '<details class="dss-more"><summary>' + rest.length + ' more manuscript' + (rest.length > 1 ? 's' : '') + '</summary>' + rest.map(dssWitness).join('') + '</details>' : '') +
            (data.credit ? '<p class="lib-credit">' + data.credit + '</p>' : '');
    }
    function dssSection(w) {
        if (!dssUrl || !state.dss || !(state.dss.witnesses || []).length) return '';
        var idx = +w.dataset.w, rows = [];
        state.dss.witnesses.forEach(function (wit) {
            var toks = wit.tokens.filter(function (t) { return t.i === idx && t.k !== 'lost'; });
            if (toks.length) rows.push({ wit: wit, toks: toks });
        });
        if (!rows.length) return '';
        var same = rows.filter(function (r) { return r.toks.every(function (t) { return t.k === 'same'; }); });
        var other = rows.filter(function (r) { return same.indexOf(r) < 0; });
        return '<div class="vs-insp__sec vs-dss-w" data-part="dss"><div class="vs-insp__lbl">Dead Sea Scrolls<small>' +
                rows.length + ' of ' + state.dss.witnesses.length + ' manuscript' + (state.dss.witnesses.length > 1 ? 's' : '') + ' keep this word</small></div>' +
            other.map(function (r) {
                return '<div class="dss-row"><b>' + esc(r.wit.scroll) + '</b><span class="dss-row__t" dir="rtl" lang="he">' +
                    r.toks.map(dssToken).join(' ') + '</span><span class="dss-row__k">' + esc(r.toks.map(function (t) { return DSS_SHORT[t.k]; }).join(', ')) + '</span></div>';
            }).join('') +
            (same.length ? '<div class="dss-row dss-row--same">Same letters in ' + same.map(function (r) { return '<b>' + esc(r.wit.scroll) + '</b>'; }).join(', ') + '</div>' : '') +
            '</div>';
    }
    function loadScrolls() {
        if (!dssUrl || !verseQuery || !window.fetch) return;
        fetch(dssUrl + verseQuery, { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                if (!data || !(data.witnesses || []).length) return;
                state.dss = data;
                var host = root.querySelector('.vs-texts__in');
                if (host) {
                    var block = document.createElement('div');
                    block.className = 'vs-block vs-dss';
                    block.id = 'vsDss';
                    block.innerHTML = dssBlock(data);
                    var hidden = host.querySelector('#inputText');
                    host.insertBefore(block, hidden || null);
                }
                rerender();
            });
    }

    // ---- Gesenius' Hebrew Grammar on this verse (search/grammar.py) ---------------------
    function gkcBlock(data) {
        var cs = data.cites || [];
        var item = function (c) {
            return '<li><a class="gkc-v__s" href="' + esc(c.href) + '">\u00a7\u2009' + esc(c.label) + (c.letter ? '<i>' + esc(c.letter) + '</i>' : '') + '</a>' +
                '<span class="gkc-v__t">' + esc(c.title) + '</span>' +
                (c.snippet ? '<span class="gkc-v__q">\u2026' + esc(c.snippet) + '</span>' : '') + '</li>';
        };
        var first = cs.slice(0, 4), rest = cs.slice(4);
        return '<h2 class="vs-label">Gesenius\u2019 Hebrew Grammar<small>cites this verse in ' + cs.length + ' place' + (cs.length > 1 ? 's' : '') + '</small></h2>' +
            '<ul class="gkc-v">' + first.map(item).join('') + '</ul>' +
            (rest.length ? '<details class="dss-more"><summary>' + rest.length + ' more</summary><ul class="gkc-v">' + rest.map(item).join('') + '</ul></details>' : '') +
            (data.credit ? '<p class="lib-credit">' + data.credit + '</p>' : '');
    }
    function loadGrammar() {
        if (!gkcUrl || !verseQuery || !window.fetch) return;
        fetch(gkcUrl + verseQuery, { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                if (!data || !(data.cites || []).length) return;
                var host = root.querySelector('.vs-texts__in');
                if (!host) return;
                var block = document.createElement('div');
                block.className = 'vs-block vs-gkc';
                block.id = 'vsGkc';
                block.innerHTML = gkcBlock(data);
                var hidden = host.querySelector('#inputText');
                host.insertBefore(block, hidden || null);
            });
    }

    // ---- etymology (Klein) ------------------------------------------------------------
    // Entry HTML was cleaned when it was imported (search/library.py clean_html); glosses are text.
    var MATCH_NOTE = {
        'pointed+gloss': 'Linked by spelling, and by meaning where Klein has several words spelled the same way',
        'consonantal+gloss': 'Linked by consonants and meaning (the pointing differs)',
        'skeleton+gloss': 'Linked by meaning; Klein spells it with or without vowel letters',
        'pointed-ambiguous': 'Possible match: same spelling, meanings not compared'
    };
    function homonymMap(e, here) {
        if (!e.homonyms || e.homonyms.length < 2) return '';
        return '<div class="lib-hom"><div class="lib-hom__t">Klein separates ' + e.homonyms.length + ' words spelled ' +
            '<span lang="he" dir="rtl">' + esc(e.headword) + '</span></div><ol class="lib-hom__l">' +
            e.homonyms.map(function (h) {
                var cur = here.indexOf(h.n) >= 0;
                var nums = (h.strongs || []).map(function (n) { return '<a href="/word/hebrew/' + n + '/">H' + n + '</a>'; }).join(' ');
                return '<li' + (cur ? ' class="is-cur" title="Linked to this word"' : '') + '><b>' + esc(h.n) + '</b><span>' + esc(h.gloss || '') +
                    '</span>' + (nums ? '<span class="lib-hom__n">' + nums + '</span>' : '<span class="lib-hom__n lib-hom__n--none" title="Not in the Bible, or not linked to a Strong\u2019s number">—</span>') + '</li>';
            }).join('') + '</ol><a class="lib-hom__all" href="/homonyms/?q=' + encodeURIComponent(e.headword.normalize('NFD').replace(/[^\u05D0-\u05EA]/g, '')) +
            '">All of Klein\u2019s homonyms, mapped \u2192</a></div>';
    }
    function etymEntry(e, map) {
        var note = MATCH_NOTE[e.method];
        return '<div class="lib-e">' +
            '<div class="lib-e__head"><span class="lib-e__hw" lang="he" dir="rtl">' + esc(e.headword) + '</span>' +
                (e.homonym ? '<sup class="lib-e__hom" title="Klein\u2019s homonym number">' + esc(e.homonym) + '</sup>' : '') +
                (e.morph ? '<span class="lib-e__morph">' + esc(e.morph) + '</span>' : '') +
                (note ? '<span class="lib-e__match" title="' + esc(note) + '">' + (e.method === 'pointed-ambiguous' ? 'possible match' : 'matched by meaning') + '</span>' : '') +
            '</div>' +
            (e.etymology ? '<div class="lib-e__etym">' + e.etymology + '</div>' : '<div class="lib-e__etym lib-e__etym--none">Klein gives no derivation for this word.</div>') +
            (map || '') +
            (e.senses || e.derivatives ? '<details class="lib-more"><summary>Klein\u2019s meanings' + (e.derivatives ? ' and derivatives' : '') + '</summary>' +
                (e.senses || '') + (e.derivatives ? '<p class="lib-e__der">' + e.derivatives + '</p>' : '') + '</details>' : '') +
            (e.link ? '<a class="lib-e__src" href="' + esc(e.link) + '" target="_blank" rel="noopener">This entry on Sefaria \u2197</a>' : '') +
            '</div>';
    }
    function etymInner(w) {
        var n = w.dataset.number;
        var lbl = '<div class="vs-insp__lbl">Klein\u2019s etymological dictionary<small>1987</small></div>';
        if (!state.etym) return lbl + '<div class="vs-empty">Loading\u2026</div>';
        var list = n && state.etym.words && state.etym.words[n];
        if (!list || !list.length) return '';
        var c = state.etym.credit;
        // one homonym map per set, under the last of this word's entries from that set
        var key = function (e) { return e.homonyms && e.homonyms.length > 1 ? e.headword + '|' + e.homonyms.length : ''; };
        return lbl + list.map(function (e, k) {
            var kk = key(e);
            var last = kk && !list.slice(k + 1).some(function (x) { return key(x) === kk; });
            var here = list.filter(function (x) { return key(x) === kk; }).map(function (x) { return x.homonym; });
            return etymEntry(e, last ? homonymMap(e, here) : '');
        }).join('') +
            (c && c.html ? '<p class="lib-credit">' + c.html + '</p>' : '');
    }
    function etymSection(w) {
        if (!etymUrl || !w.dataset.number) return '';
        var inner = etymInner(w);
        return inner ? '<div class="vs-insp__sec vs-etym" data-part="etymology">' + inner + '</div>' : '';
    }

    // ---- Rashi, Ibn Ezra and Radak ------------------------------------------------------
    // Note HTML was built when it was imported (search/commentators.py english_html).
    function notesSection(w) {
        var all = state.notes && state.notes.notes, idx = +w.dataset.w;
        var mine = (all || []).filter(function (n) { return n.i.indexOf(idx) >= 0; });
        if (!mine.length) return '';
        var at = mine[0], chapter = at.href.replace(/^\/([^\/]+)\/(\d+)\/(\d+)\/$/, '/library/commentators/$1/$2/#v$3');
        return '<div class="vs-insp__sec vs-etym vs-com" data-part="notes"><div class="vs-insp__lbl">Rashi, Ibn Ezra, Radak<small>on this word</small></div>' +
            mine.map(function (n) {
                return '<div class="lib-e"><div class="lib-e__head"><b>' + esc(n.who) + '</b><span class="lib-e__morph">' + esc(n.kinds.join(', ')) + '</span></div>' +
                    '<div class="lib-e__etym">' + n.html + '</div>' +
                    '<details class="lib-more"><summary>In Hebrew</summary><p class="vs-com__he" lang="he" dir="rtl">' + n.hebrew + '</p>' +
                    '<a class="lib-e__src" href="' + esc(n.source) + '" target="_blank" rel="noopener">' + (n.part ? 'The whole comment' : 'This comment') + ' on Sefaria \u2197</a></details></div>';
            }).join('') +
            '<p class="lib-credit"><a href="' + esc(chapter) + '">Their notes on the whole chapter</a> \u00b7 ' + (state.notes.credit || '') + '</p></div>';
    }
    function loadNotes() {
        if (!notesUrl || !verseQuery || !window.fetch) return;
        fetch(notesUrl + verseQuery, { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                state.notes = data || {};
                if ((state.notes.notes || []).length) rerender();      // the verse gains a tab
            });
    }

    // ---- inspector -------------------------------------------------------------------
    // The tabs under the word: [{id, label, html}]. A tab with nothing for this word is dimmed rather
    // than dropped, so the others stay where they are from word to word; Commentators and Scrolls
    // only appear in a verse that has them.
    function wordTabs(w, i, fresh, lex, current) {
        var num = w.dataset.number, note = w.dataset.note || '';
        var code = num ? (isNT ? 'G' : 'H') + num : '';
        var lxx = isNT ? '' : lxxBars(w);
        var list = [];
        if (editor) list.push({ id: 'edit', label: 'Edit', html: '<div class="vs-insp__sec vs-insp__edit" data-slot="edit"></div>' });
        list.push({ id: 'parts', label: isNT ? 'Parse' : 'Word parts', html:
            (isNT ? '' : explodeHTML(i, fresh)) +
            (!isNT && explodedParse(i) ? '' : '<div class="vs-insp__sec"><div class="vs-insp__lbl">Parse<small>' + esc(w.dataset.short || '') + '</small></div><div class="vs-chips">' + chips(w) + '</div></div>') +
            (note ? '<div class="vs-insp__sec"><div class="vs-insp__lbl">Note</div><div class="vs-lex">' + esc(note) + '</div></div>' : '') });
        list.push({ id: 'lexicons', label: 'Lexicons', html: lex.length ? '<div class="vs-insp__sec">' +
            (lex.length < 2 ? '' : '<div class="vs-tabs" role="tablist" aria-label="Lexicons">' + lex.map(function (l, k) {
                return '<button type="button" role="tab" class="vs-tab" data-tab="' + esc(l.label) + '" aria-selected="' + (l === current) + '">' + esc(l.label) + '<kbd>' + (k + 1) + '</kbd></button>';
            }).join('') + '</div>') +
            '<div class="vs-lex"' + (lex.length < 2 ? '' : ' role="tabpanel"') + '>' + (current ? current.html : '') + '</div></div>' : '' });
        if (etymUrl) list.push({ id: 'etymology', label: 'Etymology', html: etymSection(w) });
        list.push({ id: 'renderings', label: 'Renderings', html:
            (num ? '<div class="vs-insp__sec"><div class="vs-stats">' +
                (w.dataset.count ? '<span><strong>' + esc(w.dataset.count) + '</strong> occurrence' + (w.dataset.count === '1' ? '' : 's') + '</span>' : '') +
                '<span>Strong\u2019s <b>' + code + '</b></span>' +
                '<a href="/word/' + language + '/' + num + '/">Every occurrence \u2192</a></div></div>' : '') +
            '<div class="vs-insp__sec" data-part="renderings">' + renderingsLabel(w) + renderingsHTML(w) + '</div>' +
            (lxx ? '<div class="vs-insp__sec"><div class="vs-insp__lbl">Septuagint equivalents</div>' + lxx + '</div>' : '') });
        if (state.notes && (state.notes.notes || []).length) list.push({ id: 'notes', label: 'Commentators', html: notesSection(w) });
        if (state.dss && (state.dss.witnesses || []).length) list.push({ id: 'scrolls', label: 'Scrolls', html: dssSection(w) });
        return list;
    }
    // The remembered tab, or the first one with something in it for this word.
    function openPane(list) {
        var has = list.filter(function (p) { return p.html; });
        return (has.filter(function (p) { return p.id === state.sec; })[0] || has[0] || {}).id;
    }
    function showPane(id) {
        var pane = body.querySelector('.vs-pane[data-pane="' + id + '"]');
        if (!pane || !pane.firstChild) return false;
        state.sec = id;
        body.querySelectorAll('.vs-pane').forEach(function (p) { p.hidden = p !== pane; });
        body.querySelectorAll('.vs-sect').forEach(function (t) { t.setAttribute('aria-selected', String(t.dataset.sec === id)); });
        return true;
    }
    function choosePane(id) {
        if (!showPane(id)) return;
        try { window.localStorage.setItem(SEC_KEY, id); } catch (e) {}
        body.parentElement.scrollTop = 0;
    }
    function stepPane(by) {
        var tabs = Array.prototype.slice.call(body.querySelectorAll('.vs-sect:not(:disabled)'));
        var at = tabs.findIndex(function (t) { return t.getAttribute('aria-selected') === 'true'; });
        if (tabs.length) choosePane(tabs[(at + by + tabs.length) % tabs.length].dataset.sec);
    }

    function render() {
        var i = state.sel, w = words[i];
        var lex = lexicons(w);
        // NT words differ in which dictionaries hold them (and load theirs late), so there the chosen tab stays remembered
        if (!isNT && !lex.some(function (l) { return l.label === state.tab; })) state.tab = lex.length ? lex[0].label : null;
        var current = lex.filter(function (l) { return l.label === state.tab; })[0] || lex[0];
        var pointed = w.querySelector('.hebrew-with-niqqud');
        var shown = isNT ? w.querySelector('.vs-w__o').textContent.trim() : (pointed ? pointed.textContent.trim() : w.querySelector('.vs-w__o').textContent.trim());
        var gloss = w.querySelector('.vs-w__gl');
        // a word not glossed yet shows its Strong's meaning: on the reader's card, or as the editor field's placeholder
        var unglossed = !!gloss && (gloss.classList.contains('vs-w__gl--lex') || (editor && !gloss.textContent.trim()));
        var glossHTML = !gloss ? '' : (editor && unglossed ? esc(gloss.dataset.placeholder || '') : gloss.innerHTML);
        var fresh = state.burstFor !== i;     // a newly chosen word bursts apart; re-renders don't replay it
        state.burstFor = i;

        var list = wordTabs(w, i, fresh, lex, current), open = openPane(list);

        var html =
            '<div class="vs-insp__head">' +
                '<div class="vs-insp__nav">' +
                    '<button type="button" class="vs-round" data-step="' + (isNT ? -1 : 1) + '" aria-label="' + (isNT ? 'Previous' : 'Next') + ' word">‹</button>' +
                    '<span>Word ' + (i + 1) + ' of ' + words.length + '</span>' +
                    '<span class="vs-btns"><button type="button" class="vs-round" data-step="' + (isNT ? 1 : -1) + '" aria-label="' + (isNT ? 'Next' : 'Previous') + ' word">›</button>' +
                    '<button type="button" class="vs-round vs-insp__close" data-close aria-label="Close">×</button></span>' +
                '</div>' +
                '<div class="vs-insp__word"><div>' +
                    (w.dataset.lemma ? '<div class="vs-insp__lemma">' + esc(w.dataset.lemma) + '</div>' : '') +
                    (w.dataset.xlit ? '<div class="vs-insp__xlit">' + esc(w.dataset.xlit) + '</div>' : '') +
                '</div><div class="vs-insp__o" lang="' + (isNT ? 'grc' : 'he') + '">' + esc(shown) + '</div></div>' +
                '<div class="vs-insp__gloss ' + (w.dataset.gender ? 'g-' + w.dataset.gender : '') + (unglossed ? ' vs-insp__gloss--lex' : '') + '"' + (gloss && gloss.title ? ' title="' + esc(gloss.title) + '"' : '') + '>' + glossHTML + '</div>' +
                '<div class="vs-sects" role="tablist" aria-label="About this word">' + list.map(function (p) {
                    return '<button type="button" role="tab" class="vs-sect" id="vsSect-' + p.id + '" data-sec="' + p.id + '" aria-controls="vsPane-' + p.id +
                        '" aria-selected="' + (p.id === open) + '"' + (p.html ? '' : ' disabled title="Nothing for this word"') + '>' + p.label + '</button>';
                }).join('') + '</div>' +
            '</div>' +
            list.map(function (p) {
                return '<div class="vs-pane" role="tabpanel" id="vsPane-' + p.id + '" data-pane="' + p.id + '" aria-labelledby="vsSect-' + p.id + '"' +
                    (p.id === open ? '' : ' hidden') + '>' + p.html + '</div>';
            }).join('') +
            '<div class="vs-kbd"><kbd>←</kbd> <kbd>→</kbd> step through words · <kbd>[</kbd> <kbd>]</kbd> change tab' + (lex.length > 1 ? ' · <kbd>1</kbd>–<kbd>' + lex.length + '</kbd> lexicon' : '') + (explodeBtn && !explodeBtn.hidden ? ' · <kbd>E</kbd> explode words' : '') + (help ? ' · <kbd>?</kbd> guide' : '') + '</div>';
        if (editor) root.dispatchEvent(new CustomEvent('vs:before-render'));
        body.innerHTML = html;
        if (editor) root.dispatchEvent(new CustomEvent('vs:render', { detail: { index: i, word: w, slot: body.querySelector('[data-slot="edit"]') } }));
        if (fresh) {
            var row = body.querySelector('.vx .vx-row');
            if (row) window.requestAnimationFrame(function () { window.requestAnimationFrame(function () { row.classList.add('is-burst'); }); });
        }
    }

    // Draw the open word again where it is scrolled to. While a field in the inspector is being
    // edited this waits until the caret has left it.
    function editing() {
        var a = document.activeElement;
        return editor && a && body.contains(a) && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName));
    }
    function rerender() {
        if (state.sel < 0) return;
        if (editing()) { state.stale = true; return; }
        state.stale = false;
        var top = body.parentElement.scrollTop;
        render();
        body.parentElement.scrollTop = top;
    }
    if (editor) {
        body.addEventListener('focusout', function () {
            setTimeout(function () { if (state.stale) rerender(); }, 0);
        });
        root.addEventListener('vs:select', function (e) { select(e.detail.index, e.detail); });
        root.addEventListener('vs:refresh', function (e) {
            var d = e.detail || {};
            if (d.parts && d.index >= 0) {
                partsData[d.index] = d.parts;
                var row = words[d.index] && words[d.index].querySelector('.vx-row--card');
                if (row) {
                    row.insertAdjacentHTML('afterend', pieceRow(d.parts, 'vx-row--card' + (row.classList.contains('is-burst') ? ' is-burst' : '')));
                    row.remove();
                }
            }
            rerender();
        });
    }

    function mark() {
        words.forEach(function (w, k) { w.classList.toggle('is-sel', k === state.sel); w.setAttribute('aria-pressed', String(k === state.sel)); });
        root.querySelectorAll('.vs-ow').forEach(function (o) { o.classList.toggle('is-sel', +o.dataset.w === state.sel); });
    }

    function select(i, opts) {
        opts = opts || {};
        var n = words.length;
        if (i < 0 || i >= n) return;
        state.sel = i;
        render();
        loadGreek(words[i]);
        mark();
        // a new word starts at the top of the inspector
        if (body.parentElement) body.parentElement.scrollTop = 0;
        if (opts.open && mobile.matches && aside) aside.classList.add('is-open');
        if (opts.reveal) {
            var w = words[i], r = w.getBoundingClientRect();
            if (r.top < 0 || r.bottom > window.innerHeight) w.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        }
    }

    // ---- events ------------------------------------------------------------------------
    var hovered = null;
    root.addEventListener('mouseover', function (e) {
        var t = e.target.closest('[data-w]');
        var key = t ? t.dataset.w : null;
        if (key === hovered) return;
        hovered = key;
        root.querySelectorAll('.is-hl').forEach(function (x) { x.classList.remove('is-hl'); });
        if (key !== null) root.querySelectorAll('[data-w="' + key + '"]').forEach(function (x) { x.classList.add('is-hl'); });
    });
    root.addEventListener('mouseleave', function () {
        hovered = null;
        root.querySelectorAll('.is-hl').forEach(function (x) { x.classList.remove('is-hl'); });
    });

    root.addEventListener('click', function (e) {
        var b;
        if (e.target.closest('#vsHelpBtn')) { openHelp(); return; }
        if ((b = e.target.closest('.vx-lexbtn'))) { jumpToLexicon(+b.dataset.lex); return; }
        if (e.target.closest('#vxToggle')) { setExploded(!(il && il.classList.contains('is-exploded'))); return; }
        if ((b = e.target.closest('[data-step]'))) { select(state.sel + (+b.dataset.step), { reveal: true }); return; }
        if (e.target.closest('[data-close]')) { aside.classList.remove('is-open'); return; }
        if ((b = e.target.closest('.vs-sect'))) { choosePane(b.dataset.sec); return; }
        if ((b = e.target.closest('.vs-tab'))) {
            state.tab = b.dataset.tab;
            rerender();
            var tab = body.querySelector('.vs-tab[aria-selected="true"]');
            if (tab) tab.focus({ preventScroll: true });
            return;
        }
        var w = e.target.closest('[data-w]');
        // in the editor a card's own fields and buttons don't slide the inspector over a phone's screen
        if (w && !e.target.closest('a')) select(+w.dataset.w, { open: !(editor && e.target.closest('[data-field], button')), top: true });
    });

    root.addEventListener('keydown', function (e) {
        var w = e.target.closest && e.target.closest('.vs-w');
        if (w && w === e.target && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); select(+w.dataset.w, { open: true, top: true }); }
    });

    document.addEventListener('keydown', function (e) {
        if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
        var t = e.target;
        if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
        if (document.querySelector('dialog[open]')) return;
        if (e.key === '?' && help) { openHelp(); e.preventDefault(); return; }
        // Reading order: Hebrew runs right to left, so → goes back a word.
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
            var forward = (e.key === 'ArrowLeft') === !isNT;
            select(state.sel + (forward ? 1 : -1), { reveal: true });
            e.preventDefault();
        } else if (/^[1-9]$/.test(e.key)) {
            var lex = lexicons(words[state.sel]);
            var pick = lex[+e.key - 1];
            if (pick) { state.tab = pick.label; render(); choosePane('lexicons'); }
        } else if (e.key === '[' || e.key === ']') {
            stepPane(e.key === ']' ? 1 : -1);
        } else if ((e.key === 'e' || e.key === 'E') && explodeBtn && !explodeBtn.hidden) {
            setExploded(!il.classList.contains('is-exploded'));
        } else if (e.key === 'Escape' && aside) {
            aside.classList.remove('is-open');
        }
    });

    // Footnote numbers in the texts jump to (and mark) their note.
    root.addEventListener('click', function (e) {
        var a = e.target.closest('a.sdfootnoteanc');
        if (!a) return;
        var id = (a.getAttribute('href') || '').match(/footnote=([^&"]+)/);
        if (!id) return;
        var link = root.querySelector('.vs-notes a[href*="footnote=' + id[1] + '"]');
        var row = link && link.closest('tr');
        if (!row) return;
        e.preventDefault();
        e.stopPropagation();
        root.querySelectorAll('.vs-notes tr.is-target').forEach(function (r) { r.classList.remove('is-target'); });
        row.classList.add('is-target');
        row.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, true);

    // "Reading the interlinear" (search/templates/components/interlinear_help.html)
    var help = document.getElementById('vsHelp');
    function openHelp() {
        if (!help) return;
        if (help.showModal) { if (!help.open) help.showModal(); } else help.setAttribute('open', '');
        var close = help.querySelector('[data-help-close]');
        if (close) close.focus({ preventScroll: true });
    }
    if (help) {
        help.addEventListener('click', function (e) {
            // the × button, or a click on the backdrop (the dialog itself, outside its panel)
            if (e.target.closest('[data-help-close]') || e.target === help) {
                if (help.close) help.close(); else help.removeAttribute('open');
            }
        });
    }

    // a part in the exploded row and its line in the list light up together
    body.addEventListener('mouseover', function (e) {
        var t = e.target.closest('.vx [data-p]');
        body.querySelectorAll('.vx .is-on').forEach(function (x) { x.classList.remove('is-on'); });
        if (t) body.querySelectorAll('.vx [data-p="' + t.dataset.p + '"]').forEach(function (x) { x.classList.add('is-on'); });
    });

    // ---- start ----------------------------------------------------------------------------
    if (explodeBtn && !isNT && partsData.some(function (p) { return p && p.length > 1; })) {
        explodeBtn.hidden = false;
        var saved = null;
        try { saved = window.localStorage.getItem('rbt-explode'); } catch (e) {}
        if (saved === '1') setExploded(true);
    }
    var first = 0;
    for (var k = 0; k < words.length; k++) { if (words[k].dataset.number) { first = k; break; } }
    select(first);

    function loadRenderings() {
        var url = root.dataset.renderings;
        var numbers = words.map(function (w) { return w.dataset.number; }).filter(Boolean);
        if (!url || !numbers.length || !window.fetch) { state.renderings = {}; return refresh(); }
        fetch(url + '?n=' + Array.from(new Set(numbers)).join(','), { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) { state.renderings = data || {}; refresh(); });
    }
    function refresh() {
        var part = body.querySelector('[data-part="renderings"]');
        if (part && state.sel >= 0) part.innerHTML = renderingsLabel(words[state.sel]) + renderingsHTML(words[state.sel]);
    }
    function loadEtymology() {
        var numbers = words.map(function (w) { return w.dataset.number; }).filter(Boolean);
        if (!etymUrl || !numbers.length || !window.fetch) return;
        fetch(etymUrl + '?n=' + Array.from(new Set(numbers)).join(','), { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                state.etym = data && data.words ? data : { words: {} };
                rerender();      // fills the tab, or dims it when Klein has nothing
            });
    }
    function loadBuhl() {
        var numbers = words.map(function (w) { return w.dataset.number; }).filter(Boolean);
        if (!buhlUrl || !numbers.length || !window.fetch) return;
        fetch(buhlUrl + '?n=' + Array.from(new Set(numbers)).join(','), { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                state.buhl = data && data.words ? data : { words: {} };
                if (state.sel < 0) return;
                var n = words[state.sel].dataset.number;
                if (!n || !state.buhl.words[n]) return;
                rerender();      // the open word gains a tab
            });
    }
    function loadFuerst() {
        var numbers = [].concat.apply([], words.map(wordNumbers));
        if (!fuerstUrl || !numbers.length || !window.fetch) return;
        fetch(fuerstUrl + '?n=' + Array.from(new Set(numbers)).join(','), { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                state.fuerst = data && data.words ? data : { words: {} };
                if (state.sel < 0) return;
                if (!fuerstHTML(words[state.sel])) return;
                rerender();
            });
    }
    function loadParkhurst() {
        var numbers = [].concat.apply([], words.map(wordNumbers));
        if (!parkhurstUrl || !numbers.length || !window.fetch) return;
        fetch(parkhurstUrl + '?n=' + Array.from(new Set(numbers)).join(','), { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                state.parkhurst = data && data.words ? data : { words: {} };
                if (state.sel >= 0 && parkhurstHTML(words[state.sel])) rerender();
            });
    }
    function loadJastrow() {
        var numbers = words.map(function (w) { return w.dataset.number; }).filter(Boolean);
        if (!jastrowUrl || !numbers.length || !window.fetch) return;
        fetch(jastrowUrl + '?n=' + Array.from(new Set(numbers)).join(','), { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                state.jastrow = data && data.words ? data : { words: {} };
                if (state.sel < 0) return;
                var n = words[state.sel].dataset.number;
                if (!n || !state.jastrow.words[n]) return;
                rerender();
            });
    }
    function loadQumran() {
        var numbers = words.map(function (w) { return strongsKey(w.dataset.number); }).filter(Boolean);
        if (!qumranUrl || !numbers.length || !window.fetch) return;
        fetch(qumranUrl + '?n=' + Array.from(new Set(numbers)).join(','), { credentials: 'same-origin' })
            .then(function (r) { return r.ok ? r.json() : {}; })
            .catch(function () { return {}; })
            .then(function (data) {
                state.qumran = data && data.words ? data : { words: {} };
                if (state.sel < 0) return;
                if (!state.qumran.words[strongsKey(words[state.sel].dataset.number)]) return;
                rerender();
            });
    }
    body.addEventListener('click', function (e) {
        var more = e.target.closest('.gl-more');
        if (more) { more.nextElementSibling.hidden = false; more.remove(); return; }
        // a footnote mark of Parkhurst: open the entry and go to the note, without changing the address
        var mark = e.target.closest('.pk-fn a[href^="#"]');
        if (mark) {
            var note = document.getElementById(mark.getAttribute('href').slice(1)), whole = mark.closest('.lib-b__body');
            if (!note) return;
            e.preventDefault();
            if (whole.classList.contains('is-long') && !whole.classList.contains('is-open')) whole.nextElementSibling.click();
            note.scrollIntoView({ block: 'center' });
            whole.querySelectorAll('.pk-note.is-hit').forEach(function (x) { x.classList.remove('is-hit'); });
            note.classList.add('is-hit');
            return;
        }
        var b = e.target.closest('.lib-b__more');
        if (!b) return;
        var box = b.previousElementSibling, open = !box.classList.contains('is-open');
        box.classList.toggle('is-open', open);
        b.textContent = open ? 'Show less' : 'Show the whole entry';
    });
    function afterLoad() { setTimeout(loadRenderings, 200); setTimeout(loadEtymology, 250); setTimeout(loadBuhl, 300); setTimeout(loadFuerst, 310); setTimeout(loadParkhurst, 315); setTimeout(loadJastrow, 320); setTimeout(loadQumran, 340); setTimeout(loadNotes, 345); setTimeout(loadScrolls, 350); setTimeout(loadGrammar, 400); }
    if (document.readyState === 'complete') afterLoad();
    else window.addEventListener('load', afterLoad);
})();
