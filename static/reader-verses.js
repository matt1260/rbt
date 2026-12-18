/*
 * Word-for-word view: a verse highlights on hover and clicks through to its study page
 * (/book/chapter/verse/, the href of its .verse_ref link). Verse numbers are styled in
 * reader-verses.css (superscript; never floated).
 *
 * The highlight: a thin gold rule down the left of the verse and a faint tint over it,
 * as wide as the text column (chosen over tinted lines, a bordered box and a border only).
 *
 * Verses aren't wrapped in elements (a verse runs from one .verse_ref to the next, across
 * <p>, <div> and media rows), so the highlight is measured from the verse's text and drawn
 * in an overlay layer; the verse HTML itself is never changed. Images inside a verse are
 * left out of the measurement, so the highlight hugs the words.
 *
 * Clicking anywhere in the verse opens its study page, except on links, footnote markers,
 * images or while selecting text; Ctrl/⌘-click opens a new tab. Touch screens get neither
 * the highlight nor the click (the verse number is the link there), and neither does staff
 * edit mode (body.rbt-edit-mode), where a click on a verse edits it in place.
 */
(function () {
    'use strict';

    var PANES = '#paraphraseContainer, #paraphrase-area, #literal-pane';
    var SKIP = '.rbt-media-row, .tooltip-container, .rbt-media-collapsed, .rs-rail, .rs-chip, script, style';

    var touchOnly = window.matchMedia && window.matchMedia('(hover: none)').matches;
    function inParaphrase() { return document.body.classList.contains('rbt-paraphrase-view'); }
    // Staff edit mode (chapter-editor.js): a click on a verse edits it in place.
    function inEditMode() { return document.body.classList.contains('rbt-edit-mode'); }

    // ---- Verses: one entry per .verse_ref, in document order, per pane ----------------------

    var panes = [];

    function collect() {
        panes = Array.prototype.map.call(document.querySelectorAll(PANES), function (pane) {
            var refs = Array.prototype.filter.call(pane.querySelectorAll('.verse_ref'), function (r) {
                return !r.closest('.ProseMirror') && r.querySelector('a[href]');
            });
            return { el: pane, refs: refs };
        }).filter(function (p) { return p.refs.length; });
    }

    function hrefOf(ref) {
        var a = ref.querySelector('a[href]');
        return a ? a.getAttribute('href') : null;
    }

    // From this verse's number to the next one's; a heading right before the next number
    // belongs to the next verse.
    function verseRange(pane, i) {
        var range = document.createRange();
        range.setStartBefore(pane.refs[i]);
        var next = pane.refs[i + 1];
        if (!next) {
            range.setEnd(pane.el, pane.el.childNodes.length);
            return range;
        }
        var end = next;
        for (var prev = next.previousSibling; prev; prev = prev.previousSibling) {
            if (prev.nodeType === 3 && !prev.textContent.trim()) continue;
            if (prev.nodeType === 1 && prev.tagName === 'BR') continue;
            if (prev.nodeType === 1 && /^H[1-6]$/.test(prev.tagName)) { end = prev; continue; }
            break;
        }
        range.setEndBefore(end);
        return range;
    }

    // Which verse a point belongs to: the last verse number before it.
    function verseAt(pane, node) {
        var lo = 0, hi = pane.refs.length - 1, found = -1;
        while (lo <= hi) {
            var mid = (lo + hi) >> 1;
            var ref = pane.refs[mid];
            var after = ref === node || ref.contains(node) ||
                (ref.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING);
            if (after) { found = mid; lo = mid + 1; } else { hi = mid - 1; }
        }
        return found;
    }

    function nodeAtPoint(x, y, target) {
        var node = null;
        if (document.caretPositionFromPoint) {
            var pos = document.caretPositionFromPoint(x, y);
            node = pos && pos.offsetNode;
        } else if (document.caretRangeFromPoint) {
            var r = document.caretRangeFromPoint(x, y);
            node = r && r.startContainer;
        }
        // Over an image or blank space the caret can land far away; trust the element then.
        if (!node || (target && target.nodeType === 1 && target !== node && !target.contains(node))) node = target;
        return node;
    }

    // The line boxes of the verse's visible text (images left out), merged per line.
    function textLines(range) {
        var lines = [];
        var container = range.commonAncestorContainer;
        if (container.nodeType === 3) container = container.parentNode;
        var walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT, {
            acceptNode: function (n) {
                if (!n.textContent.trim()) return NodeFilter.FILTER_REJECT;
                if (!range.intersectsNode(n)) return NodeFilter.FILTER_REJECT;
                var el = n.parentElement;
                if (!el || el.closest(SKIP)) return NodeFilter.FILTER_REJECT;
                return NodeFilter.FILTER_ACCEPT;
            },
        });
        var piece = document.createRange();
        for (var n = walker.nextNode(); n; n = walker.nextNode()) {
            piece.selectNodeContents(n);
            if (n === range.startContainer) piece.setStart(n, range.startOffset);
            if (n === range.endContainer) piece.setEnd(n, range.endOffset);
            Array.prototype.forEach.call(piece.getClientRects(), function (r) {
                if (r.width < 1 || r.height < 1) return;
                var line = null;
                for (var i = 0; i < lines.length; i++) {
                    if (r.top < lines[i].bottom - 2 && r.bottom > lines[i].top + 2) { line = lines[i]; break; }
                }
                if (line) {
                    line.left = Math.min(line.left, r.left); line.right = Math.max(line.right, r.right);
                    line.top = Math.min(line.top, r.top); line.bottom = Math.max(line.bottom, r.bottom);
                } else {
                    lines.push({ left: r.left, right: r.right, top: r.top, bottom: r.bottom });
                }
            });
        }
        return lines.sort(function (a, b) { return a.top - b.top; });
    }

    // ---- Drawing ---------------------------------------------------------------------------

    var layer = null;
    var current = null; // { pane, index }

    function clear() {
        current = null;
        if (layer) layer.innerHTML = '';
        document.querySelectorAll('.rv-hot').forEach(function (r) { r.classList.remove('rv-hot'); });
        panes.forEach(function (p) { p.el.classList.remove('rv-pointer'); });
    }

    function box(className, left, top, width, height) {
        var div = document.createElement('div');
        div.className = className;
        div.style.left = left + 'px';
        div.style.top = top + 'px';
        div.style.width = width + 'px';
        div.style.height = height + 'px';
        layer.appendChild(div);
    }

    function draw(pane, index) {
        if (current && current.pane === pane && current.index === index) return;
        clear();
        current = { pane: pane, index: index };
        var lines = textLines(verseRange(pane, index));
        if (!lines.length) return;
        if (!layer) {
            layer = document.createElement('div');
            layer.className = 'rv-layer';
            layer.setAttribute('aria-hidden', 'true');
            document.body.appendChild(layer);
        }
        var sx = window.scrollX, sy = window.scrollY;
        pane.refs[index].classList.add('rv-hot');
        pane.el.classList.add('rv-pointer');

        var b = verseBox(pane, lines);
        box('rv-rule', b.left + sx, b.top + sy, b.width, b.height);
    }

    // One box around the whole verse, as wide as the pane's text column (viewport coordinates).
    function verseBox(pane, lines) {
        var pr = pane.el.getBoundingClientRect();
        var cs = getComputedStyle(pane.el);
        var left = Math.min(pr.left + parseFloat(cs.paddingLeft || 0), lines.reduce(function (m, l) { return Math.min(m, l.left); }, Infinity));
        var right = Math.max(pr.right - parseFloat(cs.paddingRight || 0), lines.reduce(function (m, l) { return Math.max(m, l.right); }, 0));
        var top = lines[0].top, bottom = lines[lines.length - 1].bottom;
        var padX = 12, padY = 3;
        return { left: left - padX, top: top - padY, width: right - left + padX * 2, height: bottom - top + padY * 2 };
    }

    // For reader-follow.js: the box the hover highlight would draw around a verse (by its
    // study-page href), in viewport coordinates, so its "current verse" rule lines up with it.
    // Matched on the public href: in staff edit mode chapter-editor points the link at the
    // editor and keeps the public one in data-public-href.
    function publicHrefOf(ref) {
        var a = ref.querySelector('a[href]');
        return a ? (a.getAttribute('data-public-href') || a.getAttribute('href')) : null;
    }
    window.rbtVerseBox = function (paneEl, href) {
        collect();
        var pane = panes.filter(function (p) { return p.el === paneEl; })[0];
        if (!pane) return null;
        for (var i = 0; i < pane.refs.length; i++) {
            if (publicHrefOf(pane.refs[i]) !== href) continue;
            var lines = textLines(verseRange(pane, i));
            return lines.length ? verseBox(pane, lines) : null;
        }
        return null;
    };

    // For reader-follow.js: the public href of the verse under a point (viewport coordinates)
    // in a pane, or null. target: the element there, if known (elementFromPoint otherwise).
    window.rbtVerseAt = function (paneEl, x, y, target) {
        if (!panes.length || !panes.some(function (p) { return p.el === paneEl; })) collect();
        var pane = panes.filter(function (p) { return p.el === paneEl; })[0];
        target = target || document.elementFromPoint(x, y);
        if (!pane || !target || !paneEl.contains(target)) return null;
        var node = nodeAtPoint(x, y, target);
        var index = node && paneEl.contains(node) ? verseAt(pane, node) : -1;
        return index < 0 ? null : publicHrefOf(pane.refs[index]);
    };

    var pending = null;
    function onMove(event) {
        if (inEditMode()) { if (current) clear(); return; }
        if (touchOnly || inParaphrase() || pending) return;
        var x = event.clientX, y = event.clientY, target = event.target;
        pending = requestAnimationFrame(function () {
            pending = null;
            var pane = null;
            for (var i = 0; i < panes.length; i++) if (panes[i].el.contains(target)) pane = panes[i];
            if (!pane || target.closest('.ProseMirror, #chapter-editor-root, .rtb, .rtb-ribbon-wrap, .rtb-viewtabs-wrap, .rs-rail')) { clear(); return; }
            var node = nodeAtPoint(x, y, target);
            var index = node && pane.el.contains(node) ? verseAt(pane, node) : -1;
            if (index < 0) { clear(); return; }
            draw(pane, index);
        });
    }

    function onClick(event) {
        if (touchOnly || !current || inParaphrase() || inEditMode()) return;
        if (event.defaultPrevented || event.button !== 0) return;
        var t = event.target;
        if (!current.pane.el.contains(t)) return;
        // Words and pictures keep their own clicks; so does selecting text.
        if (t.closest('a, button, img, video, sup, input, textarea, .tooltip-container, .rbt-media-row, .rs-rail, .rs-chip, .pp-cue, .ProseMirror, [contenteditable="true"]')) return;
        var sel = window.getSelection && window.getSelection();
        if (sel && !sel.isCollapsed) return;
        var href = hrefOf(current.pane.refs[current.index]);
        if (!href) return;
        if (event.metaKey || event.ctrlKey) window.open(href, '_blank');
        else location.href = href;
    }

    // ---- Start ----------------------------------------------------------------------------

    function start() {
        collect();
        if (!panes.length) return;
        document.addEventListener('mousemove', onMove, { passive: true });
        document.addEventListener('click', onClick);
        document.addEventListener('mouseleave', clear);
        var redraw = function () {
            if (!current) return;
            var c = current;
            current = null;
            draw(c.pane, c.index);
        };
        window.addEventListener('scroll', redraw, { passive: true });
        // Reflows (size presets, toggles, translations arriving) move the text under the box.
        var queued = false;
        function refresh() {
            if (queued) return;
            queued = true;
            requestAnimationFrame(function () { queued = false; collect(); redraw(); });
        }
        if (window.ResizeObserver) {
            var ro = new ResizeObserver(refresh);
            panes.forEach(function (p) { ro.observe(p.el); });
        }
        window.addEventListener('resize', refresh);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
