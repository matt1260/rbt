/*
 * Section headings (h5) in the word-for-word text: marks the Hebrew and Greek runs inside
 * them (span.rbt-h-script, lang="he"/"el"), whether or not the verse HTML marked them, so
 * chapter-viewer.css can keep them upright, uncapitalised and in a Hebrew face while the
 * heading itself is italic Title Case. Only the page is changed: the staff editor loads
 * verse HTML from the server.
 */
(function () {
    'use strict';

    var SCRIPT = /[֐-׿יִ-ﭏ]+(?:[\s־\-]+[֐-׿יִ-ﭏ]+)*|[Ͱ-Ͽἀ-῿]+(?:\s+[Ͱ-Ͽἀ-῿]+)*/g;

    function markScripts(h5) {
        if (h5.dataset.rbtScripts) return;
        h5.dataset.rbtScripts = '1';
        var walker = document.createTreeWalker(h5, NodeFilter.SHOW_TEXT);
        var texts = [];
        while (walker.nextNode()) texts.push(walker.currentNode);
        texts.forEach(function (node) {
            if (node.parentElement.closest('.rbt-h-script')) return;
            var text = node.nodeValue;
            SCRIPT.lastIndex = 0;
            if (!SCRIPT.test(text)) return;
            SCRIPT.lastIndex = 0;
            var frag = document.createDocumentFragment(), last = 0, m;
            while ((m = SCRIPT.exec(text))) {
                if (m.index > last) frag.appendChild(document.createTextNode(text.slice(last, m.index)));
                var span = document.createElement('span');
                span.className = 'rbt-h-script';
                span.lang = /[֐-׿יִ-ﭏ]/.test(m[0]) ? 'he' : 'el';
                if (span.lang === 'he') span.dir = 'rtl';
                span.textContent = m[0];
                frag.appendChild(span);
                last = m.index + m[0].length;
            }
            if (last < text.length) frag.appendChild(document.createTextNode(text.slice(last)));
            node.parentNode.replaceChild(frag, node);
        });
    }

    function markAll() {
        document.querySelectorAll('#container h5, #mainTextArea h5').forEach(function (h5) {
            if (!h5.closest('.ProseMirror')) markScripts(h5);
        });
    }

    function start() {
        var root = document.querySelector('#container, #mainTextArea');
        if (!root) return;
        markAll();
        // Verses re-rendered later (translations, the staff editor) bring new headings.
        var pending = false;
        new MutationObserver(function () {
            if (pending) return;
            pending = true;
            requestAnimationFrame(function () { pending = false; markAll(); });
        }).observe(root, { childList: true, subtree: true });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
