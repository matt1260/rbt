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
 * The verse being read is the last one whose start has passed a reading line a third of
 * the way down the screen. chapter-viewer.js still owns the Literal/Notes toggles and the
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

        function hrefOfRef(ref) { return ref.querySelector('a[href]').getAttribute('href'); }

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
        panel.setAttribute('aria-live', 'polite');
        panel.innerHTML = '<button type="button" class="rf-panel__bar" aria-expanded="false">' +
            '<span class="rf-panel__ref"></span><span class="rf-panel__kind"></span>' +
            '<span class="rf-panel__chev" aria-hidden="true"></span></button>' +
            '<div class="rf-panel__body"></div>';
        right.appendChild(panel);
        var bar = panel.querySelector('.rf-panel__bar');
        var body = panel.querySelector('.rf-panel__body');

        // Phones: the bar opens and closes the sheet. Desktop: the bar is only a heading.
        bar.addEventListener('click', function () {
            if (!PHONE.matches) return;
            var open = !panel.classList.contains('rf-panel--open');
            panel.classList.toggle('rf-panel--open', open);
            bar.setAttribute('aria-expanded', open ? 'true' : 'false');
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

        function openPane() {
            if (notesPane.style.display === 'block') return 'notes';
            if (lit.style.display === 'block') return 'literal';
            return null;
        }

        function top(el) { return el.getBoundingClientRect().top; }

        function currentVerse() {
            var line = window.innerHeight * (PHONE.matches ? 0.3 : 0.32);
            var cur = T.order[0];
            for (var i = 0; i < T.order.length; i++) {
                if (top(T.byKey[T.order[i]]) <= line) cur = T.order[i]; else break;
            }
            return cur;
        }

        var shown = null;
        function fill(key, pane) {
            var notes = notesByVerse[key] || [];
            panel.querySelector('.rf-panel__ref').textContent = labelOf(key);
            panel.querySelector('.rf-panel__kind').textContent = pane === 'literal' ? 'Literal' :
                notes.length === 1 ? '1 note' : notes.length ? notes.length + ' notes' : 'No notes';
            body.innerHTML = '';
            body.classList.toggle('rbt-notes', pane === 'notes');
            if (pane === 'literal') {
                var frag = literalOf(key);
                var div = document.createElement('div');
                div.className = 'rf-lit';
                if (frag) div.appendChild(frag); else div.innerHTML = '<p class="rf-none">No literal for this verse.</p>';
                body.appendChild(div);
            } else if (notes.length) {
                notes.forEach(function (n) {
                    var art = document.createElement('article');
                    art.className = 'rf-note';
                    art.innerHTML = '<span class="rf-note__num">' + n.num + '</span><div class="rf-note__body">' + n.html + '</div>';
                    body.appendChild(art);
                });
            } else {
                body.innerHTML = '<p class="rf-none">No notes on this verse.</p>';
            }
            body.scrollTop = 0;
        }

        // Desktop: fixed over the right column, under the reader toolbar, while the chapter
        // is on screen (the theme's overflow:hidden wrapper rules out position:sticky).
        function place() {
            if (PHONE.matches || !openPane()) {
                ['top', 'left', 'width', 'maxHeight'].forEach(function (p) { panel.style[p] = ''; });
                return;
            }
            var r = right.getBoundingClientRect();
            var cs = getComputedStyle(right);
            var under = 12;
            document.querySelectorAll('.rtb-ribbon-inner, .rtb').forEach(function (tb) {
                var b = tb.getBoundingClientRect();
                var pos = getComputedStyle(tb).position;
                if ((pos === 'fixed' || pos === 'sticky') && b.height && b.top < 40 && b.bottom < window.innerHeight / 3) {
                    under = Math.max(under, b.bottom + 14);
                }
            });
            var y = Math.max(under, r.top + 8);
            panel.style.left = (r.left + parseFloat(cs.paddingLeft)) + 'px';
            panel.style.width = (r.width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)) + 'px';
            panel.style.top = y + 'px';
            panel.style.maxHeight = Math.max(0, Math.min(window.innerHeight - y - 16, r.bottom - y)) + 'px';
        }

        // The rule beside the verse being read: the hover highlight's own left edge.
        function drawRule(key) {
            var b = window.rbtVerseBox ? window.rbtVerseBox(trans, key) : null;
            if (!b || PHONE.matches) { rule.style.display = 'none'; return; }
            rule.style.display = '';
            rule.style.left = (b.left + window.scrollX) + 'px';
            rule.style.top = (b.top + window.scrollY) + 'px';
            rule.style.height = b.height + 'px';
        }

        function update(force) {
            var pane = openPane();
            document.body.classList.toggle('rf-on', !!pane);
            if (!pane) { shown = null; rule.style.display = 'none'; return; }
            var key = currentVerse();
            var sig = key + '|' + pane;
            if (force || sig !== shown) { shown = sig; fill(key, pane); }
            place();
            drawRule(key);
        }

        var queued = false;
        function soon() {
            if (queued) return;
            queued = true;
            requestAnimationFrame(function () { queued = false; update(false); });
        }
        window.addEventListener('scroll', soon, { passive: true });
        window.addEventListener('resize', soon);
        if (window.ResizeObserver) new ResizeObserver(soon).observe(trans);
        // The Literal/Notes toggles (chapter-viewer.js sets the panes' display).
        var watch = new MutationObserver(function () { update(true); });
        watch.observe(lit, { attributes: true, attributeFilter: ['style'] });
        watch.observe(notesPane, { attributes: true, attributeFilter: ['style'] });
        update(true);
    }
})();
