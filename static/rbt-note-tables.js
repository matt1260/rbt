/*
 * Tables inside notes, in a narrow column (rbt-notes.css "Tables in a narrow column").
 *
 * A note's table (Hebrew | Definition | Explanation | Strong's) is too wide for the reader's
 * notes panel or the verse page's notes column. This marks it up so the stylesheet can lay
 * each row out as an entry when the column is narrow: the short cells on one line, each long
 * cell below at full width under its column's name (a table of short cells only is left as
 * a table). Only classes and data-label are added; the saved note is unchanged.
 *
 * window.rbtStackNoteTables(root) marks every table under root; reader-follow.js calls it on
 * the notes it copies into its panel. On load it marks the verse page's notes.
 */
(function () {
    'use strict';

    function text(cell) { return (cell.textContent || '').replace(/\s+/g, ' ').trim(); }

    function span(cell) { return parseInt(cell.getAttribute('colspan') || '1', 10) || 1; }

    function mark(table) {
        if (table.classList.contains('rbt-stack') || table.classList.contains('notes-table')) return;
        var rows = Array.prototype.slice.call(table.rows);
        // A title over the whole table (one cell across every column) is kept as a title.
        var titles = [];
        while (rows.length > 2 && rows[0].cells.length === 1 && span(rows[0].cells[0]) > 1) titles.push(rows.shift());
        if (rows.length < 2) return;
        var head = rows[0];
        var isHead = head.parentNode.tagName === 'THEAD' ||
            Array.prototype.every.call(head.cells, function (c) { return c.tagName === 'TH'; });
        var data = isHead ? rows.slice(1) : rows;
        var cols = head.cells.length;
        if (cols < 2 || !data.every(function (r) { return r.cells.length === cols; })) return;
        var long = [], ref = [], nLong = 0;
        for (var i = 0; i < cols; i++) {
            var sum = 0, max = 0, refs = 0;
            data.forEach(function (r) {
                var t = text(r.cells[i]);
                sum += t.length;
                max = Math.max(max, t.length);
                if (/^(#\s?\d+|[HG]\d+[a-z]?)$/i.test(t)) refs++;
            });
            long[i] = sum / data.length > 30 || max > 70;
            ref[i] = refs === data.length;
            if (long[i]) nLong++;
        }
        // Short cells only (a word list): a table that narrow fits as it is.
        if (!nLong) return;
        table.classList.add('rbt-stack');
        titles.forEach(function (r) { r.classList.add('rbt-stack__title'); });
        if (isHead) head.classList.add('rbt-stack__head');
        var lastShort = -1;
        for (var k = 0; k < cols; k++) if (!long[k]) lastShort = k;
        data.forEach(function (r) {
            Array.prototype.forEach.call(r.cells, function (c, i) {
                c.classList.add(long[i] ? 'rbt-c--long' : 'rbt-c--short');
                if (i === 0) c.classList.add('rbt-c--first');
                // A Strong's number at the end of the line sits at the right.
                if (ref[i] && i > 0 && i === lastShort) c.classList.add('rbt-c--ref');
                if (long[i] && isHead) {
                    var label = text(head.cells[i]);
                    if (label) c.setAttribute('data-label', label);
                }
            });
        });
    }

    window.rbtStackNoteTables = function (root) {
        (root || document).querySelectorAll('table').forEach(mark);
    };

    function init() {
        document.querySelectorAll('.vs-notes td table').forEach(mark);
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
