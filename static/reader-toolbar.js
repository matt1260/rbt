/*
 * Reader toolbar: four interchangeable ways to control a chapter (Genesis, OT and NT pages,
 * Joseph and Aseneth, the Gospel of Judas).
 *
 *   bar     a slim reading bar at the bottom, with a settings sheet and a chapter picker
 *   ribbon  a toolbar across the top of the text with every control in view
 *   drawer  one "Reading options" button and a side drawer; arrows at the screen edges
 *   rail    a compact rail in the left margin with labelled flyouts
 *
 * None of them does the work itself. The template still renders the original controls
 * (#toggleButtonsContainer, hidden while a toolbar is on) and chapter-viewer.js,
 * reader-paraphrase.js and the language modal keep driving them; every control here
 * clicks its original and reads its state back (aria-pressed, .active, .is-active, the
 * body's rbt-paraphrase-view class). So a page offers exactly the options it always did
 * (Literal and Notes only on OT pages, Paraphrase only where one exists; a page adds its own
 * side panes with data-rtb-pane on a dock button, as the Gospel of Judas does), the keyboard
 * shortcuts keep working, and the toolbars stay in step with them.
 *
 * The reader picks a style under "Toolbar style"; ?toolbar=<name> also sets it. Phones get
 * the side drawer only, with no style to pick; a wider screen goes back to the chosen style.
 */
