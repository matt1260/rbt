/* The New Testament chapter interlinear (search/templates/interlinear.html, static/interlinear.css).
   The page arrives with every word's Greek, sound and English in the HTML. This adds the other lines, the Display, Highlight and
   chapter menus, finding, and the quick view: a word's parsing in plain words, its other places in the chapter, how the RBT
   renders it, and its dictionaries (/word/greek/renderings/, /word/greek/entries/), asked for when a word is opened. */
(function () {
    'use strict';
    var il = document.getElementById('interlinear');
    if (!il) return;
    var $ = function (s, el) { return (el || il).querySelector(s); };
    var $$ = function (s, el) { return Array.prototype.slice.call((el || il).querySelectorAll(s)); };
    var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
    var data = JSON.parse(document.getElementById('ilData').textContent);
    var books = JSON.parse(document.getElementById('ilBooks').textContent);
    var words = $$('.w'), lexicon = data.lexicon, parses = data.parses;
    var bar = $('.il-bar'), text = $('.il-text'), panel = $('.il-panel'), inside = $('.il-panel__in'), thread = $('.il-thread');
    var chapter = il.dataset.chapter, isIndex = il.hasAttribute('data-index');
    var narrow = window.matchMedia('(max-width: 900px)'), still = window.matchMedia('(prefers-reduced-motion: reduce)');
    words.forEach(function (w, i) { w._i = i; w._v = w.closest('.v').dataset.v; w.tabIndex = i ? -1 : 0; });

    // ---- Choices, kept in the browser ------------------------------------------------------------
    var LINES = { g: 'Greek', t: 'Sound', l: 'Dictionary form', e: 'English', c: 'Parsing', n: 'Strong’s number' };
    var PRESETS = [
        ['Reading', { order: 'gtlecn', hide: 'lcn', rbt: 'under', flow: 'verse' }],
        ['Study', { order: 'gtlecn', hide: 'n', rbt: 'under', flow: 'verse' }],
        ['English first', { order: 'egtlcn', hide: 'tlcn', rbt: 'off', flow: 'verse' }],
        ['Greek only', { order: 'gtlecn', hide: 'tlecn', rbt: 'off', flow: 'run' }],
        ['Everything', { order: 'gtlecn', hide: '', rbt: 'under', flow: 'verse' }]
    ];
    var DEFAULTS = { order: 'gtlecn'.split(''), hide: ['l', 'c', 'n'], rbt: 'under', flow: 'verse', color: 'gender', other: 'show', names: '', size: 1, known: 0, codes: false, night: false, panel: true, tab: 'cards' };
    var KNOWN = [0, 1000, 500, 200, 100, 50, 20];
    var set = Object.assign({}, DEFAULTS);
    try { Object.assign(set, JSON.parse(localStorage.getItem('rbtInterlinear')) || {}); } catch (e) { /* private window */ }
    function save() { try { localStorage.setItem('rbtInterlinear', JSON.stringify(set)); } catch (e) { /* private window */ } }

    // ---- Parsing ----------------------------------------------------------------------------------
    // 'Verb - Present Participle Middle or Passive - Accusative Feminine Plural' -> its terms, and what each one means
    var TERMS = {
        'Noun': 'a person, place, thing or idea', 'Verb': 'an action or a state', 'Adjective': 'describes a noun and agrees with it', 'Article': '“the”; it agrees with its noun in case, gender and number',
        'Pronoun': 'stands in for a noun', 'Personal pronoun': 'I, you, he, she, it, they', 'Relative pronoun': 'who, which, that: ties a clause to a noun', 'Demonstrative pronoun': 'this, that', 'Interrogative / indefinite pronoun': 'who? what? or someone, something',
        'Reflexive pronoun': 'points back to the subject: himself, herself', 'Reciprocal pronoun': 'one another', 'Possessive pronoun': 'my, your',
        'Preposition': 'sets one thing in relation to another, and decides the case of the word after it', 'Conjunction': 'joins words or clauses', 'Adverb': 'says how, when, where or whether', 'Particle': 'a small word that colors the sentence', 'Interjection': 'a cry: behold! woe!', 'Hebrew word': 'a Hebrew or Aramaic word in Greek letters',
        'Nominative': 'the subject: who or what the sentence is about', 'Genitive': 'belonging, source or kind: often “of”', 'Dative': 'the one reached, or the means or place: “to”, “for”, “by”, “in”', 'Accusative': 'the one acted on, or the goal of a movement', 'Vocative': 'the one spoken to',
        'Masculine': 'masculine in grammar; blue in the RBT', 'Feminine': 'feminine in grammar; magenta in the RBT', 'Neuter': 'neither masculine nor feminine in grammar', 'Masculine or neuter': 'the form is the same for both', 'Singular': 'one', 'Plural': 'more than one',
        'Present': 'the action seen as going on', 'Imperfect': 'the action seen as going on, with the past marker', 'Future': 'the action still ahead', 'Aorist': 'the action seen as one whole, without saying how long it took', 'Perfect': 'the action done, and its result standing', 'Pluperfect': 'the action done, and its result standing at a past point',
        'Indicative': 'says it, or asks it, as a fact', 'Subjunctive': 'what may or should be: after “so that”, “if”, “whoever”', 'Optative': 'a wish, or a remote possibility', 'Imperative': 'a command or a request', 'Infinitive': '“to do”: the verb used as a noun', 'Participle': '“doing”, “the one who does”: the verb used as an adjective',
        'Active': 'the subject does it', 'Middle': 'the subject does it for, to or within itself', 'Passive': 'it is done to the subject', 'Middle or passive': 'one form for both; the context decides',
        '1st person': 'I or we', '2nd person': 'you', '3rd person': 'he, she, it or they', 'Comparative': 'more', 'Superlative': 'most'
    };
    var SHORT = { 'Nominative': 'nom.', 'Genitive': 'gen.', 'Dative': 'dat.', 'Accusative': 'acc.', 'Vocative': 'voc.', 'Masculine': 'm.', 'Feminine': 'f.', 'Neuter': 'n.', 'Masculine or neuter': 'm./n.', 'Singular': 'sg.', 'Plural': 'pl.', '1st person': '1st', '2nd person': '2nd', '3rd person': '3rd', 'Middle or passive': 'mid./pass.', 'Personal pronoun': 'pronoun', 'Interrogative / indefinite pronoun': 'pronoun', 'Hebrew word': 'Hebrew' };
    var FIELD = {};
    [['case', 'Nominative Genitive Dative Accusative Vocative'], ['gender', 'Masculine Feminine Neuter'], ['number', 'Singular Plural'], ['tense', 'Present Imperfect Future Aorist Perfect Pluperfect'],
        ['mood', 'Indicative Subjunctive Optative Imperative Infinitive Participle'], ['voice', 'Active Middle Passive'], ['degree', 'Comparative Superlative']]
        .forEach(function (row) { row[1].split(' ').forEach(function (t) { FIELD[t] = row[0]; }); });
    var KIND = [[/^Personal \/ Relative/, 'Relative pronoun'], [/^Personal/, 'Personal pronoun'], [/^Interrogative/, 'Interrogative / indefinite pronoun'], [/^Demonstrative/, 'Demonstrative pronoun'], [/^Reflexive/, 'Reflexive pronoun'],
        [/^Reciprocal/, 'Reciprocal pronoun'], [/^Possessive/, 'Possessive pronoun'], [/^Hebrew/, 'Hebrew word'], [/^(Prtcl|IntPrtcl|Particle|Interrogative Particle)/, 'Particle']];
    var parsed = {};
    function parse(code) {
        if (parsed[code]) return parsed[code];
        var desc = parses[code] || '', parts = desc.split(' - '), f = { terms: [] };
        var head = parts[0].trim(), k = KIND.find(function (x) { return x[0].test(head); });
        f.kind = k ? k[1] : head.split(/ \/ | /)[0];
        if (f.kind && TERMS[f.kind]) f.terms.push(f.kind);
        var rest = parts.slice(1).join(' ').replace(/Masc\/Neut|Masculine\/Neuter|Neuter\/Masculine/g, 'MN').replace(/Middle or Passive|Middle\/Passive/g, 'MP').replace(/(\d)(?:st|nd|rd) Person/g, 'P$1');
        rest.split(/[\s\/]+/).forEach(function (t) {
            var term = t === 'MN' ? 'Masculine or neuter' : t === 'MP' ? 'Middle or passive' : /^P[123]$/.test(t) ? { 1: '1st', 2: '2nd', 3: '3rd' }[t[1]] + ' person' : t;
            var field = t === 'MN' ? 'gender' : t === 'MP' ? 'voice' : /^P\d$/.test(t) ? 'person' : FIELD[term];
            if (!field || f[field]) return;
            f[field] = term; f.terms.push(term);
        });
        f.small = /^(Article|Conjunction|Preposition|Adverb|Particle|Interjection)$/.test(f.kind) || /pronoun/.test(f.kind);
        var s = function (x) { return x ? SHORT[x] || x.toLowerCase() : ''; };
        var form = f.kind === 'Verb' ? [s(f.tense), f.mood === 'Indicative' ? '' : s(f.mood), f.voice === 'Active' ? '' : s(f.voice)] : [s(f.kind)];
        var end = [s(f.case), s(f.person), s(f.gender), s(f.number), s(f.degree)];
        f.short = [form.filter(Boolean).join(' '), end.filter(Boolean).join(' ')].filter(Boolean).join(', ');
        return (parsed[code] = f);
    }
    var COLORS = {
        'case': [['Nominative', 'the subject', 'nom'], ['Genitive', '“of”', 'gen'], ['Dative', '“to”, “by”, “in”', 'dat'], ['Accusative', 'the object', 'acc'], ['Vocative', 'spoken to', 'voc']],
        'type': [['Verb', '', 'acc'], ['Noun', '', 'voc'], ['Adjective', '', 'nom'], ['Pronoun', '', 'dat'], ['Article', '', 'gen']]
    };

    // ---- The lines a word can have -----------------------------------------------------------------
    function number(n) { return Number(n).toLocaleString('en-US'); }
    function span(cls, html, lang) { var s = document.createElement('span'); s.className = cls; if (lang) s.lang = lang; s.innerHTML = html; return s; }
    var most = Math.log(20100), made = {};
    function addLine(key) {                                    // the lines that are not in the HTML
        if (made[key] || 'gte'.indexOf(key) >= 0) return;
        made[key] = true;
        words.forEach(function (w) {
            var lex = lexicon[w.dataset.n] || ['', '', 0, 0];
            if (key === 'l') w.append(span('l', esc(lex[0]) || '&nbsp;', 'grc'));
            if (key === 'c') w.append(span('c', ''));
            if (key === 'n') w.append(span('n', w.dataset.n ? 'G' + w.dataset.n + (lex[2] ? '<i style="--b:' + Math.max(6, Math.round(100 * Math.log(lex[2] + 1) / most)) + '%"></i>' + number(lex[2]) : '') : '&nbsp;'));
        });
        if (key === 'c') writeCodes();
    }
    function writeCodes() {
        if (!made.c) return;
        words.forEach(function (w) { $('.c', w).textContent = set.codes ? w.dataset.c : parse(w.dataset.c).short || w.dataset.c; });
    }
    function apply() {
        set.order.forEach(function (k, i) { il.style.setProperty('--o-' + k, i + 1); if (set.hide.indexOf(k) < 0) addLine(k); });
        il.dataset.hide = set.hide.join(' ');
        ['rbt', 'color', 'flow', 'other', 'names'].forEach(function (k) { il.dataset[k] = set[k]; });
        il.style.setProperty('--il-size', set.size);
        document.documentElement.classList.toggle('il-night', !!set.night);
        words.forEach(function (w) { w.classList.toggle('is-known', !!set.known && (lexicon[w.dataset.n] || [0, 0, 0])[2] >= set.known); });
        paint(); drawThread(); save();
    }
    function paint() {
        var key = $('.il-key'), rows = COLORS[set.color];
        key.hidden = !rows;
        if (!rows) return;
        key.innerHTML = rows.map(function (r) { return '<span><i style="--k:var(--il-' + r[2] + ')"></i>' + r[0] + (r[1] ? ', ' + r[1] : '') + '</span>'; }).join('');
        var of = {}; rows.forEach(function (r) { of[r[0]] = 'var(--il-' + r[2] + ')'; });
        words.forEach(function (w) {
            var f = parse(w.dataset.c), name = set.color === 'case' ? f.case : /pronoun/.test(f.kind) ? 'Pronoun' : f.kind;
            w.style.setProperty('--k', of[name] || 'transparent');
        });
    }

    // ---- Menus -----------------------------------------------------------------------------------------
    var TICK = '<span class="il-tick"><svg viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg></span>';
    var GRIP = '<svg viewBox="0 0 24 24"><circle cx="9" cy="6" r="1.8"/><circle cx="15" cy="6" r="1.8"/><circle cx="9" cy="12" r="1.8"/><circle cx="15" cy="12" r="1.8"/><circle cx="9" cy="18" r="1.8"/><circle cx="15" cy="18" r="1.8"/></svg>';
    var pops = {}; $$('[data-pop]').forEach(function (p) { pops[p.dataset.pop] = p; });
    function openMenu(name) {
        Object.keys(pops).forEach(function (k) { pops[k].hidden = k !== name; $('[data-menu="' + k + '"]').setAttribute('aria-expanded', String(k === name)); });
        if (name) draw[name]();
    }
    function seg(key, label, options, off) {
        return '<div class="il-opt"><div class="il-opt__t">' + label + '</div><div class="il-seg" role="radiogroup" aria-label="' + label + '">' + options.map(function (o) {
            return '<button type="button" role="radio" data-set="' + key + '" data-to="' + o[0] + '" aria-checked="' + (String(set[key]) === String(o[0])) + '"' + (off ? ' disabled title="' + off + '"' : '') + '>' + o[1] + '</button>'; }).join('') + '</div></div>';
    }
    function check(key, on, off, label) {
        return '<button type="button" class="il-check" role="checkbox" data-set="' + key + '" data-to="' + (set[key] === on ? off : on) + '" aria-checked="' + (set[key] === on) + '">' + TICK + label + '</button>';
    }
    function sample() {                                           // the chapter's own word, in the menu: the chosen one, else the longest
        var w = state.sel >= 0 ? words[state.sel] : words.filter(function (x) { return !x.classList.contains('is-other'); }).slice(0, 60)
            .sort(function (a, b) { return $('.g', b).textContent.length - $('.g', a).textContent.length; })[0];
        var lex = lexicon[w.dataset.n] || ['', '', 0];
        return { cls: glossClass(w), g: [$('.g', w).textContent.replace(/[,.;·:—]+$/, ''), 'grc'], t: [$('.t', w).textContent], l: [lex[0], 'grc'], e: [$('.e', w).textContent], c: [set.codes ? w.dataset.c : parse(w.dataset.c).short], n: ['G' + w.dataset.n + ', ' + (lex[2] === 1 ? 'once' : number(lex[2]) + ' times')] };
    }
    function same(p) { return p.order === set.order.join('') && p.hide.split('').sort().join('') === set.hide.slice().sort().join('') && p.rbt === set.rbt && p.flow === set.flow; }
    var draw = {
        display: function () {
            var s = sample(), at = KNOWN.indexOf(set.known);
            pops.display.innerHTML =
                '<div class="il-sets" role="group" aria-label="Ready-made displays">' + PRESETS.map(function (p, i) { return '<button type="button" class="il-set" data-preset="' + i + '" aria-pressed="' + same(p[1]) + '">' + p[0] + '</button>'; }).join('') + '</div>' +
                '<div><h2>Under each word</h2><p class="il-pop__hint">Click a line to show or hide it. Drag the handle to move it.</p><div class="il-lines">' +
                set.order.map(function (k) {
                    return '<div class="il-line" data-line="' + k + '"><button type="button" class="il-line__b" role="switch" aria-label="' + LINES[k] + '" aria-checked="' + (set.hide.indexOf(k) < 0) + '"><span class="' + k + (k === 'e' && set.color === 'gender' ? s.cls : '') + '"' + (s[k][1] ? ' lang="grc"' : '') + '>' + esc(s[k][0]) + '</span><small>' + LINES[k] + '</small>' + TICK + '</button>' +
                        '<button type="button" class="il-grip" aria-label="Move ' + LINES[k] + ': arrow up or down">' + GRIP + '</button></div>'; }).join('') + '</div>' + seg('codes', 'Parsing as', [[false, 'Words'], [true, 'Codes, like V-PAI-3S']]).replace('il-opt"', 'il-opt" style="margin:16px 0 12px"') +
                check('other', 'show', 'hide', 'Readings of other Greek editions') + check('names', 'both', '', 'Familiar names beside the RBT’s') + check('night', true, false, 'Night colors') + '</div>' +
                '<div class="il-display__side">' +
                seg('rbt', 'RBT translation', [['under', 'Under'], ['beside', 'Beside'], ['off', 'Off']], set.flow === 'run' ? 'Running text has no room for it' : '') +
                seg('flow', 'Verses', [['verse', 'One by one'], ['run', 'Running text']]) +
                seg('color', 'Color shows', [['gender', 'Gender'], ['case', 'Case'], ['type', 'Word type'], ['none', 'Nothing']]) +
                '<div class="il-opt"><label class="il-opt__t" for="ilSize" style="display:block">Text size</label><input id="ilSize" type="range" min="0.75" max="1.6" step="0.05" value="' + set.size + '"></div>' +
                '<div class="il-opt"><label class="il-opt__t" for="ilKnown" style="display:block">Hide the English of words you know</label><input id="ilKnown" type="range" min="0" max="' + (KNOWN.length - 1) + '" step="1" value="' + (at < 0 ? 0 : at) + '"><output>' + knownText() + '</output></div>' +
                '</div>';
        },
        spot: function () {
            pops.spot.innerHTML = SPOTS.map(function (g) {
                var chips = g[1].map(function (s) { var n = words.filter(function (w) { return isSpot(w, s); }).length; return n ? '<button type="button" class="il-chip" data-spot="' + s[0] + '" aria-pressed="' + (state.spot === s[0]) + '">' + s[0] + ' <small>' + n + '</small></button>' : ''; }).join('');
                return chips ? '<h2>' + g[0] + '</h2><div class="il-chips">' + chips + '</div>' : '';
            }).join('') + '<p class="il-pop__hint" style="margin:0">The other words step back. Click again to bring them forward.</p>';
        },
        books: function () {
            var here = pops.books._book || il.dataset.slug, b = books.find(function (x) { return x[1] === here; }), links = '';
            for (var n = 1; n <= b[2]; n++) links += '<a href="/interlinear/' + b[1] + '/' + n + '/"' + (!isIndex && b[1] === il.dataset.slug && String(n) === chapter ? ' aria-current="page"' : '') + '>' + n + '</a>';
            pops.books.innerHTML = '<div class="il-books__l">' + books.map(function (x) { return '<button type="button" data-book="' + x[1] + '" aria-pressed="' + (x[1] === here) + '">' + x[0] + '</button>'; }).join('') + '</div><div class="il-books__c" aria-label="Chapters of ' + b[0] + '">' + links + '</div>';
        }
    };
    function knownText() { return set.known ? 'Hidden for words used ' + number(set.known) + ' times or more. Point at a word to see it.' : 'None hidden. Move right to start with the commonest words.'; }

    var SPOTS = [
        ['Words', [['Verbs', function (f) { return f.kind === 'Verb'; }], ['Participles', function (f) { return f.mood === 'Participle'; }], ['Commands', function (f) { return f.mood === 'Imperative'; }], ['Nouns', function (f) { return f.kind === 'Noun'; }], ['Adjectives', function (f) { return f.kind === 'Adjective'; }], ['Pronouns', function (f) { return /pronoun/.test(f.kind); }], ['Prepositions', function (f) { return f.kind === 'Preposition'; }]]],
        ['Case', [['Nominative', function (f) { return f.case === 'Nominative'; }], ['Genitive', function (f) { return f.case === 'Genitive'; }], ['Dative', function (f) { return f.case === 'Dative'; }], ['Accusative', function (f) { return f.case === 'Accusative'; }], ['Vocative', function (f) { return f.case === 'Vocative'; }]]],
        ['Gender', [['Feminine', function (f) { return f.gender === 'Feminine'; }], ['Masculine', function (f) { return f.gender === 'Masculine'; }], ['Neuter', function (f) { return f.gender === 'Neuter'; }]]],
        ['How rare in the New Testament', [['Only here', function (f, n) { return n === 1; }], ['2 to 10 times', function (f, n) { return n > 1 && n <= 10; }], ['11 to 50 times', function (f, n) { return n > 10 && n <= 50; }]]]
    ];
    function isSpot(w, s) { return !(set.other === 'hide' && w.classList.contains('is-other')) && s[1](parse(w.dataset.c), (lexicon[w.dataset.n] || [0, 0, 0])[2]); }
    function spotlight(name) {
        state.spot = state.spot === name ? '' : name;
        var s = null; SPOTS.forEach(function (g) { g[1].forEach(function (x) { if (x[0] === state.spot) s = x; }); });
        il.classList.toggle('is-spot', !!s);
        words.forEach(function (w) { w.classList.toggle('is-spot', !!s && isSpot(w, s)); });
        $('[data-menu="spot"]').setAttribute('aria-pressed', String(!!s));
        $('[data-menu="spot"] .il-btn__t').textContent = s ? s[0] : 'Highlight';
        draw.spot(); drawThread();
    }

    bar.addEventListener('click', function (e) {
        var b = e.target.closest('button'), k;
        if (!b) return;
        if (b.dataset.menu) openMenu(pops[b.dataset.menu].hidden ? b.dataset.menu : '');
        else if ('panel' in b.dataset) showPanel(!il.classList.contains('has-panel'));
        else if (b.dataset.find) stepHit(Number(b.dataset.find));
        else if (b.dataset.book) { pops.books._book = b.dataset.book; draw.books(); $('[data-book="' + b.dataset.book + '"]').focus(); }
        else if (b.dataset.spot) { k = b.dataset.spot; spotlight(k); refocus('[data-spot="' + k + '"]'); }
        else if (b.dataset.preset) {
            var p = PRESETS[b.dataset.preset][1];
            keepPlace(function () { set.order = p.order.split(''); set.hide = p.hide.split(''); set.rbt = p.rbt; set.flow = p.flow; apply(); });
            draw.display(); refocus('[data-preset="' + b.dataset.preset + '"]');
        } else if (b.dataset.set) {
            k = b.dataset.set;
            var to = b.dataset.to === 'true' ? true : b.dataset.to === 'false' ? false : b.dataset.to;
            keepPlace(function () { set[k] = to; if (k === 'codes') writeCodes(); apply(); });
            draw.display(); refocus('[data-set="' + k + '"]' + (b.getAttribute('role') === 'radio' ? '[data-to="' + to + '"]' : ''));
        } else if (b.classList.contains('il-line__b')) {
            k = b.parentNode.dataset.line;
            var i = set.hide.indexOf(k);
            if (i >= 0) set.hide.splice(i, 1); else if (set.hide.length < set.order.length - 1) set.hide.push(k);
            keepPlace(apply); draw.display(); refocus('[data-line="' + k + '"] .il-line__b');
        }
    });
    function refocus(sel) { var el = $(sel, bar); if (el) el.focus({ preventScroll: true }); }
    bar.addEventListener('input', function (e) {
        if (e.target.id === 'ilSize') keepPlace(function () { set.size = Number(e.target.value); apply(); });
        if (e.target.id === 'ilKnown') { set.known = KNOWN[e.target.value]; e.target.nextElementSibling.textContent = knownText(); apply(); }
    });
    // moving a line: drag its handle, or arrow keys on it
    bar.addEventListener('keydown', function (e) {
        var grip = e.target.closest('.il-grip'), d = e.key === 'ArrowUp' ? -1 : e.key === 'ArrowDown' ? 1 : 0;
        if (!grip || !d) return;
        e.preventDefault();
        var k = grip.parentNode.dataset.line, i = set.order.indexOf(k), j = i + d;
        if (j < 0 || j >= set.order.length) return;
        set.order.splice(i, 1); set.order.splice(j, 0, k);
        keepPlace(apply); draw.display(); refocus('[data-line="' + k + '"] .il-grip');
    });
    bar.addEventListener('pointerdown', function (e) {
        var grip = e.target.closest('.il-grip');
        if (!grip) return;
        e.preventDefault();
        var row = grip.parentNode, box = row.parentNode, startY = e.clientY;
        row.classList.add('is-held');                                  // listened for on the window: moving the row in the page would end a capture
        function move(ev) {
            var dy = ev.clientY - startY, next = dy > 0 ? row.nextElementSibling : row.previousElementSibling;
            if (next && Math.abs(dy) > next.offsetHeight * .6) {
                var before = row.offsetTop;
                box.insertBefore(row, dy > 0 ? next.nextElementSibling : next);
                startY += row.offsetTop - before; dy = ev.clientY - startY;
            }
            row.style.transform = 'translateY(' + dy + 'px)';
        }
        function up() {
            removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', up);
            set.order = $$('.il-line', box).map(function (r) { return r.dataset.line; });
            keepPlace(apply); draw.display();
        }
        addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', up);
    });
    document.addEventListener('pointerdown', function (e) { if (!e.target.closest('.il-pop, [data-menu]')) openMenu(''); });

    // the verse being read stays where it is when the page is laid out anew
    function keepPlace(change) {
        var top = bar.getBoundingClientRect().bottom, mark = state.sel >= 0 && seen(words[state.sel]) ? words[state.sel] : words.find(function (w) { return w.offsetParent && w.getBoundingClientRect().bottom > top; });
        var before = mark ? mark.getBoundingClientRect().top : 0;
        change();
        if (mark && mark.offsetParent && window.scrollY > 0) window.scrollBy({ top: mark.getBoundingClientRect().top - before, behavior: 'instant' });
    }
    function seen(w) { var r = w.getBoundingClientRect(); return r.bottom > 60 && r.top < innerHeight; }

    // ---- The thread: the marked words' places down the side --------------------------------------------
    var track = $('.il-thread__in'), view = $('.il-thread__view');
    function marked() {
        if (state.hits.length) return state.hits;
        if (state.sel >= 0) return state.twins;
        return [];
    }
    function drawThread() {
        var list = marked().filter(function (w) { return w.offsetParent; });
        $$('button', track).forEach(function (b) { b.remove(); });
        thread.hidden = isIndex || list.length < 2;
        if (thread.hidden) return;
        var box = text.getBoundingClientRect(), total = box.height;
        list.slice(0, 400).forEach(function (w) {
            var b = document.createElement('button'), r = w.getBoundingClientRect();
            b.type = 'button'; b.tabIndex = -1; b.title = 'Verse ' + w._v; b._w = w; b.setAttribute('aria-label', 'Verse ' + w._v);
            b.style.top = 100 * (r.top - box.top + r.height / 2) / total + '%';
            b.classList.toggle('is-here', w._i === state.sel);
            track.append(b);
        });
        moveView();
    }
    function moveView() {
        if (thread.hidden) return;
        var box = text.getBoundingClientRect(), top = Math.max(0, (bar.getBoundingClientRect().bottom - box.top) / box.height), end = Math.min(1, (innerHeight - box.top) / box.height);
        view.style.top = 100 * Math.min(top, .98) + '%'; view.style.height = Math.max(2, 100 * (end - top)) + '%';
    }
    track.addEventListener('click', function (e) { var b = e.target.closest('button'); if (b) select(b._w._i, { scroll: true }); });
    addEventListener('scroll', moveView, { passive: true });
    var wait; new ResizeObserver(function () { clearTimeout(wait); wait = setTimeout(drawThread, 80); }).observe(text);

    // ---- Finding ---------------------------------------------------------------------------------------
    var find = $('#ilFind'), index = null;
    function plain(s) { return s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/ς/g, 'σ'); }
    function buildIndex() {
        return words.map(function (w) {
            var lex = lexicon[w.dataset.n] || ['', ''];
            return { greek: plain($('.g', w).textContent + ' ' + lex[0]), latin: ' ' + plain([$('.t', w).textContent, lex[1], $('.e', w).textContent, (parses[w.dataset.c] || ''), w.dataset.c].join(' ')).replace(/[^a-z0-9]+/g, ' ') };
        });
    }
    function search() {
        var q = plain(find.value.trim()), num = /^g?(\d{1,4})$/.exec(q);
        words.forEach(function (w) { w.classList.remove('is-hit'); });
        state.hits = [];
        if (q.length > 1 || num || /[α-ω]/.test(q)) {
            index = index || buildIndex();
            var parts = q.split(/\s+/);
            state.hits = words.filter(function (w, i) {
                if (!w.offsetParent) return false;
                if (num) return w.dataset.n === String(Number(num[1]));
                return parts.every(function (p) { return /[α-ω]/.test(p) ? index[i].greek.indexOf(p) >= 0 : index[i].latin.indexOf(' ' + p.replace(/[^a-z0-9]/g, '')) >= 0; });
            });
        }
        state.hits.forEach(function (w) { w.classList.add('is-hit'); });
        state.at = -1;
        findCount(q); drawThread();
    }
    function findCount(q) {
        $('.il-find__n').textContent = !q ? '' : !state.hits.length ? 'Not here' : state.at >= 0 ? state.at + 1 + ' of ' + state.hits.length : state.hits.length + ' found';
        $$('[data-find]').forEach(function (b) { b.hidden = !state.hits.length; });
    }
    function stepHit(d) {
        if (!state.hits.length) return;
        if (state.at < 0) { var from = state.hits.findIndex(function (w) { return w.getBoundingClientRect().top > 60; }); state.at = d > 0 ? (from < 0 ? 0 : from) : (from <= 0 ? state.hits.length : from) - 1; }
        else state.at = (state.at + d + state.hits.length) % state.hits.length;
        select(state.hits[state.at]._i, { scroll: true, keep: true }); findCount(' ');
    }
    find.addEventListener('input', function () { clearTimeout(find._t); find._t = setTimeout(search, 120); });
    find.addEventListener('focus', function () { openMenu(''); });
    $('.il-find').addEventListener('submit', function (e) { e.preventDefault(); clearTimeout(find._t); if (!state.hits.length) search(); stepHit(1); });

    // ---- Choosing a word ---------------------------------------------------------------------------------
    var state = { sel: -1, twins: [], hits: [], at: -1, spot: '', works: {}, rows: {}, term: '' };
    function mark(list, cls) { $$('.' + cls).forEach(function (w) { w.classList.remove(cls); }); list.forEach(function (w) { w.classList.add(cls); }); }
    function goTo(el) {
        var r = el.getBoundingClientRect(), top = bar.getBoundingClientRect().bottom + 20, low = narrow.matches && il.classList.contains('has-panel') ? innerHeight * .44 : innerHeight - 60;
        if (r.top < top || r.bottom > low) window.scrollBy({ top: r.top - top - Math.max(0, (low - top) * .28), behavior: still.matches ? 'instant' : 'smooth' });
    }
    function kin(w) {                                              // words of the verse in the same case, gender and number
        var f = parse(w.dataset.c);
        if (!f.case || !f.number) return [];
        return $$('.w', w.closest('.v')).filter(function (x) {
            var g = parse(x.dataset.c);
            return x !== w && !x.classList.contains('is-other') && g.case === f.case && g.number === f.number && (g.gender === f.gender || !g.gender || !f.gender) && g.gender && f.gender;
        });
    }
    function select(i, how) {
        how = how || {};
        var w = words[i], was = words[state.sel];
        if (!w) return;
        if (was) was.tabIndex = -1; else words[0].tabIndex = -1;
        w.tabIndex = 0;
        state.sel = i; state.term = '';
        state.twins = w.dataset.n ? words.filter(function (x) { return x.dataset.n === w.dataset.n && !(set.other === 'hide' && x.classList.contains('is-other')); }) : [w];
        mark(state.twins, 'is-twin'); mark([w], 'is-sel'); mark(kin(w), 'is-kin');
        if (!how.keep && state.hits.length) { find.value = ''; search(); }
        if (!isIndex) history.replaceState(null, '', '#' + w.id);
        if (!how.quiet) showPanel(true, true);
        drawPanel(); drawThread(); ask(w.dataset.n);
        if (how.scroll || narrow.matches) goTo(w);
        if (how.focus) w.focus({ preventScroll: true });
    }
    function unselect() {
        if (state.sel < 0) return;
        state.sel = -1; state.twins = [];
        mark([], 'is-twin'); mark([], 'is-sel'); mark([], 'is-kin');
        history.replaceState(null, '', location.pathname + location.search);
        drawPanel(); drawThread();
    }
    function step(d) {
        var i = state.sel + d;
        while (words[i] && !words[i].offsetParent) i += d;
        if (words[i]) select(i, { scroll: true, focus: true, quiet: true });
    }
    function nextTwin(d) { var t = state.twins; if (t.length > 1) select(t[(t.indexOf(words[state.sel]) + d + t.length) % t.length]._i, { scroll: true, focus: true, quiet: true }); }

    il.addEventListener('click', function (e) {
        var w = e.target.closest('.w'), note;
        if (w && !(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey)) { e.preventDefault(); hidePeek(); if (w._i === state.sel && il.classList.contains('has-panel')) unselect(); else select(w._i); return; }
        note = e.target.closest('.v-t a[href*="footnote="]');
        if (note && !(e.metaKey || e.ctrlKey || e.shiftKey)) { e.preventDefault(); openNote(note); }
    });
    document.addEventListener('keydown', function (e) {
        if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
        var field = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
        if (e.key === 'Escape') {
            var open = Object.keys(pops).find(function (k) { return !pops[k].hidden; });
            if (open) { openMenu(''); $('[data-menu="' + open + '"]').focus(); } else if (field && find.value) { find.value = ''; search(); } else if (field) find.blur(); else if (narrow.matches && il.classList.contains('has-panel')) showPanel(false); else unselect();
            return;
        }
        if (field || e.target.isContentEditable || e.target.closest('.il-pop, [role="tablist"]')) return;
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); step(e.key === 'ArrowRight' ? 1 : -1); }
        else if (e.key === 'n' || e.key === 'N') { if (state.sel >= 0) { e.preventDefault(); nextTwin(e.shiftKey ? -1 : 1); } }
        else if (e.key === '/') { e.preventDefault(); find.focus(); }
        else if ((e.key === 'Enter' || e.key === ' ') && e.target.classList.contains('w')) { e.preventDefault(); select(e.target._i); }
    });

    // ---- Quick view ----------------------------------------------------------------------------------------
    var panelButton = $('[data-panel]');
    function showPanel(on, auto) {
        if (on !== il.classList.contains('has-panel')) keepPlace(function () { il.classList.toggle('has-panel', on); });
        panelButton.setAttribute('aria-pressed', String(on));
        if (!narrow.matches && !auto) { set.panel = on; save(); }
        hidePeek();
    }
    function ask(n) {
        clearTimeout(ask.t);
        if (!n || (state.works[n] && state.rows[n])) return;
        ask.t = setTimeout(function () {
            [['rows', '/word/greek/renderings/?n=' + n, function (d) { return d[n] || {}; }], ['works', '/word/greek/entries/?n=' + n, function (d) { return (d.words || {})[n] || []; }]].forEach(function (job) {
                if (state[job[0]][n]) return;
                fetch(job[1], { credentials: 'same-origin' }).then(function (r) { if (!r.ok) throw r; return r.json(); })
                    .then(function (d) { state[job[0]][n] = job[2](d); }, function () { state[job[0]][n] = null; })
                    .then(function () { if (state.sel >= 0 && words[state.sel].dataset.n === n) fill(n); });
            });
        }, 130);
    }
    function chip(w, label) { return '<button type="button" class="il-chip' + (w._i === state.sel ? ' is-here' : '') + '" data-go="' + w._i + '">' + label + '</button>'; }
    function glossClass(w) { return w.classList.contains('is-m') ? ' is-m' : w.classList.contains('is-f') ? ' is-f' : ''; }
    function drawPanel() {
        var head = $('.il-panel__top span'), w = words[state.sel];
        $$('[data-step]').forEach(function (b) { b.hidden = !w; });
        inside.scrollTop = 0;
        if (!w) { head.textContent = isIndex ? 'John 1:1' : il.dataset.book + ' ' + chapter; inside.innerHTML = portrait(); return; }
        var n = w.dataset.n, lex = lexicon[n] || ['', '', 0, 0], f = parse(w.dataset.c), inVerse = $$('.w', w.closest('.v')).filter(function (x) { return x.offsetParent; }), k = kin(w);
        head.textContent = 'Verse ' + w._v + ', word ' + (inVerse.indexOf(w) + 1) + ' of ' + inVerse.length;
        var greek = function (x) { return esc($('.g', x).textContent.replace(/[\s,.;·:—–]+$/, '')); };
        var html = '<p class="q-h"><span class="q-g" lang="grc">' + greek(w) + '</span><span class="q-t">' + esc($('.t', w).textContent) + '</span></p><p class="q-e' + glossClass(w) + '">' + esc($('.e', w).textContent) + '</p>';
        if (w.title) html += '<p class="q-note">' + esc(w.title) + '.</p>';
        html += '<div class="q-parse">' + f.terms.map(function (t) { return '<button type="button" class="il-chip' + (/^Masc/.test(t) ? ' is-m' : /^Fem/.test(t) ? ' is-f' : '') + '" data-term="' + esc(t) + '" title="' + esc(TERMS[t]) + '" aria-pressed="false">' + esc(t) + '</button>'; }).join('') + '</div><p class="q-term" aria-live="polite" hidden></p>';
        if (k.length) html += '<p class="q-kin">Same case, gender and number in this verse: ' + k.map(function (x) { return '<button type="button" lang="grc" data-go="' + x._i + '">' + greek(x) + '</button>'; }).join('&ensp;') + '</p>';
        if (n) {
            html += '<div class="q-sec"><div class="q-from">' + (lex[3] ? '<a href="/lexicon/greek/g' + n + '/" title="Open ' + esc(lex[0]) + ' in the lexicon"><span lang="grc">' + esc(lex[0]) + '</span></a>' : '<span lang="grc">' + esc(lex[0]) + '</span>') + '<i>' + esc(lex[1]) + '</i>' +
                '<span class="q-times">' + (lex[2] ? '<a href="/word/greek/' + n + '/">' + (lex[2] === 1 ? 'Only here in the New Testament' : number(lex[2]) + ' times in the New Testament') + '</a>' : '') + '</span></div>' +
                (state.twins.length > 1 ? '<div class="q-places"><span>' + state.twins.length + ' in this ' + (isIndex ? 'verse' : 'chapter') + '</span>' + state.twins.map(function (x, i) { return chip(x, isIndex ? i + 1 : 'v. ' + x._v); }).join('') + '</div>' : '') + '</div>' +
                '<div class="q-sec q-dict"><div class="q-body"><p class="q-wait">Opening the dictionaries…</p></div></div>';
        }
        html += '<div class="q-sec q-links"><a href="' + $('.v-n a', w.closest('.v')).getAttribute('href') + '">All of verse ' + w._v + ': signs, notes and other translations</a>' + (lex[3] ? '<a href="/lexicon/greek/g' + n + '/">G' + n + ' in the lexicon, with every verse</a>' : '') + '<a href="https://www.realbible.tech/greek-parsing/" target="_blank" rel="noopener">Guide to Greek parsing</a></div>';
        inside.innerHTML = html;
        if (n) fill(n);
    }
    function rbtTab(rows) {
        var top = rows[0][1];
        return '<ul class="q-rows">' + rows.map(function (r) { return '<li><span>' + esc(r[0]) + '</span><i style="--b:' + Math.max(4, Math.round(100 * r[1] / top)) + '%"></i><small>' + number(r[1]) + '</small></li>'; }).join('') + '</ul>';
    }
    function fill(n) {
        var dict = $('.q-dict', inside), rows = state.rows[n], works = state.works[n];
        if (!dict || works === undefined || rows === undefined) return;
        if (works === null) { dict.innerHTML = '<p class="q-wait">The dictionaries did not load. <button type="button" class="q-more" data-again>Try again</button></p>'; return; }
        var tabs = works.slice();
        if (rows && rows.rows && rows.rows.length) tabs.splice(tabs.length && tabs[0].key === 'cards' ? 1 : 0, 0, { key: 'rbt', label: 'RBT', title: 'How the RBT renders it, by the number of verses', rows: rows.rows });
        if (!tabs.length) { dict.innerHTML = '<p class="q-wait">No dictionary has an entry for this word yet.</p>'; return; }
        var k = tabs.find(function (x) { return x.key === set.tab; }) || tabs[0];
        dict.innerHTML = '<div class="q-tabs" role="tablist" aria-label="Dictionaries">' + tabs.map(function (x) { return '<button type="button" role="tab" data-tab="' + esc(x.key) + '" aria-selected="' + (x === k) + '" tabindex="' + (x === k ? 0 : -1) + '" title="' + esc(x.title) + '">' + esc(x.label) + '</button>'; }).join('') + '</div>' +
            '<p class="q-work">' + esc(k.title) + '</p><div class="q-body gl" role="tabpanel">' + (k.rows ? rbtTab(k.rows) : k.entries.map(entry).join('') + (k.credit ? '<p class="q-credit">' + k.credit + '</p>' : '')) + '</div>';
    }
    function entry(e) {                                             // entry HTML was cleaned when it was imported (search/greek_lexicon.py)
        var long = e.html.length > 3600 && e.html.indexOf('class="gl-u"') < 0;
        var head = e.note || e.page || e.headword !== (lexicon[words[state.sel].dataset.n] || [])[0];     // not the headword that already stands above
        return '<div class="q-entry"><div class="q-entry__h"' + (head ? '' : ' hidden') + '><span class="lib-e__hw" lang="grc">' + esc(e.headword) + '</span>' + (e.note ? '<span>' + esc(e.note) + '</span>' : '') + (e.page && e.link ? '<a href="' + esc(e.link) + '" target="_blank" rel="noopener">Page ' + esc(e.page) + '</a>' : '') + '</div>' +
            '<div' + (long ? ' class="q-cut"' : '') + '>' + e.html.replace(/<span class="gl-fold" data-n="(\d+)">/g, '<button type="button" class="gl-more">+$1 citations</button> <span class="gl-fold" hidden>') + '</div>' + (long ? '<button type="button" class="q-more" data-whole>Show the whole entry</button>' : '') +
            (e.original ? '<details class="gl-orig"><summary>' + esc(e.original_title || 'The original') + '</summary><div lang="' + esc(e.original_lang || 'grc') + '">' + e.original + '</div></details>' : '') + '</div>';
    }
    function portrait() {                                           // nothing chosen: what this chapter's words are like
        var read = words.filter(function (w) { return !w.classList.contains('is-other'); }), first = {}, times = {};
        read.forEach(function (w) { var n = w.dataset.n; if (n) { first[n] = first[n] || w; times[n] = (times[n] || 0) + 1; } });
        var once = Object.keys(first).filter(function (n) { return (lexicon[n] || [])[2] === 1; }).sort(function (a, b) { return first[a]._i - first[b]._i; });
        var often = Object.keys(first).filter(function (n) { return !parse(first[n].dataset.c).small && times[n] > 1 && n !== '1510'; }).sort(function (a, b) { return times[b] - times[a] || first[a]._i - first[b]._i; }).slice(0, 8);
        var c = function (n, extra) { return '<button type="button" class="il-chip" data-go="' + first[n]._i + '"><span lang="grc">' + esc(lexicon[n][0]) + '</span>' + (extra ? ' <small>' + extra + '</small>' : '') + '</button>'; };
        return '<p class="q-e">' + number(read.length) + ' words, ' + number(Object.keys(first).length) + ' of them different</p><p class="q-term">Choose any word in the text to open it here.</p>' +
            (once.length ? '<div class="q-sec"><h3>Found nowhere else in the New Testament</h3><div class="il-chips">' + once.map(function (n) { return c(n, 'v. ' + first[n]._v); }).join('') + '</div></div>' : '') +
            (often.length ? '<div class="q-sec"><h3>Repeated most</h3><div class="il-chips">' + often.map(function (n) { return c(n, times[n] + '×'); }).join('') + '</div></div>' : '') +
            '<div class="q-sec q-keyh"><h3>Keys</h3><dl class="q-keys"><dt><kbd>←</kbd> <kbd>→</kbd></dt><dd>word before, word after</dd><dt><kbd>N</kbd></dt><dd>next place of the chosen word</dd><dt><kbd>/</kbd></dt><dd>find, in Greek, English or by parsing</dd><dt><kbd>Esc</kbd></dt><dd>let go of the word</dd></dl></div>';
    }
    function openNote(a) {
        var m = /footnote=([^&]+)/.exec(a.getAttribute('href')), b = /book=([^&]+)/.exec(a.getAttribute('href').replace(/&amp;/g, '&'));
        unselect(); showPanel(true, true);
        $('.il-panel__top span').textContent = 'Note on verse ' + a.closest('.v').dataset.v;
        inside.innerHTML = '<p class="q-wait">Opening the note…</p>';
        fetch('/footnote/' + m[1] + '/json/' + (b ? '?book=' + b[1] : ''), { credentials: 'same-origin' }).then(function (r) { if (!r.ok) throw r; return r.json(); })
            .then(function (d) { inside.innerHTML = '<div class="q-note-b">' + d.content + '</div>'; }, function () { inside.innerHTML = '<p class="q-wait">The note did not load. Choose its number again to retry.</p>'; });
    }
    panel.addEventListener('click', function (e) {
        var b = e.target.closest('button'), n = state.sel >= 0 ? words[state.sel].dataset.n : '';
        if (!b) return;
        if ('close' in b.dataset) showPanel(false);
        else if (b.dataset.step) step(Number(b.dataset.step));
        else if (b.dataset.go) select(Number(b.dataset.go), { scroll: true });
        else if (b.dataset.term) {
            var on = state.term !== b.dataset.term;
            state.term = on ? b.dataset.term : '';
            $$('[data-term]', inside).forEach(function (x) { x.setAttribute('aria-pressed', String(x === b && on)); });
            $('.q-term', inside).hidden = !on;
            $('.q-term', inside).innerHTML = on ? '<b>' + esc(b.dataset.term) + '</b>: ' + esc(TERMS[b.dataset.term]) + '.' : '';
        } else if (b.dataset.tab) { set.tab = b.dataset.tab; save(); fill(n); $('[data-tab="' + set.tab + '"]', inside).focus({ preventScroll: true }); }
        else if ('whole' in b.dataset) { b.previousElementSibling.classList.remove('q-cut'); b.remove(); }
        else if (b.classList.contains('gl-more')) { b.nextElementSibling.hidden = false; b.remove(); }
        else if ('again' in b.dataset) { delete state.works[n]; delete state.rows[n]; drawPanel(); ask(n); }
    });
    panel.addEventListener('keydown', function (e) {
        var t = e.target.closest('[role="tab"]'), d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
        if (!t || !d) return;
        e.preventDefault();
        var tabs = $$('[role="tab"]', inside); tabs[(tabs.indexOf(t) + d + tabs.length) % tabs.length].click();
    });
    // on a phone the quick view is a sheet: pull it up for more room, down to close it
    (function () {
        var top = $('.il-panel__top'), from = null;
        top.addEventListener('pointerdown', function (e) { if (narrow.matches && !e.target.closest('button')) from = e.clientY; });
        addEventListener('pointerup', function (e) {
            if (from === null) return;
            var d = e.clientY - from; from = null;
            if (d < -25) panel.classList.add('is-tall'); else if (d > 25) { if (panel.classList.contains('is-tall')) panel.classList.remove('is-tall'); else showPanel(false); } else panel.classList.toggle('is-tall');
        });
    })();

    // ---- A card under the pointer while the quick view is closed ----------------------------------------------
    var peek = null, peekWait;
    function hidePeek() { clearTimeout(peekWait); if (peek) { peek.remove(); peek = null; } }
    if (window.matchMedia('(hover: hover)').matches) {
        text.addEventListener('mouseover', function (e) {
            var w = e.target.closest('.w');
            if (peek && peek._w === w) return;
            hidePeek();
            if (!w || il.classList.contains('has-panel')) return;
            peekWait = setTimeout(function () {
                var lex = lexicon[w.dataset.n] || ['', ''], r = w.getBoundingClientRect();
                peek = document.createElement('div'); peek.className = 'il-peek'; peek._w = w;
                peek.innerHTML = '<b>' + esc($('.e', w).textContent) + '</b>' + (lex[0] ? '<span lang="grc">' + esc(lex[0]) + '</span> ' + esc(lex[1]) + '<br>' : '') + esc(parse(w.dataset.c).terms.join(', ').toLowerCase());
                il.append(peek);
                var h = peek.offsetHeight, up = r.top - h - 8 > 60;
                peek.style.left = Math.max(8, Math.min(r.left, innerWidth - peek.offsetWidth - 8)) + 'px'; peek.style.top = (up ? r.top - h - 8 : r.bottom + 8) + 'px';
            }, 280);
        });
        text.addEventListener('mouseleave', hidePeek); addEventListener('scroll', hidePeek, { passive: true });
    }

    // ---- Start ------------------------------------------------------------------------------------------------
    panelButton.setAttribute('aria-pressed', String(il.classList.contains('has-panel')));
    if (innerWidth < 640) find.placeholder = 'Find';
    apply(); drawPanel();
    function fromHash() {
        var m = /^#v(\d+)(w\d+)?$/.exec(location.hash), el = m && document.getElementById(location.hash.slice(1));
        if (!el) return;
        if (m[2]) select(el._i, { scroll: true, quiet: narrow.matches }); else window.scrollBy({ top: el.getBoundingClientRect().top - bar.offsetHeight - 24, behavior: 'instant' });
    }
    fromHash(); addEventListener('hashchange', fromHash);
})();
