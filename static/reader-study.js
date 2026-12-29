/*
 * Study view (desktop, 1100px and wider): one Study button in place of Literal and Notes.
 * The page widens; the text keeps the left, and a full-height sheet on the right shows the
 * verse being read (or hovered): its Hebrew literal and its notes, with Both / Literal / Notes
 * tabs and previous / next verse buttons.
 *
 * Study does no work of its own. It is "Literal and Notes are on" on a wide screen:
 * chapter-viewer.js still owns those toggles and panes, reader-follow.js's panel is the
 * sheet, and this script only switches them together, restyles the page (reader-study.css),
 * and remembers the choice from chapter to chapter (localStorage rbtStudyOn).
 * Narrower screens keep the separate Literal and Notes buttons.
 *
 * Keys on desktop: S Study; L / N open Study on that tab (again: close); J / K next / previous verse.
 */
(function () {
    'use strict';

    var ON_KEY = 'rbtStudyOn', TAB_KEY = 'rbtStudyTab';
    var root = document.documentElement;
    var DESK = window.matchMedia('(min-width: 1100px)');

    function store(k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* private mode */ } }
    function stored(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }

    // On the window: after every script's own DOMContentLoaded on the document (chapter-viewer.js
    // binds the buttons there, reader-paraphrase.js picks the view), and before the page is painted.
    // Not at load, which waits for every image: until then the toolbar showed Literal and Notes.
    // (chapter.html sets rs-ready, and rbt-study where it is remembered, before the first paint.)
    if (document.readyState === 'loading' || document.readyState === 'interactive') window.addEventListener('DOMContentLoaded', init);
    else init();

    function init() {
        var litBtn = document.getElementById('literalToggleButton');
        var notesBtn = document.getElementById('notesToggleButton');
        var studyBtn = document.getElementById('studyToggleButton');
        var litPane = document.getElementById('literal-pane');
        var notesPane = document.getElementById('notes-pane');
        var trans = document.getElementById('paraphraseContainer');
        if (!litBtn || !notesBtn || !studyBtn || !litPane || !notesPane || !trans) return;
        root.classList.add('rs-ready');

        function shown(pane) { return pane.style.display === 'block'; }
        function anyShown() { return shown(litPane) || shown(notesPane); }
        function inParaphrase() { return document.body.classList.contains('rbt-paraphrase-view'); }

        // The page's state → the class and the button.
        function sync() {
            var on = DESK.matches && anyShown();
            if (root.classList.contains('rbt-study') !== on) {
                root.classList.toggle('rbt-study', on);
                // reader-follow.js re-places its panel on resize; the columns have changed size.
                requestAnimationFrame(function () { window.dispatchEvent(new Event('resize')); });
            }
            studyBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
        }

        function setStudy(on, tab) {
            if (inParaphrase()) return;
            if (on !== shown(litPane)) litBtn.click();
            if (on !== shown(notesPane)) notesBtn.click();
            if (tab) setTab(tab);
            store(ON_KEY, on ? '1' : null);
            sync();
        }

        studyBtn.addEventListener('click', function () { setStudy(!(DESK.matches && anyShown())); });

        var watch = new MutationObserver(sync);
        watch.observe(litPane, { attributes: true, attributeFilter: ['style'] });
        watch.observe(notesPane, { attributes: true, attributeFilter: ['style'] });
        if (DESK.addEventListener) DESK.addEventListener('change', sync);

        // Back from the paraphrase with Study remembered but off (the page opened in the paraphrase).
        var wasParaphrase = inParaphrase();
        new MutationObserver(function () {
            var now = inParaphrase();
            if (now === wasParaphrase) return;
            wasParaphrase = now;
            if (!now && DESK.matches && stored(ON_KEY) === '1' && !anyShown()) setStudy(true);
        }).observe(document.body, { attributes: true, attributeFilter: ['class'] });

        // ---- The sheet's own controls: tabs, previous / next verse --------------------------

        var panel = document.getElementById('rf-panel');
        var tools = null;
        function setTab(tab) {
            if (!panel) return;
            panel.setAttribute('data-tab', tab);
            store(TAB_KEY, tab === 'both' ? null : tab);
            if (tools) tools.querySelectorAll('[data-tab]').forEach(function (b) {
                b.setAttribute('aria-selected', b.dataset.tab === tab ? 'true' : 'false');
            });
        }
        if (panel) {
            tools = document.createElement('div');
            tools.className = 'rs-tools';
            tools.innerHTML =
                '<div class="rs-tabs" role="tablist" aria-label="Show">' +
                '<button type="button" role="tab" data-tab="both" title="Literal and notes">Both</button>' +
                '<button type="button" role="tab" data-tab="literal" title="Hebrew literal (L)">Literal</button>' +
                '<button type="button" role="tab" data-tab="notes" title="Notes (N)">Notes</button></div>' +
                '<button type="button" class="rs-step" data-step="-1" title="Previous verse (K)" aria-label="Previous verse">&#8249;</button>' +
                '<button type="button" class="rs-step" data-step="1" title="Next verse (J)" aria-label="Next verse">&#8250;</button>';
            panel.appendChild(tools);
            setTab(stored(TAB_KEY) || 'both');
            tools.addEventListener('click', function (e) {
                var t = e.target.closest('[data-tab]');
                if (t) setTab(t.dataset.tab);
                var s = e.target.closest('.rs-step');
                if (s) step(+s.dataset.step);
            });
            // The sheet runs the full height it is given, not only as tall as its text.
            new MutationObserver(function () {
                var want = root.classList.contains('rbt-study') ? panel.style.maxHeight : '';
                if (panel.style.minHeight !== want) panel.style.minHeight = want;
            }).observe(panel, { attributes: true, attributeFilter: ['style'] });
        }

        // Previous / next verse: shown at once, and scrolled to the reading line if it is off screen.
        function step(dir) {
            var f = window.rbtFollow;
            if (!f || !f.order.length) return;
            var cur = f.order.indexOf(f.current());
            var key = f.order[Math.max(0, Math.min(f.order.length - 1, cur + dir))];
            if (!key || key === f.current()) return;
            var anchor = f.show(key);
            var r = anchor.getBoundingClientRect();
            if (r.top < 80 || r.top > window.innerHeight * 0.75) {
                window.scrollTo({ top: Math.max(0, r.top + window.scrollY - window.innerHeight * 0.3),
                                  behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
            }
        }

        // ---- Keys (desktop): before chapter-viewer.js sees L / N ----------------------------

        window.addEventListener('keydown', function (e) {
            var t = e.target;
            if (!DESK.matches || inParaphrase() || e.metaKey || e.ctrlKey || e.altKey) return;
            if (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable) return;
            var on = anyShown();
            if (e.key === 's') {
                setStudy(!on);
            } else if (e.key === 'l' || e.key === 'n') {
                var tab = e.key === 'l' ? 'literal' : 'notes';
                if (on && panel && panel.getAttribute('data-tab') === tab) setStudy(false);
                else setStudy(true, tab);
            } else if (on && (e.key === 'j' || e.key === 'k')) {
                step(e.key === 'j' ? 1 : -1);
            } else {
                return;
            }
            e.preventDefault();
            e.stopPropagation();  // chapter-viewer.js would toggle one pane on its own
        }, true);

        // Remembered from the last chapter.
        if (DESK.matches && !inParaphrase() && stored(ON_KEY) === '1' && !anyShown()) setStudy(true);
        sync();
    }
})();
