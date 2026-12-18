// Chapter viewer UI interactions
document.addEventListener("DOMContentLoaded", function() {
    // Verse HTML puts a <br> after every verse, also after verses wrapped in <p> or <div>.
    // After a block that <br> is an empty line, so those verses got an extra gap. Mark such
    // <br>s (only when nothing but whitespace sits between) and chapter-viewer.css hides them.
    // Only the rendered page changes: the editors load verse HTML from their own API.
    // Some verses are stored wrapped in a <div> or <p> (old editor leftovers), e.g. John 1:11.
    // Right after the verse number that block would leave the number alone on the line above
    // its text; when it holds only text it is shown inline instead (.rbt-inline-verse).
    var INLINE_WRAP_BLOCKERS = 'div, p, h1, h2, h3, h4, h5, h6, ul, ol, table, blockquote, img, video, iframe, figure, .tooltip-container, .poetry-indent';
    function inlineVerseWrappers(root) {
        root.querySelectorAll('.verse_ref').forEach(function (ref) {
            if (ref.closest('.ProseMirror, .rbt-paraphrase')) return;
            var next = ref.nextSibling;
            while (next && next.nodeType === Node.TEXT_NODE && !next.textContent.trim()) next = next.nextSibling;
            // A verse that opens with a poetry indent (Genesis 2:17): the indent is a block, so
            // the number would stand alone on the line above. It hangs in the indent's margin
            // instead, level with the first line (reader-verses.css .rbt-ref-hang).
            if (next && next.nodeType === Node.ELEMENT_NODE && next.classList.contains('poetry-indent')) {
                ref.classList.add('rbt-ref-hang');
                return;
            }
            if (!next || next.nodeType !== Node.ELEMENT_NODE || !/^(DIV|P)$/.test(next.tagName)) return;
            if (next.classList.contains('rbt-inline-verse') || next.querySelector(INLINE_WRAP_BLOCKERS)) return;
            next.classList.add('rbt-inline-verse');
        });
    }
    function markBlockBreaks(root) {
        if (!root || !root.querySelectorAll) return;
        inlineVerseWrappers(root);
        root.querySelectorAll('br').forEach(function (br) {
            if (br.classList.contains('rbt-br-after-block') || br.closest('.ProseMirror, .rbt-paraphrase')) return;
            var prev = br.previousSibling;
            while (prev && prev.nodeType === Node.TEXT_NODE && !prev.textContent.trim()) prev = prev.previousSibling;
            if (prev && prev.nodeType === Node.ELEMENT_NODE && /^(P|DIV|H[1-6]|UL|OL|TABLE|BLOCKQUOTE)$/.test(prev.tagName) &&
                !prev.classList.contains('rbt-inline-verse')) {
                br.classList.add('rbt-br-after-block');
            }
        });
    }
    (function () {
        var textRoot = document.getElementById('container') || document.getElementById('mainTextArea');
        if (!textRoot) return;
        markBlockBreaks(textRoot);
        if (!window.MutationObserver) return;
        var pending = false;
        new MutationObserver(function () {
            if (pending) return;
            pending = true;
            window.requestAnimationFrame(function () { pending = false; markBlockBreaks(textRoot); });
        }).observe(textRoot, { childList: true, subtree: true });
    })();

    // Parentheses toggle logic
    function wrapParenthesesText(element) {
        if (!element) return;
        function wrapTextNodes(node) {
            if (node.nodeType === Node.TEXT_NODE) {
                // Skip any text node contained inside an <h5> heading — do not wrap those
                if (node.parentElement && node.parentElement.closest && node.parentElement.closest('h5')) {
                    return;
                }

                // Match parentheses containing quoted names in many international quote styles
                // Examples: ("Name"), („Name”), (“Name”), («Name»), (‘Name’)
                // Only wrap when the inner content is quoted (requires both opening and closing quote)
                // Skip wrapping if the inner content is exactly aiōn / aion (any diacritics or case)
                let replaced = node.textContent.replace(/\(\s*["“”„«»‹›'‘’][^)]*?["“”„«»‹›'‘’]\s*\)/g, function(match) {
                    // Extract inner text without surrounding parentheses
                    let inner = match.slice(1, -1).trim();
                    // Strip surrounding quotes if present
                    inner = inner.replace(/^["“”„«»‹›'‘’]+|["“”„«»‹›'‘’]+$/g, '').trim();

                    // Normalize: remove diacritics and non-letter characters, lower-case
                    try {
                        inner = inner.normalize && inner.normalize('NFD') ? inner.normalize('NFD') : inner;
                        inner = inner.replace(/\p{M}/gu, ''); // remove diacritic marks
                    } catch (e) {
                        // If Unicode property escapes are not supported, fall back to simple removal
                        inner = inner.replace(/[\u0300-\u036f]/g, '');
                    }
                    inner = inner.toLowerCase().replace(/[^a-z]+/g, '');

                    if (inner === 'aion') {
                        // Leave '(aiōn)' visible — do not wrap it
                        return match;
                    }

                    return '<span class="paren-hide">' + match + '</span>';
                });
                if (replaced !== node.textContent) {
                    const temp = document.createElement('span');
                    temp.innerHTML = replaced;
                    while (temp.firstChild) {
                        node.parentNode.insertBefore(temp.firstChild, node);
                    }
                    node.parentNode.removeChild(node);
                }
            } else if (node.nodeType === Node.ELEMENT_NODE) {
                Array.from(node.childNodes).forEach(wrapTextNodes);
            }
        }
        wrapTextNodes(element);
    }

    // Prefer commonly used IDs but fall back to alternate IDs present in other templates
    const paraphraseEl = document.getElementById('paraphraseContainer') || document.getElementById('paraphrase-area') || document.getElementById('paraphrase');
    const literalEl = document.getElementById('literal-pane') || document.getElementById('literal-area') || document.getElementById('literal');

    wrapParenthesesText(paraphraseEl);
    wrapParenthesesText(literalEl);

    function getAdjacentTextNode(node, side) {
        let n = side === 'prev' ? node.previousSibling : node.nextSibling;
        if (!n) return null;
        if (n.nodeType === Node.TEXT_NODE) return n;
        if (side === 'prev') {
            let last = n;
            while (last && last.nodeType !== Node.TEXT_NODE) {
                if (last.lastChild) last = last.lastChild;
                else return null;
            }
            return last && last.nodeType === Node.TEXT_NODE ? last : null;
        } else {
            let first = n;
            while (first && first.nodeType !== Node.TEXT_NODE) {
                if (first.firstChild) first = first.firstChild;
                else return null;
            }
            return first && first.nodeType === Node.TEXT_NODE ? first : null;
        }
    }

    function hideParenSpan(span) {
        const prevText = getAdjacentTextNode(span, 'prev');
        const nextText = getAdjacentTextNode(span, 'next');
        if (prevText) {
            const m = prevText.textContent.match(/(\s+)$/);
            if (m && nextText && nextText.textContent.match(/^[,\.\;:\!\?\)\%]/)) {
                span.dataset.prevTrailingSpaces = m[1];
                prevText.textContent = prevText.textContent.slice(0, -m[1].length);
            } else if (!m && prevText.textContent && nextText && /^[A-Za-z0-9]/.test(nextText.textContent)) {
                prevText.textContent = prevText.textContent + ' ';
                span.dataset.addedSpace = '1';
            }
        }
        span.style.setProperty('display', 'none', 'important');
    }

    setTimeout(() => {
        document.querySelectorAll('.paren-hide').forEach(span => {
            hideParenSpan(span);
        });
    }, 0);

    const literalToggleButton = document.getElementById("literalToggleButton");
    const imageToggleButton = document.getElementById("imageToggleButton");
    const h5ToggleButton = document.getElementById("h5ToggleButton");
    const verseRefToggleButton = document.getElementById("verseRefToggleButton");
    const parenthesesToggleButton = document.getElementById("parenthesesToggleButton");
    const notesToggleButton = document.getElementById("notesToggleButton");
    const toggleDivContainer = document.getElementById("toggleDivContainer");

    // Keep the tool's icon fixed and expose its state through aria-pressed.
    function toggleLabel(button, isPressed, fallbackLabel) {
        const label = (button && button.dataset && button.dataset.label) || fallbackLabel;
        if (button) {
            button.setAttribute('aria-label', label);
            button.setAttribute('aria-pressed', isPressed ? 'true' : 'false');
        }
        return button ? button.innerHTML : '';
    }
    // Accept multiple possible IDs used across templates for the paraphrase/literal panes
    const paraphraseContainer = document.getElementById("paraphraseContainer") || document.getElementById("paraphrase-area") || document.getElementById("paraphrase");
    const container = document.getElementById("container") || document.getElementById("mainTextArea");
    const baseFontSize = container ? parseFloat(window.getComputedStyle(container).fontSize) || 16 : 16;
    const verseRefs = document.querySelectorAll(".verse_ref");
    const literalPane = document.getElementById("literal-pane") || document.getElementById("literal-area") || document.getElementById("literal");
    const notesPane = document.getElementById("notes-pane");
    const fontSizeButtons = document.querySelectorAll(".rbt-dock__size-option");
    const mobileFontSizeButton = document.querySelector(".rbt-dock__size-current");
    
    const isMobile = window.innerWidth <= 768;
    
    // Font size management
    // Keep Small at the old Medium size, Medium at the old Large size, and Large at 25px on desktop.
    const FONT_SIZE_PRESETS = { small: 100, medium: 119, large: 147.05882352941177 };
    let currentFontSizePreset = 'medium';
    let currentFontSize = FONT_SIZE_PRESETS.medium;

    // Scalable <h5> headings: remember original computed sizes so scaling is consistent
    const scalableH5s = [];
    function collectH5Sizes() {
        const root = document.getElementById('container') || document.getElementById('mainTextArea') || document.body;
        const nodes = root.querySelectorAll('h5');
        nodes.forEach(node => {
            if (!node.dataset.origFontSize) {
                const fs = window.getComputedStyle(node).fontSize;
                node.dataset.origFontSize = parseFloat(fs) || '';
                scalableH5s.push(node);
            }
        });
    }

    // Initial collection
    collectH5Sizes();

    // Watch for dynamically inserted h5 elements (e.g., via AJAX or template replacements)
    if (window.MutationObserver) {
        const h5Observer = new MutationObserver(function(mutations) {
            mutations.forEach(function(m) {
                m.addedNodes && m.addedNodes.forEach(function(n) {
                    if (n.nodeType !== 1) return;
                    // Leave the inline chapter editor's DOM alone: ProseMirror re-renders any node
                    // changed from outside, which would re-trigger this observer endlessly.
                    if (n.closest && n.closest('.ProseMirror')) return;
                    if (n.matches && n.matches('h5')) {
                        if (!n.dataset.origFontSize) {
                            const fs = window.getComputedStyle(n).fontSize;
                            n.dataset.origFontSize = parseFloat(fs) || '';
                            scalableH5s.push(n);
                            n.style.fontSize = (parseFloat(n.dataset.origFontSize) * currentFontSize / 100) + 'px';
                        }
                    }
                    const nested = n.querySelectorAll && n.querySelectorAll('h5');
                    if (nested && nested.length) {
                        nested.forEach(h5 => {
                            if (!h5.dataset.origFontSize && !h5.closest('.ProseMirror')) {
                                const fs = window.getComputedStyle(h5).fontSize;
                                h5.dataset.origFontSize = parseFloat(fs) || '';
                                scalableH5s.push(h5);
                                h5.style.fontSize = (parseFloat(h5.dataset.origFontSize) * currentFontSize / 100) + 'px';
                            }
                        });
                    }
                });
            });
        });
        h5Observer.observe(document.body, { childList: true, subtree: true });
    }
    function updateFontSize() {
        const targetContainer = document.getElementById('container') || document.getElementById('mainTextArea');
        if (targetContainer) {
            targetContainer.style.fontSize = (baseFontSize * currentFontSize / 100) + 'px';
            localStorage.setItem('chapterFontSizePreset', currentFontSizePreset);
        }
        // The paraphrase (reader-paraphrase.css sets it 1.145em of its parent) sits outside
        // the text root on OT pages, so it follows the size here; on NT pages it's inside.
        const readerParaphrase = document.getElementById('reader-paraphrase');
        if (readerParaphrase && targetContainer && !targetContainer.contains(readerParaphrase)) {
            readerParaphrase.style.fontSize = (baseFontSize * currentFontSize / 100 * 1.145) + 'px';
        }

        fontSizeButtons.forEach(button => {
            const isSelected = button.dataset.fontSize === currentFontSizePreset;
            button.classList.toggle('is-active', isSelected);
            button.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
        });
        if (mobileFontSizeButton) {
            const label = currentFontSizePreset.charAt(0).toUpperCase() + currentFontSizePreset.slice(1);
            mobileFontSizeButton.querySelector('.rbt-dock__size-current-label').textContent =
                label === 'Medium' ? 'Med' : label;
            mobileFontSizeButton.setAttribute('aria-label', `Text size: ${label}. Tap to change.`);
            mobileFontSizeButton.setAttribute('title', `Text size: ${label}. Tap to change.`);
        }

        // Also scale any collected <h5> headings proportionally to preserve layout
        scalableH5s.forEach(h5 => {
            const orig = parseFloat(h5.dataset.origFontSize || '');
            if (orig && !isNaN(orig)) {
                h5.style.fontSize = (orig * currentFontSize / 100) + 'px';
            }
        });
    }
    
    // Apply the size on every load, not only when one was saved: otherwise a first visit
    // showed the bare base size (= Small) while Medium was marked, and picking Small changed
    // nothing.
    const savedFontSizePreset = localStorage.getItem('chapterFontSizePreset');
    if (Object.prototype.hasOwnProperty.call(FONT_SIZE_PRESETS, savedFontSizePreset)) {
        currentFontSizePreset = savedFontSizePreset;
        currentFontSize = FONT_SIZE_PRESETS[currentFontSizePreset];
    }
    updateFontSize();
    
    // Every book opens with the translation and its images column; Literal (L) is one click away.
    let isLiteralVisible = false;
    let isImageVisible = true;
    let isH5Visible = true;
    let isVerseRefVisible = false;
    let isParenthesesVisible = false;
    let isNotesVisible = false;

    function updateLiteralButtonLabel() {
        if (literalToggleButton) {
            literalToggleButton.innerHTML = toggleLabel(literalToggleButton,
                isLiteralVisible, 'Literal (L)');
        }
    }

    // Literal and Notes are independent: either, both or neither can be on. With either on the
    // right-hand column shows (reader-follow.js fills it with the verse being read).
    function updateLayout() {
        const isWideScreen = window.innerWidth > 768;

        if (toggleDivContainer && literalPane && paraphraseContainer) {
            const anyOn = isLiteralVisible || isNotesVisible;
            literalPane.style.display = isLiteralVisible ? "block" : "none";
            if (notesPane) notesPane.style.display = isNotesVisible ? "block" : "none";
            toggleDivContainer.style.display = anyOn ? "block" : "none";
            paraphraseContainer.style.width = anyOn && isWideScreen ? "50%" : "100%";
            if (notesToggleButton) notesToggleButton.setAttribute('aria-pressed', isNotesVisible ? 'true' : 'false');
        }

        updateLiteralButtonLabel();
    }

    updateLayout();
    
    function toggleVerseRefs() {
        verseRefs.forEach(function(ref) {
            ref.style.display = isVerseRefVisible ? "none" : "inline";
        });
        isVerseRefVisible = !isVerseRefVisible;
        if (verseRefToggleButton) {
            verseRefToggleButton.innerHTML = toggleLabel(verseRefToggleButton,
                isVerseRefVisible, 'Verse References (V)');
        }
    }

    if (literalToggleButton) {
        literalToggleButton.addEventListener("click", function() {
            isLiteralVisible = !isLiteralVisible;
            updateLayout();
        });
    }

    function toggleH5Headers() {
        const root = document.getElementById('container') || document.getElementById('mainTextArea') || document.body;
        root.querySelectorAll('h5').forEach(function(el) {
            el.style.display = isH5Visible ? 'none' : '';
        });
        isH5Visible = !isH5Visible;
        if (h5ToggleButton) {
            h5ToggleButton.innerHTML = toggleLabel(h5ToggleButton,
                isH5Visible, 'Headers (H)');
        }
    }

    if (h5ToggleButton) {
        h5ToggleButton.addEventListener("click", toggleH5Headers);
    }

    if (imageToggleButton) {
        imageToggleButton.addEventListener("click", function() {
            // Image blocks, and the thumbnail rows media-modal.js gathers them into.
            const tooltipContainers = document.querySelectorAll(".rbt-media-row, .tooltip-container");
            // Collapsed, not display:none: the media block is what puts the next verse on a
            // new line (media-modal.js drops the <br> after it), so it stays a zero-height block.
            tooltipContainers.forEach(function(container) {
                container.classList.toggle('rbt-media-collapsed', isImageVisible);
            });
            isImageVisible = !isImageVisible;
            imageToggleButton.setAttribute('aria-pressed', isImageVisible ? 'true' : 'false');
        });
    }

    if (verseRefToggleButton) {
        verseRefToggleButton.addEventListener("click", toggleVerseRefs);
    }

    if (notesToggleButton) {
        notesToggleButton.addEventListener("click", function() {
            isNotesVisible = !isNotesVisible;
            updateLayout();
        });
    }
    
    function toggleParentheses() {
        const willShow = !isParenthesesVisible;


        document.querySelectorAll('.paren-hide').forEach(span => {
            const prevText = getAdjacentTextNode(span, 'prev');
            const nextText = getAdjacentTextNode(span, 'next');

            if (willShow) {
                // Restore any previously-modified whitespace
                if (prevText && span.dataset.prevTrailingSpaces) {
                    prevText.textContent = prevText.textContent + span.dataset.prevTrailingSpaces;
                    delete span.dataset.prevTrailingSpaces;
                }
                if (prevText && span.dataset.addedSpace) {
                    // remove the single space we added when hiding
                    prevText.textContent = prevText.textContent.replace(/\s$/,'');
                    delete span.dataset.addedSpace;
                }
                span.style.setProperty('display', 'inline', 'important');
            } else {
                // Before hiding, adjust surrounding whitespace to avoid stray spaces before punctuation
                // If prevText ends with whitespace and nextText starts with punctuation, remove that trailing space
                if (prevText) {
                    const m = prevText.textContent.match(/(\s+)$/);
                    if (m && nextText && nextText.textContent.match(/^[,\.\;:\!\?\)\%]/)) {
                        // save the exact spaces so we can restore later
                        span.dataset.prevTrailingSpaces = m[1];
                        prevText.textContent = prevText.textContent.slice(0, -m[1].length);
                    } else if (!m && prevText.textContent && nextText && /^[A-Za-z0-9]/.test(nextText.textContent)) {
                        // no space between prev and next word; ensure a single space remains so words don't join
                        prevText.textContent = prevText.textContent + ' ';
                        span.dataset.addedSpace = '1';
                    }
                }

                span.style.setProperty('display', 'none', 'important');
            }
        });

        isParenthesesVisible = willShow;
        if (parenthesesToggleButton) {
            parenthesesToggleButton.innerHTML = toggleLabel(parenthesesToggleButton,
                isParenthesesVisible, 'Names (P)');
        }
    }
    
    if (parenthesesToggleButton) {
        parenthesesToggleButton.addEventListener("click", toggleParentheses);
    }

    // Blue and magenta highlighting toggles.
    // The verse HTML is meant to mark words with color: blue and color: #ff00aa, but some
    // verses were pasted with other spellings of the same colours (#0000ff, rgb(0, 0, 255),
    // #ff1493, #ff00ff, a <font color> tag). Each list holds the browser's normalised form
    // (style.color reports rgb()). Other colours (commentary in notes, black) are left as they are.
    const HIGHLIGHT_COLOURS = {
        blue: ['blue', 'rgb(0, 0, 255)'],
        magenta: ['rgb(255, 0, 170)', 'rgb(255, 20, 147)', 'rgb(255, 0, 255)', 'rgb(255, 50, 204)'],
    };
    const highlightVisible = { blue: true, magenta: true };

    function highlightKind(node) {
        let colour = node.style.color;
        if (!colour && node.tagName === 'FONT' && node.getAttribute('color')) {
            const probe = document.createElement('span');
            probe.style.color = node.getAttribute('color');
            colour = probe.style.color;
        }
        if (!colour) return null;
        if (HIGHLIGHT_COLOURS.blue.indexOf(colour) >= 0) return 'blue';
        if (HIGHLIGHT_COLOURS.magenta.indexOf(colour) >= 0) return 'magenta';
        return null;
    }

    // The word-for-word text and the paraphrase (#reader-paraphrase sits outside #container
    // on OT pages) both carry the colours.
    function highlightRoots() {
        const roots = ['mainTextArea', 'container', 'reader-paraphrase']
            .map(function(id) { return document.getElementById(id); })
            .filter(Boolean);
        const outer = roots.filter(function(root) {
            return !roots.some(function(other) { return other !== root && other.contains(root); });
        });
        return outer.length ? outer : [document.body];
    }

    function highlightFlag(kind) { return kind === 'blue' ? 'origColorBlue' : 'origColorMagenta'; }

    function hideHighlights(kind, scope) {
        const flag = highlightFlag(kind);
        const nodes = scope.matches && scope.matches('span, font') ? [scope] : [];
        nodes.push.apply(nodes, scope.querySelectorAll ? scope.querySelectorAll('span, font') : []);
        nodes.forEach(function(node) {
            if (node.dataset[flag] === undefined && highlightKind(node) === kind) {
                node.dataset[flag] = node.style.color;
                node.style.color = 'inherit';
            }
        });
    }

    function showHighlights(kind, scope) {
        const flag = highlightFlag(kind);
        scope.querySelectorAll('span, font').forEach(function(node) {
            if (node.dataset[flag] !== undefined) {
                node.style.color = node.dataset[flag];
                delete node.dataset[flag];
            }
        });
    }

    // Text put in later (a translated paraphrase arriving, a staff edit, a chapter swap)
    // follows the current choice.
    if (window.MutationObserver) {
        const highlightObserver = new MutationObserver(function(records) {
            ['blue', 'magenta'].forEach(function(kind) {
                if (highlightVisible[kind]) return;
                records.forEach(function(record) {
                    record.addedNodes.forEach(function(node) {
                        if (node.nodeType === 1) hideHighlights(kind, node);
                    });
                });
            });
        });
        highlightRoots().forEach(function(root) {
            highlightObserver.observe(root, { childList: true, subtree: true });
        });
    }

    function toggleHighlight(kind, button) {
        const hide = highlightVisible[kind];
        highlightRoots().forEach(function(root) {
            if (hide) hideHighlights(kind, root);
            else showHighlights(kind, root);
        });
        highlightVisible[kind] = !hide;
        if (button) {
            button.classList.toggle('active', !hide);
            button.setAttribute('aria-pressed', !hide ? 'true' : 'false');
        }
    }

    const blueToggleButton = document.getElementById("blueToggleButton");
    const magentaToggleButton = document.getElementById("magentaToggleButton");
    function toggleBlue() { toggleHighlight('blue', blueToggleButton); }
    function toggleMagenta() { toggleHighlight('magenta', magentaToggleButton); }

    if (blueToggleButton) {
        blueToggleButton.addEventListener("click", toggleBlue);
    }

    if (magentaToggleButton) {
        magentaToggleButton.addEventListener("click", toggleMagenta);
    }
    
    fontSizeButtons.forEach(button => {
        button.addEventListener("click", function() {
            const preset = button.dataset.fontSize;
            if (Object.prototype.hasOwnProperty.call(FONT_SIZE_PRESETS, preset)) {
                currentFontSizePreset = preset;
                currentFontSize = FONT_SIZE_PRESETS[preset];
                updateFontSize();
            }
        });
    });

    if (mobileFontSizeButton) {
        mobileFontSizeButton.addEventListener("click", function() {
            const presets = Object.keys(FONT_SIZE_PRESETS);
            const nextPreset = presets[(presets.indexOf(currentFontSizePreset) + 1) % presets.length];
            currentFontSizePreset = nextPreset;
            currentFontSize = FONT_SIZE_PRESETS[nextPreset];
            updateFontSize();
        });
    }

    function handleKeyDown(event) {
        if (event.target.tagName === 'INPUT' || event.target.tagName === 'TEXTAREA' || event.target.isContentEditable) return;
        // The Hebrew literal and notes are part of the word-for-word view (OT pages).
        if ((event.key === "l" || event.key === "n") && document.body.classList.contains('rbt-paraphrase-view')) return;

        if (event.key === "v") {
            toggleVerseRefs();
        } else if (event.key === "h" && h5ToggleButton) { 
            h5ToggleButton.click();
        } else if (event.key === "i") { 
            if (imageToggleButton) imageToggleButton.click();
        } else if (event.key === "l") { 
            if (literalToggleButton) literalToggleButton.click();
        } else if (event.key === "p") {
            toggleParentheses();
        } else if (event.key === "b") {
            toggleBlue();
        } else if (event.key === "m") {
            toggleMagenta();
        } else if (event.key === "n") {
            if (notesToggleButton) notesToggleButton.click();
        }
    }
    document.addEventListener("keydown", handleKeyDown);

    window.addEventListener('resize', function() {
        const currentIsMobile = window.innerWidth <= 768;
        if (currentIsMobile !== isMobile) {
            location.reload();
        }
    });

    toggleVerseRefs();

    // Footnote zoom functionality
    const zoomOverlay = document.createElement('div');
    zoomOverlay.className = 'footnote-zoom-overlay';
    document.body.appendChild(zoomOverlay);

    const zoomContainer = document.createElement('div');
    zoomContainer.className = 'footnote-zoom-container';
    zoomContainer.innerHTML = `
        <div class="zoom-header">
            <span class="zoom-location"></span>
            <button class="zoom-close" aria-label="Close">&times;</button>
        </div>
        <div class="zoom-content"></div>
        <div class="zoom-hint">Press Escape or click outside to close</div>
    `;
    document.body.appendChild(zoomContainer);

    const zoomLocation = zoomContainer.querySelector('.zoom-location');
    const zoomContent = zoomContainer.querySelector('.zoom-content');
    const zoomClose = zoomContainer.querySelector('.zoom-close');

    function openFootnoteZoom(row) {
        const cells = row.querySelectorAll('td');
        if (cells.length < 2) return;

        const contentCell = cells[1];
        const locationEl = contentCell.querySelector('.note-location');
        const location = locationEl ? locationEl.textContent : '';
        
        let fullContent;
        if (contentCell.hasAttribute('data-full-content')) {
            fullContent = contentCell.getAttribute('data-full-content');
            const temp = document.createElement('div');
            temp.innerHTML = fullContent;
            const locEl = temp.querySelector('.note-location');
            if (locEl) locEl.remove();
            fullContent = temp.innerHTML;
        } else {
            const contentClone = contentCell.cloneNode(true);
            const locClone = contentClone.querySelector('.note-location');
            if (locClone) locClone.remove();
            fullContent = contentClone.innerHTML;
        }

        zoomLocation.textContent = location;
        zoomContent.innerHTML = fullContent;

        requestAnimationFrame(() => {
            zoomOverlay.classList.add('active');
            zoomContainer.classList.add('active');
            document.body.style.overflow = 'hidden';
        });
    }

    function closeFootnoteZoom() {
        zoomOverlay.classList.remove('active');
        zoomContainer.classList.remove('active');
        document.body.style.overflow = '';
    }

    function wrapFootnoteExcerpts() {
        const footnoteRows = document.querySelectorAll('#notes-pane .notes-table tr');
        footnoteRows.forEach(row => {
            const cells = row.querySelectorAll('td');
            if (cells.length < 2) return;
            
            const contentCell = cells[1];
            if (contentCell.querySelector('.footnote-excerpt')) return;
            
            const locationEl = contentCell.querySelector('.note-location');
            const excerptWrapper = document.createElement('div');
            excerptWrapper.className = 'footnote-excerpt';
            
            const fullContentHtml = contentCell.innerHTML;
            contentCell.setAttribute('data-full-content', fullContentHtml);
            
            Array.from(contentCell.childNodes).forEach(node => {
                if (node !== locationEl) {
                    excerptWrapper.appendChild(node.cloneNode(true));
                }
            });
            
            contentCell.innerHTML = '';
            if (locationEl) contentCell.appendChild(locationEl);
            contentCell.appendChild(excerptWrapper);
            
            const hint = document.createElement('div');
            hint.className = 'read-more-hint';
            hint.textContent = 'Tap to read full note';
            contentCell.appendChild(hint);
            
            requestAnimationFrame(() => {
                if (excerptWrapper.scrollHeight <= excerptWrapper.clientHeight + 5) {
                    excerptWrapper.classList.add('short');
                    hint.style.display = 'none';
                }
            });
        });
    }

    function attachFootnoteZoomListeners() {
        const footnoteRows = document.querySelectorAll('#notes-pane .notes-table tr');
        footnoteRows.forEach(row => {
            row.addEventListener('click', function(e) {
                if (e.target.tagName === 'A') return;
                openFootnoteZoom(row);
            });
        });
    }

    zoomClose.addEventListener('click', closeFootnoteZoom);
    zoomOverlay.addEventListener('click', closeFootnoteZoom);

    document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape' && zoomContainer.classList.contains('active')) {
            closeFootnoteZoom();
        }
    });

    zoomContainer.addEventListener('click', function(e) {
        e.stopPropagation();
    });

    wrapFootnoteExcerpts();
    attachFootnoteZoomListeners();

    if (notesPane) {
        const notesObserver = new MutationObserver(function() {
            wrapFootnoteExcerpts();
            attachFootnoteZoomListeners();
        });
        notesObserver.observe(notesPane, { childList: true, subtree: true });
    }

    // Inline footnote popup system
    initializeFootnotePopups();
});

