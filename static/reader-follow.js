/*
 * Word-for-word view: Literal and Notes follow the verse you are reading.
 *
 * With Literal (L) or Notes (N) on, the right-hand column no longer shows the whole
 * chapter's literal or a table of every note. It shows the verse being read: its Hebrew
 * literal, or its notes in full, under a "Genesis 1:4 · 3 notes" heading. On desktop the
 * panel stays on screen over the right column; a gold rule marks that verse in the
 * translation, drawn where the hover highlight draws its own (reader-verses.js:
 * window.rbtVerseBox), so the two line up. On phones the panel is a sheet at the foot of
 * the screen: a bar with the verse that opens into the panel.
 *
 * The verse being read is the one under the mouse (desktop; it stays while the pointer goes
 * to the panel, until that verse scrolls off screen), else the last one whose start has passed
 * a reading line a third of the way down the screen; at the end of the chapter that line moves
 * down to the text's foot, so the last verses are reached too. chapter-viewer.js still owns the Literal/Notes toggles and the
 * panes' display; this script reads them. The panes stay in the page, hidden (the note
 * pop-ups and the editor use them). Nothing here changes saved text: the only additions
 * are empty anchors before each verse.
 */
(function () {
    'use strict';

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();

    function init() {
        var trans = document.getElementById('paraphraseContainer');
        var lit = document.getElementById('literal-pane');
        var notesPane = document.getElementById('notes-pane');
        var right = document.getElementById('toggleDivContainer');
        if (!trans || !lit || !notesPane || !right) return;

        var PHONE = window.matchMedia('(max-width: 768px)');
        var ID_RE = /[?&]footnote=([^&"#]+)/;

        // ---- Verses ---------------------------------------------------------------------

        // The verse's public href (/genesis/1/4/); staff edit mode (chapter-editor) points the
        // link at the editor and keeps the public one in data-public-href.
        function hrefOfRef(ref) {
            var a = ref.querySelector('a[href]');
            return a.getAttribute('data-public-href') || a.getAttribute('href');
        }

        // An empty, inline marker before each verse (before the heading that opens it).
        function addAnchors(pane) {
            var byKey = {}, order = [];
            Array.prototype.forEach.call(pane.querySelectorAll('.verse_ref'), function (ref) {
                if (ref.closest('.ProseMirror') || !ref.querySelector('a[href]')) return;
                var key = hrefOfRef(ref);
                if (byKey[key]) return;
                var start = ref;
                for (var prev = ref.previousSibling; prev; prev = prev.previousSibling) {
                    if (prev.nodeType === 3 && !prev.textContent.trim()) continue;
                    if (prev.nodeType === 1 && prev.tagName === 'BR') continue;
                    if (prev.nodeType === 1 && /^H[1-6]$/.test(prev.tagName)) { start = prev; continue; }
                    break;
                }
                var a = document.createElement('span');
                a.className = 'rf-a';
                a.setAttribute('aria-hidden', 'true');
                start.parentNode.insertBefore(a, start);
                byKey[key] = a;
                order.push(key);
            });
            return { byKey: byKey, order: order };
        }

        var T = addAnchors(trans);
        var L = addAnchors(lit);
        if (!T.order.length) return;

        // "/genesis/1/4/" → "Genesis 1:4"
        function labelOf(key) {
            var m = key.match(/\/([^\/]+)\/(\d+)\/(\d+)\/?$/);
            if (!m) return key;
            var book = m[1].replace(/-/g, ' ').replace(/\b[a-z]/g, function (c) { return c.toUpperCase(); });
            return book + ' ' + m[2] + ':' + m[3];
        }

        // A copy of the literal from one verse's anchor to the next.
        function literalOf(key) {
            var a = L.byKey[key];
            if (!a) return null;
            var next = L.byKey[L.order[L.order.indexOf(key) + 1]];
            var range = document.createRange();
            range.setStartAfter(a);
            if (next) range.setEndBefore(next); else range.setEnd(lit, lit.childNodes.length);
            var frag = range.cloneContents();
            frag.querySelectorAll('.rf-a, h4').forEach(function (n) { n.remove(); });
            return frag.textContent.trim() ? frag : null;
        }

        // ---- Notes, by verse ------------------------------------------------------------

        function idOf(a) {
            var m = (a.getAttribute('href') || '').match(ID_RE);
            return m ? m[1] : null;
        }
        function markerFor(id) {
            return Array.prototype.find.call(lit.querySelectorAll('a[href*="footnote="]'), function (a) {
                return idOf(a) === id;
            }) || null;
        }
        // The verse whose literal holds the note's marker; failing that, the note's own
        // "Book C:V" line.
        function verseOfNote(id, location) {
            var link = id && markerFor(id);
            var key = null;
            if (link) {
                L.order.forEach(function (k) {
                    if (L.byKey[k].compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING) key = k;
                });
            }
            if (!key) {
                var m = location.match(/(\d+):(\d+)\s*$/);
                if (m) key = T.order.filter(function (k) { return k.match(new RegExp('/' + m[1] + '/' + m[2] + '/?$')); })[0] || null;
            }
            return key;
        }

        var notesByVerse = {};
        notesPane.querySelectorAll('.notes-table tr').forEach(function (tr) {
            if (!tr.cells || tr.cells.length < 2) return;
            var link = tr.cells[0].querySelector('a[href]');
            var id = link ? idOf(link) : null;
            var holder = document.createElement('div');
            holder.innerHTML = tr.cells[1].getAttribute('data-full-content') || tr.cells[1].innerHTML;
            var loc = holder.querySelector('.note-location');
            var location = loc ? loc.textContent.trim() : '';
            if (loc) loc.remove();
            var key = verseOfNote(id, location);
            if (!key) return;
            (notesByVerse[key] = notesByVerse[key] || []).push({
                num: (tr.cells[0].textContent || '').trim(),
                html: holder.innerHTML,
            });
        });

        // ---- The panel ------------------------------------------------------------------

        var panel = document.createElement('aside');
        panel.className = 'rf-panel';
        panel.id = 'rf-panel';
        panel.setAttribute('aria-live', 'polite');
        panel.innerHTML = '<button type="button" class="rf-panel__bar" aria-expanded="false">' +
            '<span class="rf-panel__ref"></span><span class="rf-panel__kind"></span>' +
            '<span class="rf-panel__chev" aria-hidden="true"></span></button>' +
            '<div class="rf-panel__body"></div>';
        // On the body, not in the column: the view switch animates #container with a transform
        // (.rbt-view-enter), and a transformed ancestor would carry a fixed panel with it.
        document.body.appendChild(panel);
        var bar = panel.querySelector('.rf-panel__bar');
        var body = panel.querySelector('.rf-panel__body');

        // Phones: the bar opens and closes the sheet. Desktop: the bar is only a heading.
        bar.addEventListener('click', function () {
            if (!PHONE.matches) return;
            var open = !panel.classList.contains('rf-panel--open');
            panel.classList.toggle('rf-panel--open', open);
            bar.setAttribute('aria-expanded', open ? 'true' : 'false');
            markSheet();
        });

        // Note markers in the copied literal open the original marker's pop-up.
        body.addEventListener('click', function (e) {
            var a = e.target.closest('a[href*="footnote="]');
            if (!a) return;
            e.preventDefault();
            var orig = markerFor(idOf(a));
            if (orig) orig.click();
        });

        var rule = document.createElement('div');
        rule.className = 'rf-rule';
        rule.setAttribute('aria-hidden', 'true');
        document.body.appendChild(rule);

        // What is switched on: 'literal', 'notes', 'both' or null.
        function openPane() {
            var l = lit.style.display === 'block', n = notesPane.style.display === 'block';
            return l && n ? 'both' : l ? 'literal' : n ? 'notes' : null;
        }
        function inParaphrase() { return document.body.classList.contains('rbt-paraphrase-view'); }

        function top(el) { return el.getBoundingClientRect().top; }

        // The verse being read: the one under the mouse (desktop), else the reading line's.
        function currentVerse() {
            if (hovered && stillShown(hovered)) return hovered;
            hovered = null;
            var h = window.innerHeight;
            var line = h * (PHONE.matches ? 0.3 : 0.32);
            // Near the end of the chapter the page stops scrolling before the last verses reach
            // the line: as the text's foot rises into the lower quarter of the screen, the line
            // moves down to it, so every verse gets its turn.
            var foot = trans.getBoundingClientRect().bottom;
            // At the head of the chapter the line starts at the first verse, or on a tall screen
            // the chapter would open on its second or third: it moves down as the page scrolls.
            var head = top(T.byKey[T.order[0]]);
            if (head > 0) line = Math.max(head, line - Math.max(0, line - head) * Math.max(0, 1 - window.scrollY / (h * 0.25)));
            var atEnd = window.scrollY + h >= document.documentElement.scrollHeight - 2;
            if (atEnd) line = Math.max(line, foot - 4);
            else if (foot < h) line = Math.max(line, line + (foot - 4 - line) * Math.min(1, (h - foot) / (h * 0.25)));
            var cur = T.order[0];
            for (var i = 0; i < T.order.length; i++) {
                if (top(T.byKey[T.order[i]]) <= line) cur = T.order[i]; else break;
            }
            return cur;
        }

        // ---- Hover (desktop with a mouse): the panel shows the verse the pointer is over --------
        // It stays on that verse while the pointer goes elsewhere (to read the panel), until
        // the verse leaves the screen; scrolling with the pointer over the text follows it.
        var HOVER = window.matchMedia('(hover: hover) and (pointer: fine)');
        var hovered = null, pointer = null, overText = false;
        var held = false;  // a verse picked with previous / next: kept until the mouse really moves
        var dwell = null, DWELL_MS = 140;
        function verseAtPointer() {
            if (!pointer || !window.rbtVerseAt) return null;
            var key = window.rbtVerseAt(trans, pointer.x, pointer.y, pointer.target);
            return key && T.byKey[key] ? key : null;
        }
        function stillShown(key) {
            var a = T.byKey[key];
            if (!a) return false;
            var i = T.order.indexOf(key);
            var next = T.byKey[T.order[i + 1]];
            var startTop = top(a), end = next ? top(next) : trans.getBoundingClientRect().bottom;
            return end > 40 && startTop < window.innerHeight - 40;
        }
        function hoverActive() {
            return HOVER.matches && !PHONE.matches && !inParaphrase() && !document.body.classList.contains('rbt-edit-mode');
        }
        trans.addEventListener('mousemove', function (e) {
            if (!hoverActive() || !openPane()) return;
            overText = true;
            // Browsers repeat a mousemove at the same spot after scrolling: not a move.
            var moved = !pointer || pointer.x !== e.clientX || pointer.y !== e.clientY;
            pointer = { x: e.clientX, y: e.clientY, target: e.target };
            if (held && !moved) return;
            held = false;
            // Only a verse the pointer rests on: crossing other verses on the way to the
            // panel doesn't change it.
            clearTimeout(dwell);
            dwell = setTimeout(function () {
                var key = verseAtPointer();
                if (key && key !== hovered) { hovered = key; soon(); }
            }, DWELL_MS);
        }, { passive: true });
        trans.addEventListener('mouseleave', function () { clearTimeout(dwell); overText = false; pointer = null; held = false; });
        window.addEventListener('scroll', function () {
            if (!overText || !pointer || held) return;
            pointer.target = null;  // the text moved under a still pointer
            var key = verseAtPointer();
            if (key) hovered = key;
        }, { passive: true });

        var shown = null, shownKey = null;
        function fill(key, pane) {
            var notes = notesByVerse[key] || [];
            var withLit = pane === 'literal' || pane === 'both';
            var withNotes = pane === 'notes' || pane === 'both';
            var count = notes.length === 1 ? '1 note' : notes.length ? notes.length + ' notes' : 'No notes';
            panel.querySelector('.rf-panel__ref').textContent = labelOf(key);
            panel.querySelector('.rf-panel__kind').textContent =
                pane === 'both' ? 'Literal · ' + count : withLit ? 'Literal' : count;
            body.innerHTML = '';
            if (withLit) {
                var frag = literalOf(key);
                var div = document.createElement('div');
                div.className = 'rf-lit';
                if (frag) div.appendChild(frag); else div.innerHTML = '<p class="rf-none">No literal for this verse.</p>';
                body.appendChild(div);
            }
            if (withNotes) {
                var box = document.createElement('div');
                box.className = 'rf-notes rbt-notes';
                if (notes.length) {
                    notes.forEach(function (n) {
                        var art = document.createElement('article');
                        art.className = 'rf-note';
                        art.innerHTML = '<span class="rf-note__num">' + n.num + '</span><div class="rf-note__body">' + n.html + '</div>';
                        box.appendChild(art);
                    });
                } else {
                    box.innerHTML = '<p class="rf-none">No notes on this verse.</p>';
                }
                // Links in a note leave the page: open them in a new tab, so the reader keeps its place.
                box.querySelectorAll('a[href^="http"]').forEach(function (a) {
                    a.target = '_blank';
                    a.rel = 'noopener';
                });
                if (window.rbtStackNoteTables) window.rbtStackNoteTables(box);  // rbt-note-tables.js
                body.appendChild(box);
            }
            body.scrollTop = 0;
        }

        // Desktop: fixed over the right column, under the reader toolbar, while the chapter
        // is on screen (the theme's overflow:hidden wrapper rules out position:sticky).
        function place() {
            panel.classList.remove('rf-panel--off');
            if (PHONE.matches || !openPane()) {
                ['top', 'left', 'width', 'maxHeight'].forEach(function (p) { panel.style[p] = ''; });
                panel.style.fontSize = getComputedStyle(right).fontSize;
                return;
            }
            var r = right.getBoundingClientRect();
            if (!r.width || inParaphrase()) { panel.classList.add('rf-panel--off'); return; }
            var cs = getComputedStyle(right);
            panel.style.fontSize = cs.fontSize;  // the reader's text size (its size buttons scale #container)
            // Clear of the reader toolbar, whichever style (pinned at the top, or a bar at the foot),
            // and of the staff editor's status pill.
            var under = 12, above = window.innerHeight - 16;
            document.querySelectorAll('.rtb-ribbon-inner, .rtb-bar, .rtb-rail, .rtb-fab, .rbt-ce-status').forEach(function (tb) {
                var b = tb.getBoundingClientRect();
                var pos = getComputedStyle(tb).position;
                if (pos !== 'fixed' || !b.height || getComputedStyle(tb).visibility === 'hidden') return;
                if (b.right < r.left || b.left > r.right) return;  // beside the column, not over it
                if (b.top < 40 && b.bottom < window.innerHeight / 3) under = Math.max(under, b.bottom + 14);
                else if (b.top > window.innerHeight * 2 / 3) above = Math.min(above, b.top - 12);
            });
            var y = Math.max(under, r.top + 8);
            panel.style.left = (r.left + parseFloat(cs.paddingLeft)) + 'px';
            panel.style.width = (r.width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)) + 'px';
            panel.style.top = y + 'px';
            panel.style.maxHeight = Math.max(0, Math.min(above, r.bottom) - y) + 'px';
        }

        // The rule beside the verse being read: the hover highlight's own left edge.
        function drawRule(key) {
            var b = window.rbtVerseBox && !inParaphrase() ? window.rbtVerseBox(trans, key) : null;
            if (!b || PHONE.matches) { rule.style.display = 'none'; return; }
            rule.style.display = '';
            rule.style.left = (b.left + window.scrollX) + 'px';
            rule.style.top = (b.top + window.scrollY) + 'px';
            rule.style.height = b.height + 'px';
        }

        // Phones: the sheet's height, for anything else fixed at the foot (the staff editor's
        // status pill) to sit above it.
        function markSheet() {
            var h = PHONE.matches && openPane() && !inParaphrase() ? panel.getBoundingClientRect().height : 0;
            document.body.style.setProperty('--rf-sheet', Math.round(h) + 'px');
        }

        function update(force) {
            var pane = openPane();
            document.body.classList.toggle('rf-on', !!pane);
            if (!pane) { shown = null; rule.style.display = 'none'; markSheet(); return; }
            var key = currentVerse();
            var sig = key + '|' + pane;
            if (force || sig !== shown) { shown = sig; shownKey = key; fill(key, pane); }
            place();
            drawRule(key);
            markSheet();
        }

        var queued = false;
        function soon() {
            if (queued) return;
            queued = true;
            requestAnimationFrame(function () { queued = false; update(false); });
        }
        window.addEventListener('scroll', soon, { passive: true });
        window.addEventListener('resize', soon);
        window.addEventListener('load', soon);
        if (document.fonts && document.fonts.ready) document.fonts.ready.then(soon);
        if (window.ResizeObserver) {
            var ro = new ResizeObserver(soon);
            ro.observe(trans);
            ro.observe(right);
            ro.observe(document.body);  // something above the text changed height: the rule moves with it
        }
        // Back from the paraphrase (reader-paraphrase.js toggles the body class), the column is
        // laid out again: place the panel and the rule afresh once it has its size.
        // The view switch slides the text in (reader-paraphrase.css .rbt-view-enter): measure
        // again once it has settled.
        ['animationend', 'transitionend'].forEach(function (type) {
            (document.getElementById('container') || trans).addEventListener(type, function (e) {
                if (e.target.id === 'container') update(false);
            });
        });
        var wasParaphrase = inParaphrase();
        new MutationObserver(function () {
            if (inParaphrase() === wasParaphrase) return;
            wasParaphrase = inParaphrase();
            requestAnimationFrame(function () { requestAnimationFrame(function () { update(true); }); });
        }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
        // The Literal/Notes toggles (chapter-viewer.js sets the panes' display).
        var watch = new MutationObserver(function () { update(true); });
        watch.observe(lit, { attributes: true, attributeFilter: ['style'] });
        watch.observe(notesPane, { attributes: true, attributeFilter: ['style'] });
        update(true);

        // For reader-study.js's previous / next verse: the verses in order, the one shown, and
        // a way to show one (held like a hovered verse, while it is on screen).
        window.rbtFollow = {
            order: T.order,
            current: function () { return shownKey; },
            show: function (key) {
                if (!T.byKey[key]) return null;
                hovered = key;
                held = true;
                update(false);
                return T.byKey[key];
            },
        };
    }
})();