(function () {
    'use strict';

    var STYLES = [
        { id: 'bar', name: 'Reading bar', hint: 'Slim bar at the bottom' },
        { id: 'ribbon', name: 'Top ribbon', hint: 'Every control in view' },
        { id: 'drawer', name: 'Side drawer', hint: 'One button, full panel' },
        { id: 'rail', name: 'Margin rail', hint: 'Compact, at the left' },
    ];
    var DEFAULT_STYLE = 'ribbon';
    var STORE_KEY = 'rbtToolbarStyle';
    var PHONE = window.matchMedia('(max-width: 600px)');
    var PHONE_STYLE = 'drawer';

    function readStyle() {
        var param = new URLSearchParams(location.search).get('toolbar');
        var ids = STYLES.map(function (s) { return s.id; });
        if (param && ids.indexOf(param) >= 0) save(param);
        if (PHONE.matches) return PHONE_STYLE;
        if (param && ids.indexOf(param) >= 0) return param;
        var stored = null;
        try { stored = localStorage.getItem(STORE_KEY); } catch (e) { /* private mode */ }
        return ids.indexOf(stored) >= 0 ? stored : DEFAULT_STYLE;
    }

    function save(style) {
        try { localStorage.setItem(STORE_KEY, style); } catch (e) { /* private mode */ }
    }

    // ---- Small DOM helpers -------------------------------------------------------------

    function el(tag, attrs, children) {
        var node = document.createElement(tag);
        Object.keys(attrs || {}).forEach(function (key) {
            var value = attrs[key];
            if (value === null || value === undefined || value === false) return;
            if (key === 'class') node.className = value;
            else if (key === 'text') node.textContent = value;
            else if (key === 'html') node.innerHTML = value;
            else if (key.slice(0, 2) === 'on') node.addEventListener(key.slice(2), value);
            else node.setAttribute(key, value === true ? '' : value);
        });
        (children || []).forEach(function (child) {
            if (child) node.appendChild(typeof child === 'string' ? document.createTextNode(child) : child);
        });
        return node;
    }

    // Icons drawn here. Images: a round picture, like the images beside the text.
    var DRAWN = {
        'rbt-round-image': '<svg viewBox="0 0 24 24" focusable="false"><defs><clipPath id="rtb-ri"><circle cx="12" cy="12" r="8.6"/></clipPath></defs>' +
            '<circle cx="12" cy="12" r="9.6" fill="none" stroke="currentColor" stroke-width="2"/>' +
            '<g clip-path="url(#rtb-ri)" fill="currentColor"><circle cx="15.4" cy="8.6" r="1.9"/><path d="M2.5 19.5l6-7.2 4 4.6 2.6-2.8 6.4 7.4z"/></g></svg>',
    };

    // A drawn icon's name, a Font Awesome name, or 'he:<letter>' / 'el:<letter>' for a Hebrew or Greek letter drawn in the icon's place
    // (keeps the .fas class, so the toolbars' icon colours and states apply to it).
    function icon(name) {
        if (DRAWN[name]) {
            return el('i', { class: 'fas rtb-svg', 'aria-hidden': 'true', html: DRAWN[name] });
        }
        var glyph = /^(he|el):(.+)$/.exec(name);
        if (glyph) {
            return el('i', { class: 'fas rtb-glyph rtb-glyph--' + glyph[1], lang: glyph[1], 'aria-hidden': 'true', text: glyph[2] });
        }
        return el('i', { class: 'fas ' + name, 'aria-hidden': 'true' });
    }

    // ---- What this page offers ----------------------------------------------------------

    function labelOf(button, fallback) {
        var label = (button && (button.dataset.label || button.getAttribute('aria-label'))) || '';
        label = label.replace(/\s*\([A-Z]\)\s*$/, '').trim();
        return label || fallback;
    }

    function readPage() {
        var dock = document.getElementById('toggleButtonsContainer');
        if (!dock) return null;
        var byId = function (id) { return document.getElementById(id); };
        var toggles = [
            { id: 'h5ToggleButton', fallback: 'Headings', key: 'H', icon: 'fa-heading', group: 'show' },
            { id: 'imageToggleButton', fallback: 'Images', key: 'I', icon: 'rbt-round-image', group: 'show' },
            { id: 'verseRefToggleButton', fallback: 'Verse numbers', key: 'V', icon: 'fa-list-ol', group: 'show' },
            { id: 'parenthesesToggleButton', fallback: 'Original names', key: 'P', icon: 'fa-user', group: 'show', labelled: 'Names' },
            { id: 'literalToggleButton', fallback: 'Literal', key: 'L', icon: 'he:א', group: 'pane', wordForWord: true, labelled: true },
            { id: 'notesToggleButton', fallback: 'Notes', key: 'N', icon: 'fa-sticky-note', group: 'pane', wordForWord: true, labelled: true },
            { id: 'blueToggleButton', fallback: 'Blue words', key: 'B', dot: 'blue', group: 'colour' },
            { id: 'magentaToggleButton', fallback: 'Magenta words', key: 'M', dot: 'magenta', group: 'colour' },
        ].concat(Array.prototype.map.call(dock.querySelectorAll('[data-rtb-pane]'), function (b) {
            // A page's own side panes (Gospel of Judas: Greek, Coptic, Notes, Commentary).
            // data-rtb-wfw: part of the word-for-word view, off in the paraphrase (Study).
            return { id: b.id, fallback: b.dataset.rtbPane, key: b.dataset.rtbKey || '', icon: b.dataset.rtbIcon || 'fa-columns', group: 'pane', labelled: true, wordForWord: b.hasAttribute('data-rtb-wfw') };
        })).filter(function (t) {
            t.button = byId(t.id);
            if (!t.button) return false;
            // A page can relabel a toggle's icon or key (Joseph and Aseneth: the Literal is Greek).
            if (t.button.dataset.rtbIcon) t.icon = t.button.dataset.rtbIcon;
            if (t.button.dataset.rtbKey) t.key = t.button.dataset.rtbKey;
            t.label = t.dot ? t.fallback : labelOf(t.button, t.fallback);
            // Names, Literal and Notes keep their word beside the icon in the ribbon, even when
            // the other labels make way: their icons alone don't say what they do. Names: the
            // page's own short label ("Names"), not the tooltip's "Original names".
            if (t.labelled) t.shortLabel = typeof t.labelled === 'string' ? (labelOf(t.button, t.labelled).replace(/^original\s+/i, '') || t.labelled) : t.label;
            if (t.id === 'parenthesesToggleButton' && /^names$/i.test(t.label)) t.label = 'Original names';
            if (t.id === 'h5ToggleButton' && /^headers$/i.test(t.label)) t.label = 'Headings';
            if (t.id === 'verseRefToggleButton' && /^verse references$/i.test(t.label)) t.label = 'Verse numbers';
            return true;
        });

        var sizes = Array.prototype.map.call(dock.querySelectorAll('.rbt-dock__size-option'), function (b) {
            return { id: b.dataset.fontSize, button: b, label: b.dataset.fontSize.charAt(0).toUpperCase() + b.dataset.fontSize.slice(1) };
        });

        var prev = null, next = null;
        dock.querySelectorAll('a.rbt-dock__chapter').forEach(function (a) {
            if (a.querySelector('.fa-chevron-up')) prev = a;
            if (a.querySelector('.fa-chevron-down')) next = a;
        });

        var seen = {};
        var chapters = [];
        document.querySelectorAll('a.sanctum-chapter-link').forEach(function (a) {
            var href = a.getAttribute('href');
            if (!href || seen[href]) return;
            seen[href] = true;
            chapters.push({ href: href, number: a.textContent.trim(), current: a.pathname === location.pathname });
        });

        var heading = document.querySelector('.rbt-chapter-book');
        var langInput = dock.querySelector('input[name="lang"]');
        var lang = (langInput && langInput.value) || document.documentElement.lang || 'en';
        var langName = lang;
        try { langName = new Intl.DisplayNames([lang], { type: 'language' }).of(lang) || lang; } catch (e) { /* old browser */ }

        return {
            dock: dock,
            title: heading ? heading.textContent.trim() : document.title,
            toggles: toggles,
            sizes: sizes,
            prev: prev ? { href: prev.getAttribute('href'), label: prev.getAttribute('aria-label') } : null,
            next: next ? { href: next.getAttribute('href'), label: next.getAttribute('aria-label') } : null,
            chapters: chapters,
            paraphrase: byId('paraphraseViewToggle'),
            language: byId('languageSelector'),
            interlinear: byId('interlinearLink'),     // NT chapters: the chapter in Greek, word by word
            lang: lang,
            langName: langName.charAt(0).toUpperCase() + langName.slice(1),
        };
    }

    // ---- State, read back from the original controls ------------------------------------

    function isOn(t) {
        if (t.dot) return t.button.classList.contains('active');
        return t.button.getAttribute('aria-pressed') === 'true';
    }

    function inParaphrase() {
        return document.body.classList.contains('rbt-paraphrase-view');
    }

    function currentSize(page) {
        var active = page.sizes.filter(function (s) { return s.button.classList.contains('is-active'); })[0];
        return active ? active.id : 'medium';
    }

    // Every control registers how to refresh itself; one observer calls them all.
    var refreshers = [];
    function refreshAll() {
        refreshers.forEach(function (fn) { fn(); });
        viewTabRefreshers.forEach(function (fn) { fn(); });
    }
    function watch(page) {
        var queued = false;
        var observer = new MutationObserver(function () {
            if (queued) return;
            queued = true;
            requestAnimationFrame(function () { queued = false; refreshAll(); });
        });
        observer.observe(page.dock, { attributes: true, subtree: true, attributeFilter: ['aria-pressed', 'class'] });
        observer.observe(document.body, { attributes: true, attributeFilter: ['class'] });
    }

    // ---- Shared building blocks ---------------------------------------------------------

    function keyHint(key) {
        return el('kbd', { class: 'rtb-key', 'aria-hidden': 'true', text: key });
    }

    // A labelled on/off row (role=switch) for one toggle.
    function switchRow(t) {
        var row = el('button', { type: 'button', class: 'rtb-switch', role: 'switch', 'data-toggle': t.id, title: t.label + ' (' + t.key + ')' }, [
            t.dot ? el('span', { class: 'rtb-dot rtb-dot--' + t.dot, 'aria-hidden': 'true' }) : el('span', { class: 'rtb-switch__icon' }, [icon(t.icon)]),
            el('span', { class: 'rtb-switch__label', text: t.label }),
            keyHint(t.key),
            el('span', { class: 'rtb-switch__track', 'aria-hidden': 'true' }, [el('span', { class: 'rtb-switch__thumb' })]),
        ]);
        row.addEventListener('click', function () { if (!row.disabled) t.button.click(); });
        refreshers.push(function () {
            var on = isOn(t);
            row.setAttribute('aria-checked', on ? 'true' : 'false');
            row.disabled = !!(t.wordForWord && inParaphrase());
        });
        return row;
    }

    // A compact icon (or colour dot) button for one toggle, pressed while on.
    function chip(t, withLabel) {
        var button = el('button', { type: 'button', class: 'rtb-chip' + (t.dot ? ' rtb-chip--dot' : '') + (withLabel && t.shortLabel ? ' rtb-chip--labelled' : ''), 'data-toggle': t.id, title: t.label + ' (' + t.key + ')', 'aria-label': t.label }, [
            t.dot ? el('span', { class: 'rtb-dot rtb-dot--' + t.dot, 'aria-hidden': 'true' }) : icon(t.icon),
            withLabel ? el('span', { class: 'rtb-chip__label', text: t.shortLabel || t.label }) : null,
        ]);
        button.addEventListener('click', function () { if (!button.disabled) t.button.click(); });
        refreshers.push(function () {
            button.setAttribute('aria-pressed', isOn(t) ? 'true' : 'false');
            button.disabled = !!(t.wordForWord && inParaphrase());
        });
        return button;
    }

    // Small / Medium / Large as a segmented control.
    function sizeControl(page) {
        var group = el('div', { class: 'rtb-segment rtb-size', role: 'radiogroup', 'aria-label': 'Text size' });
        page.sizes.forEach(function (s) {
            var option = el('button', {
                type: 'button', role: 'radio', class: 'rtb-segment__option rtb-size__' + s.id, title: s.label + ' text',
                'aria-label': s.label + ' text',
            }, [el('span', { 'aria-hidden': 'true', text: 'A' })]);
            option.addEventListener('click', function () { s.button.click(); });
            group.appendChild(option);
            refreshers.push(function () {
                option.setAttribute('aria-checked', currentSize(page) === s.id ? 'true' : 'false');
            });
        });
        return group;
    }

    // Word-for-word / paraphrase, where the chapter has a published paraphrase.
    function viewControl(page) {
        if (!page.paraphrase) return null;
        var group = el('div', { class: 'rtb-segment rtb-view', role: 'radiogroup', 'aria-label': 'Reading view' });
        [['verses', 'Word for word', 'fa-list-ol'], ['paraphrase', 'Paraphrase', 'fa-book-open']].forEach(function (v) {
            var option = el('button', { type: 'button', role: 'radio', class: 'rtb-segment__option', title: v[1] + ' (R)' }, [
                icon(v[2]), el('span', { text: v[1] }),
            ]);
            option.addEventListener('click', function () {
                if ((v[0] === 'paraphrase') !== inParaphrase()) page.paraphrase.click();
            });
            group.appendChild(option);
            refreshers.push(function () {
                option.setAttribute('aria-checked', (v[0] === 'paraphrase') === inParaphrase() ? 'true' : 'false');
            });
        });
        return group;
    }

    function languageButton(page, compact) {
        if (!page.language) return null;
        var button = el('button', { type: 'button', class: compact ? 'rtb-chip' : 'rtb-row-button', title: 'Language', 'aria-haspopup': 'dialog', 'aria-label': 'Language: ' + page.langName }, [
            icon('fa-language'),
            compact ? null : el('span', { class: 'rtb-row-button__label', text: 'Language' }),
            compact ? null : el('span', { class: 'rtb-row-button__value', text: page.langName }),
        ]);
        button.addEventListener('click', function () { closeAll(); page.language.click(); });
        return button;
    }

    // The chapter's interlinear, a page of its own: an icon, a labelled chip or a full row.
    function interlinearLink(page, className, labelled) {
        if (!page.interlinear) return null;
        var label = labelOf(page.interlinear, 'Interlinear');
        var link = el('a', { class: className, href: page.interlinear.getAttribute('href'), 'aria-label': label, title: label + ': ' + page.title }, [
            icon('el:α'),
            labelled ? el('span', { class: labelled, text: label }) : null,
        ]);
        return link;
    }

    function searchForm(page, placeholder) {
        var input = el('input', { type: 'search', name: 'ref', class: 'rtb-search__input', placeholder: placeholder || 'Go to a passage, e.g. John 3:16', 'aria-label': 'Book, chapter, or verse', autocomplete: 'off', enterkeyhint: 'go', required: true });
        return el('form', { class: 'rtb-search', action: '/search/', method: 'get', role: 'search' }, [
            el('input', { type: 'hidden', name: 'lang', value: page.lang }),
            icon('fa-search'),
            input,
            el('button', { type: 'submit', class: 'rtb-search__go', 'aria-label': 'Go to passage' }, [icon('fa-arrow-right')]),
        ]);
    }

    function chapterGrid(page) {
        if (!page.chapters.length) return null;
        return el('nav', { class: 'rtb-chapters', 'aria-label': 'Chapters' }, page.chapters.map(function (c) {
            return el('a', { href: c.href, class: 'rtb-chapters__link' + (c.current ? ' is-current' : ''), 'aria-current': c.current ? 'page' : null, text: c.number });
        }));
    }

    function stylePicker(current) {
        var group = el('div', { class: 'rtb-styles', role: 'radiogroup', 'aria-label': 'Toolbar style' });
        STYLES.forEach(function (s) {
            var option = el('button', { type: 'button', role: 'radio', class: 'rtb-styles__option rtb-styles__option--' + s.id, 'aria-checked': s.id === current ? 'true' : 'false' }, [
                el('span', { class: 'rtb-styles__preview', 'aria-hidden': 'true' }, [el('span'), el('span'), el('span')]),
                el('span', { class: 'rtb-styles__name', text: s.name }),
                el('span', { class: 'rtb-styles__hint', text: s.hint }),
            ]);
            option.addEventListener('click', function () {
                if (s.id === current) return;
                save(s.id);
                mount(s.id);
            });
            group.appendChild(option);
        });
        return group;
    }

    function section(title, content, extraClass) {
        if (!content || (Array.isArray(content) && !content.filter(Boolean).length)) return null;
        return el('section', { class: 'rtb-section' + (extraClass ? ' ' + extraClass : '') }, [
            el('h3', { class: 'rtb-section__title', text: title }),
        ].concat(Array.isArray(content) ? content : [content]));
    }

    // Every option, labelled, grouped: the body of the sheet, drawer and flyouts.
    function settingsBody(page, style, opts) {
        opts = opts || {};
        var show = page.toggles.filter(function (t) { return t.group === 'show'; });
        var panes = page.toggles.filter(function (t) { return t.group === 'pane'; });
        var colours = page.toggles.filter(function (t) { return t.group === 'colour'; });
        return el('div', { class: 'rtb-settings' }, [
            opts.search ? section('Go to', [searchForm(page)]) : null,
            opts.chapters ? section(page.title.replace(/\s+\d+$/, '') + ' chapters', chapterGrid(page)) : null,
            section('Reading view', [viewControl(page), interlinearLink(page, 'rtb-row-button rtb-row-link', 'rtb-row-button__label')]),
            section('Text size', sizeControl(page)),
            section('Show', show.map(switchRow)),
            panes.length ? section('Beside the text', panes.map(switchRow)) : null,
            section('Highlighting', colours.map(switchRow)),
            page.language ? section('Language', languageButton(page)) : null,
            PHONE.matches ? null : section('Toolbar style', stylePicker(style)),
            opts.shortcuts ? section('Keyboard', shortcutList(page)) : null,
        ]);
    }

    function shortcutList(page) {
        var rows = page.toggles.map(function (t) { return [t.key, t.label]; });
        if (page.paraphrase) rows.push(['R', 'Word for word / paraphrase']);
        rows.push(['/', 'Go to a passage'], ['Esc', 'Close']);
        return el('dl', { class: 'rtb-shortcuts' }, rows.reduce(function (out, r) {
            out.push(el('dt', {}, [keyHint(r[0])]), el('dd', { text: r[1] }));
            return out;
        }, []));
    }

    // ---- Popovers (sheet, drawer, flyouts): one open at a time ----------------------------

    var openPanel = null;
    function closeAll(restoreFocus) {
        if (!openPanel) return;
        var p = openPanel;
        openPanel = null;
        p.panel.classList.remove('is-open');
        p.panel.setAttribute('aria-hidden', 'true');
        if (p.trigger) p.trigger.setAttribute('aria-expanded', 'false');
        document.documentElement.classList.remove('rtb-panel-open');
        if (restoreFocus && p.trigger) p.trigger.focus();
    }
    function togglePanel(panel, trigger, focusSelector) {
        if (openPanel && openPanel.panel === panel) { closeAll(true); return; }
        closeAll(false);
        openPanel = { panel: panel, trigger: trigger };
        panel.classList.add('is-open');
        panel.setAttribute('aria-hidden', 'false');
        if (trigger) trigger.setAttribute('aria-expanded', 'true');
        if (panel.classList.contains('rtb-modal')) document.documentElement.classList.add('rtb-panel-open');
        var focus = focusSelector && panel.querySelector(focusSelector);
        (focus || panel).focus({ preventScroll: true });
    }
    document.addEventListener('click', function (event) {
        if (!openPanel) return;
        // The path as it was when tapped: a control that redraws itself (the "go to" picker's
        // grid) has left the page by now, but it was still inside the panel.
        var path = event.composedPath ? event.composedPath() : [event.target];
        if (path.indexOf(openPanel.panel) >= 0) return;
        if (openPanel.trigger && openPanel.trigger.contains(event.target)) return;
        // The language modal opens from inside a panel; leave it be.
        if (event.target.closest && event.target.closest('#languageModal')) return;
        closeAll(false);
    });

    function panel(className, labelText, children) {
        return el('div', { class: 'rtb-panel ' + className, role: 'dialog', 'aria-label': labelText, 'aria-hidden': 'true', tabindex: '-1' }, children);
    }

    function closeButton() {
        return el('button', { type: 'button', class: 'rtb-close', 'aria-label': 'Close', onclick: function () { closeAll(true); } }, [icon('fa-times')]);
    }

    // ---- The four toolbars ------------------------------------------------------------

    var BUILDERS = {};

    // Reading bar: ‹  Romans 16 ▾  🔍  Aa  ›  at the bottom; hides while reading down.
    BUILDERS.bar = function (page, root) {
        var chapterSheet = panel('rtb-sheet rtb-sheet--chapters', 'Chapters and search', [
            el('div', { class: 'rtb-sheet__head' }, [el('h2', { text: page.title }), closeButton()]),
            el('div', { class: 'rtb-settings' }, [
                section('Go to', [searchForm(page)]),
                section(page.title.replace(/\s+\d+$/, '') + ' chapters', chapterGrid(page)),
            ]),
        ]);
        var optionsSheet = panel('rtb-sheet rtb-sheet--options', 'Reading options', [
            el('div', { class: 'rtb-sheet__head' }, [el('h2', { text: 'Reading options' }), closeButton()]),
            settingsBody(page, 'bar'),
        ]);
        var titleButton = el('button', { type: 'button', class: 'rtb-bar__title', 'aria-expanded': 'false', 'aria-haspopup': 'dialog', title: 'Chapters and search (/)' }, [
            el('span', { text: page.title }), icon('fa-chevron-up'),
        ]);
        var optionsButton = el('button', { type: 'button', class: 'rtb-bar__button rtb-bar__aa', 'aria-expanded': 'false', 'aria-haspopup': 'dialog', 'aria-label': 'Reading options', title: 'Reading options' }, [
            el('span', { 'aria-hidden': 'true', html: 'A<small>a</small>' }),
        ]);
        titleButton.addEventListener('click', function () { togglePanel(chapterSheet, titleButton, '.rtb-search__input'); });
        optionsButton.addEventListener('click', function () { togglePanel(optionsSheet, optionsButton); });
        var bar = el('div', { class: 'rtb-bar', role: 'toolbar', 'aria-label': 'Reader' }, [
            navLink(page.prev, 'fa-chevron-left', 'rtb-bar__button'),
            titleButton,
            interlinearLink(page, 'rtb-bar__button'),
            optionsButton,
            navLink(page.next, 'fa-chevron-right', 'rtb-bar__button'),
        ]);
        root.append(chapterSheet, optionsSheet, bar);

        // Tuck the bar away while scrolling down through the text; bring it back on any
        // scroll up, near the end of the page, or when a panel is open.
        var lastY = window.scrollY;
        var ticking = false;
        function onScroll() {
            if (ticking) return;
            ticking = true;
            requestAnimationFrame(function () {
                ticking = false;
                var y = window.scrollY;
                var nearEnd = y + window.innerHeight > document.documentElement.scrollHeight - 160;
                var hide = y > lastY + 4 && y > 240 && !nearEnd && !openPanel;
                if (y < lastY - 4 || nearEnd || hide) bar.classList.toggle('is-tucked', hide);
                lastY = y;
            });
        }
        window.addEventListener('scroll', onScroll, { passive: true });
        return {
            search: function () { togglePanel(chapterSheet, titleButton, '.rtb-search__input'); },
            destroy: function () { window.removeEventListener('scroll', onScroll); },
        };
    };

    // Top ribbon: everything in one row above the text (scrolls sideways on phones).
    BUILDERS.ribbon = function (page, root) {
        var show = page.toggles.filter(function (t) { return t.group !== 'colour'; });
        var colours = page.toggles.filter(function (t) { return t.group === 'colour'; });
        var morePanel = panel('rtb-flyout rtb-flyout--ribbon', 'More options', [
            el('div', { class: 'rtb-settings' }, [
                section('Go to', [searchForm(page)], 'rtb-more-search'),
                section('Chapters', chapterGrid(page)),
                section('Toolbar style', stylePicker('ribbon')),
                section('Keyboard', shortcutList(page)),
            ]),
        ]);
        var moreButton = el('button', { type: 'button', class: 'rtb-chip', 'aria-label': 'More options', title: 'Chapters, toolbar style and shortcuts', 'aria-expanded': 'false', 'aria-haspopup': 'dialog' }, [icon('fa-ellipsis-h')]);
        moreButton.addEventListener('click', function () { togglePanel(morePanel, moreButton); });
        var SEARCH_HINT = 'Go to… John 3:16';
        var search = searchForm(page, SEARCH_HINT);
        // The chapter's title opens the verse page's "go to" picker (components/bible_jump.html,
        // waiting hidden in the page): a book, then a chapter, then a verse, or a typed reference.
        // Its panel can't stay inside the ribbon (the ribbon scrolls sideways and its backdrop
        // blur would clip it), so it hangs under the ribbon instead.
        var jump = document.getElementById('bibleJump');
        var jumpHome = jump && jump.parentNode;
        var jumpPanel = jump && jump.querySelector('.bj-panel');
        var jumpDrop = jumpPanel ? el('div', { class: 'bj bj--drop' }, [jumpPanel]) : null;
        var title = jump ? jump : el('span', { class: 'rtb-ribbon__title', text: page.title });
        if (jump) {
            jump.classList.add('rtb-ribbon__title', 'rtb-ribbon__jump');
            var jumpToggle = jump.querySelector('.bj-toggle');
            jumpToggle.addEventListener('click', function () {
                closeAll();
                var top = jumpDrop.getBoundingClientRect().top;
                jumpPanel.style.maxHeight = Math.max(240, window.innerHeight - top - 24) + 'px';
            });
        }
        var ribbon = el('div', { class: 'rtb-ribbon', role: 'toolbar', 'aria-label': 'Reader' }, [
            el('div', { class: 'rtb-ribbon__group rtb-ribbon__nav' }, [
                navLink(page.prev, 'fa-chevron-left', 'rtb-chip'),
                title,
                navLink(page.next, 'fa-chevron-right', 'rtb-chip'),
            ]),
            el('div', { class: 'rtb-ribbon__group rtb-ribbon__search' }, [search]),
            el('div', { class: 'rtb-ribbon__group', role: 'group', 'aria-label': 'Show' }, show.map(function (t) { return chip(t, true); })),
            page.interlinear ? el('div', { class: 'rtb-ribbon__group' }, [interlinearLink(page, 'rtb-chip rtb-chip--labelled', 'rtb-chip__label')]) : null,
            el('div', { class: 'rtb-ribbon__group', role: 'group', 'aria-label': 'Highlighting' }, colours.map(function (t) { return chip(t, false); })),
            el('div', { class: 'rtb-ribbon__group' }, [sizeControl(page)]),
            page.paraphrase ? el('div', { class: 'rtb-ribbon__group' }, [viewControl(page)]) : null,
            el('div', { class: 'rtb-ribbon__group' }, [languageButton(page, true), moreButton]),
        ]);
        var inner = el('div', { class: 'rtb-ribbon-inner' }, [ribbon, morePanel, jumpDrop]);
        var wrap = el('div', { class: 'rtb-ribbon-wrap' }, [inner]);
        var host = document.querySelector('.rbt-chapter-page');
        if (host) host.insertBefore(wrap, host.firstChild); else root.appendChild(wrap);

        // Pin it under the site's header once its place scrolls past. (position: sticky
        // doesn't hold here: a theme wrapper further up clips overflow.) The wrap keeps
        // its height so the text doesn't jump.
        var header = document.querySelector('.sanctum-nav, .rbt-sanctum-nav, header.site-header');
        function headerOffset() {
            if (!header) return 0;
            var cs = getComputedStyle(header);
            return (cs.position === 'fixed' || cs.position === 'sticky') ? Math.max(0, header.getBoundingClientRect().bottom) : 0;
        }
        var ticking = false;
        function place() {
            ticking = false;
            var top = headerOffset();
            var r = wrap.getBoundingClientRect();
            wrap.style.height = inner.offsetHeight + 'px';
            var pin = r.top < top;
            inner.classList.toggle('is-pinned', pin);
            inner.style.top = pin ? top + 'px' : '';
            inner.style.left = pin ? r.left + 'px' : '';
            inner.style.width = pin ? r.width + 'px' : '';
        }
        function onScroll() { if (!ticking) { ticking = true; requestAnimationFrame(place); } }
        window.addEventListener('scroll', onScroll, { passive: true });
        window.addEventListener('resize', onScroll);

        // Fit the row to its own width (the text column, not the window): labels while they
        // fit, then icons only, then tighter still; on a phone it may still scroll sideways.
        // Last resort (a page with many panes on a phone): icons alone, even on labelled chips.
        var FIT = ['rtb-fit-icons', 'rtb-fit-tight', 'rtb-fit-wrap', 'rtb-fit-bare'];
        function fit() {
            FIT.forEach(function (c) { ribbon.classList.remove(c); });
            for (var i = 0; i < FIT.length && ribbon.scrollWidth > ribbon.clientWidth + 1; i++) {
                ribbon.classList.add(FIT[i]);
            }
            // A squeezed search box drops "Go to…" rather than cutting the example off.
            var input = search.querySelector('.rtb-search__input');
            if (input) {
                input.placeholder = SEARCH_HINT;
                var cs = getComputedStyle(input);
                var ctx = (fit.canvas || (fit.canvas = document.createElement('canvas'))).getContext('2d');
                ctx.font = cs.fontStyle + ' ' + cs.fontWeight + ' ' + cs.fontSize + ' ' + cs.fontFamily;
                var room = input.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
                if (ctx.measureText(SEARCH_HINT).width > room) input.placeholder = SEARCH_HINT.replace(/^Go to…\s*/, '');
            }
            wrap.style.height = inner.offsetHeight + 'px';
        }
        var resizeObserver = window.ResizeObserver ? new ResizeObserver(function () { requestAnimationFrame(fit); }) : null;
        if (resizeObserver) resizeObserver.observe(wrap);
        else window.addEventListener('resize', fit);
        if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
        fit();
        place();
        return {
            search: function () {
                // On phones the row's search is tucked into "More"; the title's picker stands in.
                if (search.offsetParent) search.querySelector('.rtb-search__input').focus();
                else if (jump) jump.querySelector('.bj-toggle').click();
                else togglePanel(morePanel, moreButton, '.rtb-search__input');
            },
            destroy: function () {
                if (jump) {     // back to its hiding place, for another toolbar style
                    if (jumpPanel.hidden === false) jump.querySelector('.bj-toggle').click();
                    jump.classList.remove('rtb-ribbon__title', 'rtb-ribbon__jump');
                    jump.appendChild(jumpPanel);
                    jumpHome.appendChild(jump);
                }
                if (resizeObserver) resizeObserver.disconnect();
                window.removeEventListener('resize', fit);
                window.removeEventListener('scroll', onScroll);
                window.removeEventListener('resize', onScroll);
                wrap.remove();
            },
        };
    };

    // Side drawer: one "Aa" button bottom-right opens a full, labelled panel; chapter
    // arrows sit at the edges of the screen.
    BUILDERS.drawer = function (page, root) {
        // The title opens the verse page's "go to" picker (components/bible_jump.html, waiting
        // hidden in the page), its panel laid out in the drawer under the title.
        var jump = document.getElementById('bibleJump');
        var jumpHome = jump && jump.parentNode;
        var jumpPanel = jump && jump.querySelector('.bj-panel');
        var heading = el('h2', jump ? {} : { text: page.title }, jump ? [jump] : []);
        if (jump) {
            jump.classList.add('rtb-drawer__jump');
            jumpPanel.style.maxHeight = '';     // the ribbon sizes it to the window; here the drawer scrolls
        }
        var drawer = panel('rtb-drawer rtb-modal', 'Reading options', [
            el('div', { class: 'rtb-sheet__head' }, [heading, closeButton()]),
            jumpPanel ? el('div', { class: 'bj bj--inline' }, [jumpPanel]) : null,
            settingsBody(page, 'drawer', { search: true, chapters: true, shortcuts: !PHONE.matches }),
        ]);
        var scrim = el('div', { class: 'rtb-scrim', 'aria-hidden': 'true' });
        var openButton = el('button', { type: 'button', class: 'rtb-fab', 'aria-expanded': 'false', 'aria-haspopup': 'dialog', title: 'Reading options' }, [
            el('span', { class: 'rtb-fab__aa', 'aria-hidden': 'true', html: 'A<small>a</small>' }),
            el('span', { class: 'rtb-fab__label', text: 'Reading options' }),
        ]);
        openButton.addEventListener('click', function () { togglePanel(drawer, openButton); });
        root.append(
            scrim, drawer, openButton,
            navLink(page.prev, 'fa-chevron-left', 'rtb-edge rtb-edge--prev'),
            navLink(page.next, 'fa-chevron-right', 'rtb-edge rtb-edge--next')
        );
        return {
            search: function () { if (!openPanel) togglePanel(drawer, openButton, '.rtb-search__input'); else drawer.querySelector('.rtb-search__input').focus(); },
            destroy: function () {
                if (jump) {     // back to its hiding place, for another toolbar style
                    if (jumpPanel.hidden === false) jump.querySelector('.bj-toggle').click();
                    jump.classList.remove('rtb-drawer__jump');
                    jump.appendChild(jumpPanel);
                    jumpHome.appendChild(jump);
                }
            },
        };
    };

    // Margin rail: a slim column of tools; each group opens a labelled flyout.
    BUILDERS.rail = function (page, root) {
        var show = page.toggles.filter(function (t) { return t.group === 'show' || t.group === 'pane'; });
        var colours = page.toggles.filter(function (t) { return t.group === 'colour'; });
        var tools = [];
        function flyoutTool(iconName, label, title, content, focusSel) {
            var fly = panel('rtb-flyout rtb-flyout--rail', label, [el('h3', { class: 'rtb-flyout__title', text: label })].concat(content));
            var button = el('button', { type: 'button', class: 'rtb-rail__tool', 'aria-label': label, 'aria-expanded': 'false', 'aria-haspopup': 'dialog', 'data-tip': title }, [
                typeof iconName === 'string' ? icon(iconName) : iconName,
            ]);
            button.addEventListener('click', function () {
                togglePanel(fly, button, focusSel);
                var r = button.getBoundingClientRect();
                if (window.matchMedia('(max-width: 700px)').matches) {
                    fly.style.left = ''; fly.style.top = '';
                } else {
                    fly.style.left = (r.right + 10) + 'px';
                    fly.style.top = Math.max(12, Math.min(r.top - 8, window.innerHeight - fly.offsetHeight - 12)) + 'px';
                }
            });
            root.appendChild(fly);
            return button;
        }
        var searchTool = flyoutTool('fa-search', 'Go to', 'Go to a passage (/)', [searchForm(page), chapterGrid(page)], '.rtb-search__input');
        tools.push(
            navLink(page.prev, 'fa-chevron-up', 'rtb-rail__tool', 'Previous chapter'),
            searchTool,
            el('span', { class: 'rtb-rail__rule', 'aria-hidden': 'true' }),
            flyoutTool('fa-eye', 'Show', 'Headings, images, verse numbers…', show.map(switchRow).concat(
                [el('h3', { class: 'rtb-flyout__title', text: 'Highlighting' })], colours.map(switchRow))),
            flyoutTool(el('span', { class: 'rtb-rail__aa', 'aria-hidden': 'true', html: 'A<small>a</small>' }), 'Text size', 'Text size', [sizeControl(page)])
        );
        colours.forEach(function (t) {
            var c = chip(t, false);
            c.className = 'rtb-rail__tool rtb-rail__dot';
            c.setAttribute('data-tip', t.label + ' (' + t.key + ')');
            c.removeAttribute('title');
            tools.push(c);
        });
        if (page.paraphrase) {
            var view = el('button', { type: 'button', class: 'rtb-rail__tool', 'aria-label': 'Paraphrase' }, [icon('fa-book-open')]);
            view.addEventListener('click', function () { page.paraphrase.click(); });
            refreshers.push(function () {
                var on = inParaphrase();
                view.setAttribute('aria-pressed', on ? 'true' : 'false');
                view.setAttribute('data-tip', (on ? 'Reading the paraphrase: read word for word' : 'Read the paraphrase') + ' (R)');
            });
            tools.push(view);
        }
        if (page.interlinear) {
            var greek = interlinearLink(page, 'rtb-rail__tool');
            greek.setAttribute('data-tip', greek.title);
            greek.removeAttribute('title');
            tools.push(greek);
        }
        tools.push(el('span', { class: 'rtb-rail__rule', 'aria-hidden': 'true' }));
        if (page.language) {
            var lang = languageButton(page, true);
            lang.className = 'rtb-rail__tool';
            lang.setAttribute('data-tip', 'Language: ' + page.langName);
            lang.removeAttribute('title');
            tools.push(lang);
        }
        tools.push(
            flyoutTool('fa-sliders-h', 'Toolbar style', 'Toolbar style and shortcuts', [stylePicker('rail'), shortcutList(page)]),
            navLink(page.next, 'fa-chevron-down', 'rtb-rail__tool', 'Next chapter')
        );
        root.appendChild(el('nav', { class: 'rtb-rail', 'aria-label': 'Reader' }, tools));
        return {
            search: function () { searchTool.click(); },
            destroy: function () {},
        };
    };

    function navLink(target, iconName, className, tip) {
        if (!target) return el('span', { class: className + ' is-empty', 'aria-hidden': 'true' });
        var link = el('a', { href: target.href, class: className, 'aria-label': target.label }, [icon(iconName)]);
        if (tip) link.setAttribute('data-tip', target.label || tip);
        else link.title = target.label;
        return link;
    }

    // ---- Mounting --------------------------------------------------------------------

    var page = null;
    var active = null;

    function mount(style) {
        closeAll(false);
        if (active) {
            active.api.destroy();
            active.root.remove();
        }
        refreshers = [];
        var root = el('div', { class: 'rtb rtb--' + style, 'data-toolbar': style });
        document.body.appendChild(root);
        document.documentElement.setAttribute('data-reader-toolbar', style);
        var api = BUILDERS[style](page, root);
        active = { style: style, root: root, api: api };
        refreshAll();
    }

    // Above the text, whatever the toolbar style: which version the reader is reading, and
    // the other one a click away. Only where the chapter has a paraphrase.
    function viewTabs(page) {
        if (!page.paraphrase) return;
        var verses = document.querySelector('[data-reader-verses]') || document.getElementById('paraphrase-area');
        if (!verses || !verses.parentNode) return;
        var tabs = el('div', { class: 'rtb-viewtabs', role: 'tablist', 'aria-label': 'Reading view' });
        [['verses', 'Word for word', 'The translation verse by verse'], ['paraphrase', 'Paraphrase', 'The same chapter as flowing prose']].forEach(function (v) {
            var tab = el('button', { type: 'button', role: 'tab', class: 'rtb-viewtabs__tab', title: v[2] + ' (R)' }, [
                el('span', { class: 'rtb-viewtabs__name', text: v[1] }),
            ]);
            tab.addEventListener('click', function () {
                if ((v[0] === 'paraphrase') !== inParaphrase()) page.paraphrase.click();
            });
            tabs.appendChild(tab);
            viewTabRefreshers.push(function () {
                var on = (v[0] === 'paraphrase') === inParaphrase();
                tab.setAttribute('aria-selected', on ? 'true' : 'false');
                tab.tabIndex = on ? 0 : -1;
            });
        });
        tabs.appendChild(el('kbd', { class: 'rtb-key rtb-viewtabs__key', title: 'Press R to switch', text: 'R' }));
        verses.parentNode.insertBefore(el('div', { class: 'rtb-viewtabs-wrap' }, [tabs]), verses);
    }
    var viewTabRefreshers = [];

    // ---- Paraphrase paragraphs (reader-paraphrase.css): indented per verse, or flowing ---
    // Indented is the default; ?pp-layout=flow (remembered) runs a section's verses on.
    var PP_LAYOUTS = [['indent', 'Indented, verse by verse'], ['flow', 'Flowing paragraphs']];
    var ppLayout = (function () {
        var ids = PP_LAYOUTS.map(function (o) { return o[0]; });
        var fromUrl = new URLSearchParams(location.search).get('pp-layout');
        var saved = null;
        try {
            if (fromUrl && ids.indexOf(fromUrl) >= 0) localStorage.setItem('rbtPpLayout', fromUrl);
            saved = localStorage.getItem('rbtPpLayout');
        } catch (e) { /* private mode */ }
        return ids.indexOf(saved) >= 0 ? saved : 'indent';
    })();
    document.documentElement.setAttribute('data-pp-layout', ppLayout);

    function start() {
        page = readPage();
        if (!page) return;
        document.documentElement.classList.add('rbt-tb');
        viewTabs(page);
        watch(page);
        mount(readStyle());
        // Turning a tablet or resizing across the phone width: the phone's drawer, or back.
        var onWidth = function () { var s = readStyle(); if (!active || s !== active.style || s === PHONE_STYLE) mount(s); };
        if (PHONE.addEventListener) PHONE.addEventListener('change', onWidth);
        else if (PHONE.addListener) PHONE.addListener(onWidth);

        // Keys: '/' opens this toolbar's search (instead of the hidden rail's), Esc closes.
        // Capture phase on window, so reader-dock.js's document listener never sees '/'.
        window.addEventListener('keydown', function (event) {
            var t = event.target;
            var typing = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable);
            if (event.key === 'Escape' && openPanel) {
                event.stopPropagation();
                closeAll(true);
            } else if (event.key === '/' && !typing && !event.metaKey && !event.ctrlKey && !event.altKey) {
                event.preventDefault();
                event.stopPropagation();
                active.api.search();
            }
        }, true);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