function initializeFootnotePopups() {
    let footnotePopupOverlay = document.createElement('div');
    footnotePopupOverlay.className = 'footnote-popup-overlay';
    document.body.appendChild(footnotePopupOverlay);

    let footnotePopup = document.createElement('div');
    footnotePopup.className = 'footnote-popup';
    footnotePopup.setAttribute('role', 'dialog');
    footnotePopup.setAttribute('aria-modal', 'true');
    footnotePopup.innerHTML = `
        <div class="footnote-popup-header">
            <span class="footnote-popup-handle" aria-hidden="true"></span>
            <div class="footnote-popup-heading">
                <span class="footnote-popup-eyebrow">Note</span>
                <h3 class="footnote-popup-title">Footnote</h3>
            </div>
            <kbd class="footnote-popup-esc" title="Press Escape to close">Esc</kbd>
            <button class="footnote-popup-close" type="button" aria-label="Close"><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" fill="none"/></svg></button>
        </div>
        <div class="footnote-popup-content"></div>
    `;
    document.body.appendChild(footnotePopup);

    const footnotePopupTitle = footnotePopup.querySelector('.footnote-popup-title');
    const footnotePopupContent = footnotePopup.querySelector('.footnote-popup-content');
    const footnotePopupClose = footnotePopup.querySelector('.footnote-popup-close');

    function sanitizeFootnoteContent(content) {
        try {
            const tmp = document.createElement('div');
            tmp.innerHTML = content || '';

            const nl = tmp.querySelector('.note-location');
            if (nl) {
                nl.remove();
            }

            return tmp.innerHTML.trim();
        } catch (e) {
            return content;
        }
    }

    function showFootnotePopup(footnoteId, content, title) {
        footnotePopupTitle.textContent = title || 'Footnote ' + footnoteId;
        const sanitized = sanitizeFootnoteContent(content || '<p>Loading footnote content...</p>');
        footnotePopupContent.innerHTML = sanitized;
        
        if (closeTimer) {
            clearTimeout(closeTimer);
            closeTimer = null;
            footnotePopup.classList.remove('is-closing');
            footnotePopupOverlay.classList.remove('is-closing');
        }
        footnotePopup.style.transform = '';
        footnotePopupContent.scrollTop = 0;
        requestAnimationFrame(() => {
            footnotePopupOverlay.classList.add('active');
            footnotePopup.classList.add('active');
            document.body.style.overflow = 'hidden';
        });
    }

    let closeTimer = null;
    function closeFootnotePopup() {
        if (!footnotePopup.classList.contains('active') || closeTimer) return;
        const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        footnotePopup.classList.add('is-closing');
        footnotePopupOverlay.classList.add('is-closing');
        closeTimer = setTimeout(function() {
            closeTimer = null;
            footnotePopupOverlay.classList.remove('active', 'is-closing');
            footnotePopup.classList.remove('active', 'is-closing');
            footnotePopup.style.transform = '';
            document.body.style.overflow = '';
        }, reduced ? 0 : 190);
    }

    // Phones: drag the sheet down by its header to close it.
    (function () {
        const header = footnotePopup.querySelector('.footnote-popup-header');
        let startY = null, dy = 0;
        header.addEventListener('touchstart', function (e) {
            if (e.target.closest('button')) return;
            startY = e.touches[0].clientY;
            dy = 0;
            footnotePopup.classList.add('is-dragging');
        }, { passive: true });
        header.addEventListener('touchmove', function (e) {
            if (startY === null) return;
            dy = Math.max(0, e.touches[0].clientY - startY);
            footnotePopup.style.transform = 'translateY(' + dy + 'px)';
        }, { passive: true });
        header.addEventListener('touchend', function () {
            if (startY === null) return;
            startY = null;
            footnotePopup.classList.remove('is-dragging');
            if (dy > 90) {
                closeFootnotePopup();
            } else {
                footnotePopup.style.transform = '';
            }
        });
    })();

    footnotePopupClose.addEventListener('click', function(e) {
        e.stopPropagation();
        closeFootnotePopup();
    });
    
    footnotePopupOverlay.addEventListener('click', closeFootnotePopup);
    
    const touchScreen = window.matchMedia && window.matchMedia('(hover: none) and (pointer: coarse)');
    footnotePopup.addEventListener('click', function(e) {
        e.stopPropagation();
        // On a phone or tablet a tap anywhere on the pop-up closes it (not on a link, and not
        // in edit mode, where tapping the footnote edits it).
        if (touchScreen && touchScreen.matches && !document.body.classList.contains('rbt-edit-mode') && !e.target.closest('a, [data-rbt-ui]')) {
            closeFootnotePopup();
        }
    });

    document.addEventListener('keydown', function(e) {
        // Not when Escape was taken by the inline editor (staff), which discards its edit.
        if (e.key === 'Escape' && footnotePopup.classList.contains('active') && !e.defaultPrevented) {
            closeFootnotePopup();
        }
    });

    const footnoteCache = {};
    
    function preloadFootnoteData() {
        const allFootnoteLinks = document.querySelectorAll('a[href*="?footnote="]');
        const notesPane = document.getElementById('notes-pane');
        
        if (!notesPane) return;
        
        const notesTable = notesPane.querySelector('table');
        if (!notesTable) return;
        
        const verseToRows = {};
        const footnoteRows = notesTable.querySelectorAll('tr');
        
        footnoteRows.forEach((row, rowIndex) => {
            const cells = row.querySelectorAll('td');
            if (cells.length < 2) return;
            
            const verseRef = cells[0].textContent.trim();
            if (!verseRef) return;
            
            if (!verseToRows[verseRef]) {
                verseToRows[verseRef] = [];
            }
            
            const contentCell = cells[1];
            const locationEl = contentCell.querySelector('.note-location');
            const location = locationEl ? locationEl.textContent.trim() : verseRef;
            
            let content;
            if (contentCell.hasAttribute('data-full-content')) {
                content = contentCell.getAttribute('data-full-content');
            } else {
                const contentClone = contentCell.cloneNode(true);
                const locClone = contentClone.querySelector('.note-location');
                if (locClone) locClone.remove();
                content = contentClone.innerHTML;
            }
            
            verseToRows[verseRef].push({ location, content, rowIndex });
        });
        
        const linksByVerse = {};
        
        allFootnoteLinks.forEach(link => {
            const href = link.getAttribute('href');
            const match = href.match(/[?&]footnote=([^&]+)/);
            if (!match) return;
            
            const footnoteId = match[1];
            const parts = footnoteId.split('-');
            if (parts.length < 3) return;
            
            const book = parts[0];
            const chapter = parts[1];
            const verse = parts[2];
            const verseRef = `${book}. ${chapter}:${verse}`;
            
            if (!linksByVerse[verseRef]) {
                linksByVerse[verseRef] = [];
            }
            linksByVerse[verseRef].push(footnoteId);
        });
        
        Object.keys(linksByVerse).forEach(verseRef => {
            const footnoteIds = linksByVerse[verseRef];
            const rows = verseToRows[verseRef];
            
            if (!rows || rows.length === 0) return;
            
            footnoteIds.forEach((footnoteId, index) => {
                const rowIndex = Math.min(index, rows.length - 1);
                const sanitizedContent = sanitizeFootnoteContent(rows[rowIndex].content);
                footnoteCache[footnoteId] = {
                    title: rows[rowIndex].location,
                    content: sanitizedContent
                };
            });
        });
    }
    
    preloadFootnoteData();

    function attachFootnotePopupHandlers() {
        const footnoteLinks = document.querySelectorAll('a[href*="?footnote="]');
        
        footnoteLinks.forEach(link => {
            if (link.dataset.footnoteHandled) return;
            if (link.closest('#notes-pane')) return;
            
            link.dataset.footnoteHandled = 'true';
            
            link.addEventListener('click', function(e) {
                e.preventDefault();
                e.stopPropagation();
                
                const href = link.getAttribute('href');
                const match = href.match(/\?footnote=([^&]+)/);
                if (!match) return;
                
                const footnoteId = match[1];
                const urlParams = new URLSearchParams(window.location.search);
                const currentLang = urlParams.get('lang') || 'en';
                
                // Extract book parameter from the footnote link href (NT footnotes include &book=...)
                const hrefParams = new URLSearchParams(href.replace('?', ''));
                const linkBook = hrefParams.get('book');
                // Fall back to current page's book if not in href
                const currentBook = linkBook || urlParams.get('book') || '';
                
                const cacheKey = footnoteId + '_' + currentBook + '_' + currentLang;
                // Which footnote is showing: the inline editor (staff) edits it in place.
                footnotePopup.dataset.footnote = footnoteId;
                footnotePopup.dataset.book = currentBook;
                footnotePopup.dataset.lang = currentLang;
                
                if (footnoteCache[cacheKey]) {
                    showFootnotePopup(footnoteId, footnoteCache[cacheKey].content, footnoteCache[cacheKey].title);
                    return;
                }
                
                // Build fetch URL with book param if available
                let fetchUrl = '/footnote/' + footnoteId + '/json/?lang=' + currentLang;
                if (currentBook) {
                    fetchUrl += '&book=' + encodeURIComponent(currentBook);
                }
                
                fetch(fetchUrl)
                    .then(response => {
                        if (!response.ok) {
                            throw new Error('Footnote not found');
                        }
                        return response.json();
                    })
                    .then(data => {
                        const title = data.title || 'Footnote ' + footnoteId;
                        const content = data.content || '<p>No content available</p>';
                        
                        const sanitizedContent = sanitizeFootnoteContent(content);
                        footnoteCache[cacheKey] = { title: title, content: sanitizedContent };
                        
                        showFootnotePopup(footnoteId, sanitizedContent, title);
                    })
                    .catch(error => {
                        console.error('Error fetching footnote:', error);
                        let fallbackUrl = '/?footnote=' + footnoteId + '&lang=' + currentLang;
                        if (currentBook) {
                            fallbackUrl += '&book=' + encodeURIComponent(currentBook);
                        }
                        window.location.href = fallbackUrl;
                    });
            });
        });
    }

    attachFootnotePopupHandlers();

    // After the inline editor (staff) saves a footnote: show the new text in the pop-up (if
    // it's showing that footnote), in later pop-ups and in the chapter's notes table.
    window.rbtFootnotes = {
        setContent: function (footnoteId, html) {
            const sanitized = sanitizeFootnoteContent(html);
            Object.keys(footnoteCache).forEach(key => {
                if (key === footnoteId || key.startsWith(footnoteId + '_')) footnoteCache[key].content = sanitized;
            });
            if (footnotePopup.classList.contains('active') && footnotePopup.dataset.footnote === footnoteId &&
                !footnotePopupContent.querySelector('.ProseMirror')) {
                footnotePopupContent.innerHTML = sanitized;
            }
            document.querySelectorAll('#notes-pane a[href*="footnote=' + footnoteId + '"]').forEach(link => {
                const href = link.getAttribute('href') || '';
                if (!new RegExp('[?&]footnote=' + footnoteId + '(&|$)').test(href)) return;
                const cell = link.closest('tr') && link.closest('tr').cells[1];
                if (!cell) return;
                const location = cell.querySelector('.note-location');
                cell.innerHTML = (location ? location.outerHTML : '') + html;
                if (cell.hasAttribute('data-full-content')) cell.setAttribute('data-full-content', html);
            });
        },
    };

    const footnotePopupObserver = new MutationObserver(attachFootnotePopupHandlers);
    footnotePopupObserver.observe(document.body, { childList: true, subtree: true });
}
