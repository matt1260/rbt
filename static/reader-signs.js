/*
 * Signs column: a verse's signs (image/video thumbnails) sit in a column at the right of the
 * word-for-word text, level with their verse, instead of in a row inside the text.
 *
 *   column  the text's right-hand side, thumbnails with captions (Literal/Notes closed)
 *   rail    a narrow gutter of small circles, while Literal/Notes (or the NT Greek) takes the right half
 *   chip    phones: a small chip at the end of the verse that unfolds the verse's row
 *
 * The rows media-modal.js builds stay in the text, collapsed; every thumbnail here clicks
 * through to its original there, so the pop-up and its staff editing work as before.
 * The Images toggle (chapter-viewer.js) collapses the originals, and the column follows.
 *
 * Videos: a thumbnail is a paused <video> showing one frame. Its src is set only when it
 * comes near the screen, it never autoplays, and media-modal.js pauses any video outside
 * the pop-up that starts playing.
 */
(function () {
    'use strict';

    var HOST = '#paraphraseContainer, #paraphrase-area';
    var COLUMN_LIMIT = 6; // a verse shows 5 and "+N" beyond this
    var RAIL_LIMIT = 4;
    var host = null, rail = null, queued = false;
    var groups = new Map(); // row → { key, el }
    var clones = new WeakMap(); // original thumbnail → { compact, captioned }
    var lazy = 'IntersectionObserver' in window ? new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
            if (!entry.isIntersecting) return;
            var video = entry.target;
            lazy.unobserve(video);
            if (video.dataset.src) {
                video.src = video.dataset.src;
                delete video.dataset.src;
            }
        });
    }, { rootMargin: '600px 0px' }) : null;

    function rows() {
        return Array.prototype.slice.call(host.querySelectorAll('.rbt-media-row'));
    }

    function thumbs(row) {
        return Array.prototype.filter.call(row.children, function (el) { return el.classList.contains('tooltip-container'); });
    }

    function mediaOf(container) {
        var found = container.querySelectorAll('img, video');
        for (var i = 0; i < found.length; i++) if (!found[i].closest('.tooltip, .tooltip2')) return found[i];
        return null;
    }

    function srcOf(media) {
        if (media.tagName === 'IMG') return media.getAttribute('src');
        var source = media.querySelector('source');
        return media.getAttribute('src') || (source && source.getAttribute('src')) || '';
    }

    function shortLabel(label) {
        return (label || '').replace(/^(View image|Play video): /, '');
    }

    /* A stand-in thumbnail that opens the original (still in the text, collapsed). */
    function buildThumb(container, captioned) {
        var media = mediaOf(container);
        var label = container.getAttribute('aria-label') || 'View image';
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'rs-thumb';
        button.title = shortLabel(label);
        button.setAttribute('aria-label', label);
        var frame = document.createElement('span');
        frame.className = 'rs-thumb__frame';
        if (media && media.tagName === 'VIDEO') {
            var video = document.createElement('video');
            video.muted = true;
            video.preload = 'metadata';
            video.setAttribute('playsinline', '');
            video.setAttribute('aria-hidden', 'true');
            video.tabIndex = -1;
            // Show a frame from just inside the clip (the first is often black). Seeking is what
            // makes Firefox fetch and paint it: with preload="metadata" alone (or a #t= fragment)
            // it leaves the thumbnail blank.
            video.addEventListener('loadedmetadata', function () {
                var at = Math.min(0.5, (video.duration || 1) / 4);
                try { video.currentTime = at; } catch (e) { /* not seekable yet */ }
            }, { once: true });
            var src = srcOf(media);
            if (lazy) { video.dataset.src = src; lazy.observe(video); } else video.src = src;
            frame.appendChild(video);
            button.classList.add('rs-thumb--video');
        } else if (media) {
            var img = document.createElement('img');
            img.src = srcOf(media);
            img.alt = '';
            img.loading = 'lazy';
            img.decoding = 'async';
            frame.appendChild(img);
        }
        button.appendChild(frame);
        var caption = captioned && container.querySelector('.rbt-media-caption');
        if (caption) {
            var text = document.createElement('span');
            text.className = 'rs-thumb__caption';
            text.textContent = caption.textContent;
            button.appendChild(text);
        }
        button.addEventListener('click', function (event) {
            event.preventDefault();
            event.stopPropagation();
            container.click();
        });
        return button;
    }

    function thumbFor(container, captioned) {
        var cached = clones.get(container);
        if (!cached) {
            cached = {};
            clones.set(container, cached);
        }
        var kind = captioned ? 'captioned' : 'compact';
        if (!cached[kind]) cached[kind] = buildThumb(container, captioned);
        return cached[kind];
    }

    /* Each row with the verse number before it, in one pass over the text. */
    function rowsWithVerses() {
        var out = [], ref = null;
        host.querySelectorAll('.verse_ref, .rbt-media-row').forEach(function (el) {
            if (el.classList.contains('verse_ref')) ref = el;
            else out.push({ row: el, ref: ref });
        });
        return out;
    }

    /* Top of a row's verse: its first line of text after the verse number. */
    function verseTop(row, ref) {
        if (ref && ref.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING) {
            var range = document.createRange();
            range.setStartAfter(ref);
            range.setEndBefore(row);
            var rects = range.getClientRects();
            for (var i = 0; i < rects.length; i++) if (rects[i].height > 0) return rects[i].top;
            var own = ref.getBoundingClientRect();
            if (own.height) return own.top;
        }
        return row.getBoundingClientRect().top;
    }

    function visibleRows() {
        return rowsWithVerses().filter(function (entry) {
            return !entry.row.classList.contains('rbt-media-collapsed') && thumbs(entry.row).length;
        });
    }

    // ---- column / rail ---------------------------------------------------------------
    function groupFor(row, captioned) {
        var items = thumbs(row);
        var limit = captioned ? COLUMN_LIMIT : RAIL_LIMIT;
        var expanded = row.dataset.rsOpen === '1';
        var key = [captioned, expanded, items.length].join('|');
        var cached = groups.get(row);
        if (cached && cached.key === key && cached.items.every(function (item, i) { return item === items[i]; })) return cached.el;
        var group = document.createElement('div');
        group.className = 'rs-group';
        var folded = !expanded && items.length > limit;
        items.forEach(function (item, i) {
            if (folded && i >= limit - 1) return;
            group.appendChild(thumbFor(item, captioned));
        });
        if (folded) {
            var more = document.createElement('button');
            more.type = 'button';
            more.className = 'rs-more';
            more.textContent = '+' + (items.length - limit + 1);
            more.title = 'Show all ' + items.length + ' images';
            more.setAttribute('aria-label', 'Show all ' + items.length + ' images');
            more.addEventListener('click', function () { row.dataset.rsOpen = '1'; schedule(); });
            group.appendChild(more);
        }
        groups.set(row, { key: key, el: group, items: items });
        return group;
    }

    function layoutRail(entries, captioned) {
        if (!rail) {
            rail = document.createElement('div');
            rail.className = 'rs-rail';
            rail.setAttribute('role', 'complementary');
            rail.setAttribute('aria-label', 'Images');
            host.appendChild(rail);
        }
        var base = host.getBoundingClientRect().top;
        var wanted = entries.map(function (entry) {
            return { group: groupFor(entry.row, captioned), top: verseTop(entry.row, entry.ref) - base };
        });
        // Put the groups in order (moving an element keeps its loaded thumbnails), drop the rest.
        wanted.forEach(function (w, i) {
            if (rail.children[i] !== w.group) rail.insertBefore(w.group, rail.children[i] || null);
        });
        while (rail.children.length > wanted.length) rail.lastChild.remove();
        // Level with the verse, but never over the group above.
        var bottom = 0, gap = captioned ? 18 : 10;
        wanted.forEach(function (w) {
            var top = Math.round(Math.max(w.top, bottom));
            if (w.group.style.top !== top + 'px') w.group.style.top = top + 'px';
            bottom = top + w.group.offsetHeight + gap;
        });
        var minHeight = bottom ? bottom + 'px' : '';
        if (host.style.minHeight !== minHeight) host.style.minHeight = minHeight;
    }

    function dropRail() {
        if (rail) { rail.remove(); rail = null; }
        if (host && host.style.minHeight) host.style.minHeight = '';
    }

    // ---- chip (phones) ----------------------------------------------------------------
    function layoutChips(entries) {
        var keep = new Set();
        entries.forEach(function (entry) {
            var row = entry.row, items = thumbs(row);
            var chip = row.previousElementSibling && row.previousElementSibling.classList.contains('rs-chip')
                ? row.previousElementSibling : null;
            if (!chip) {
                chip = document.createElement('button');
                chip.type = 'button';
                chip.className = 'rs-chip';
                chip.addEventListener('click', function (event) {
                    event.preventDefault();
                    event.stopPropagation();
                    var now = thumbs(row);
                    if (now.length === 1) { now[0].click(); return; }
                    chip.setAttribute('aria-expanded', row.classList.toggle('rs-row-open') ? 'true' : 'false');
                });
                row.parentNode.insertBefore(chip, row);
            }
            keep.add(chip);
            var key = items.length + '|' + items.map(function (item) { var m = mediaOf(item); return m ? srcOf(m) : ''; }).join(' ');
            if (chip.dataset.key === key) return;
            chip.dataset.key = key;
            chip.innerHTML = '';
            items.slice(0, 3).forEach(function (item) {
                var media = mediaOf(item);
                var face = document.createElement('span');
                face.className = 'rs-chip__face';
                if (media && media.tagName === 'IMG') face.style.backgroundImage = 'url("' + srcOf(media).replace(/"/g, '%22') + '")';
                else face.classList.add('rs-chip__face--video');
                chip.appendChild(face);
            });
            var label = items.length === 1 ? (items[0].getAttribute('aria-label') || 'View image') : items.length + ' images';
            chip.title = shortLabel(label);
            chip.setAttribute('aria-label', label);
            if (items.length > 1) {
                var count = document.createElement('span');
                count.className = 'rs-chip__count';
                count.textContent = items.length;
                chip.appendChild(count);
                chip.setAttribute('aria-expanded', row.classList.contains('rs-row-open') ? 'true' : 'false');
            } else {
                chip.removeAttribute('aria-expanded');
            }
        });
        host.querySelectorAll('.rs-chip').forEach(function (chip) { if (!keep.has(chip)) chip.remove(); });
    }

    function dropChips() {
        if (!host) return;
        host.querySelectorAll('.rs-chip').forEach(function (chip) { chip.remove(); });
        host.querySelectorAll('.rs-row-open').forEach(function (row) { row.classList.remove('rs-row-open'); });
    }

    // ---- which form ---------------------------------------------------------------------
    function sidePaneOpen() {
        // Genesis/OT: the Literal/Notes column; NT: the Greek literal beside the text.
        var side = document.querySelector('#toggleDivContainer, #literal-area');
        return !!(side && side.offsetWidth && getComputedStyle(side).display !== 'none');
    }

    function render() {
        queued = false;
        host = document.querySelector(HOST);
        if (!host) return;
        var entries = visibleRows();
        var mode = !entries.length ? 'none'
            : window.innerWidth <= 768 ? 'chip'
            : sidePaneOpen() ? 'rail' : 'column';
        if (document.body.dataset.signs !== mode) document.body.dataset.signs = mode;
        if (mode !== 'chip') dropChips();
        if (mode !== 'column' && mode !== 'rail') dropRail();
        if (mode === 'column') layoutRail(entries, true);
        else if (mode === 'rail') layoutRail(entries, false);
        else if (mode === 'chip') layoutChips(entries);
    }

    function schedule() {
        if (queued) return;
        queued = true;
        requestAnimationFrame(render);
    }

    function start() {
        var root = document.querySelector(HOST);
        if (!root) return;
        schedule();
        window.addEventListener('resize', schedule);
        window.addEventListener('load', schedule);
        if (document.fonts && document.fonts.ready) document.fonts.ready.then(schedule);
        // Text reflow: font size, images above loading, the panes opening and closing.
        if (window.ResizeObserver) new ResizeObserver(schedule).observe(root);
        // Rows built or re-rendered later, the Images/Headings/Verse-number toggles, the panes.
        // Not hover effects (reader-verses.js) or this script's own elements.
        var WATCH = '.rbt-media-row, #toggleDivContainer, #literal-pane, #notes-pane, #literal-area, ' + HOST + ', h5, .verse_ref';
        var IGNORE = '.rs-rail, .rs-chip, [class^="rv-"]';
        new MutationObserver(function (mutations) {
            var relevant = mutations.some(function (m) {
                var el = m.target.nodeType === 1 ? m.target : m.target.parentElement;
                if (!el || el.closest(IGNORE)) return false;
                if (m.type === 'attributes') return el.matches(WATCH);
                if (!root.contains(el)) return false;
                var nodes = Array.prototype.slice.call(m.addedNodes).concat(Array.prototype.slice.call(m.removedNodes));
                return nodes.some(function (n) { return n.nodeType === 1 && !n.matches(IGNORE); });
            });
            if (relevant) schedule();
        }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'style'] });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
