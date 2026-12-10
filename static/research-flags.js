/*
 * Research flags in the verse editors (OT editor and NT verse edit page).
 *
 * Mount: <div id="researchFlags" data-testament="ot|nt" data-book data-chapter data-verse
 *   data-api-list data-api-save data-api-delete data-list-url data-button-host="<selector>">.
 *
 * - A "Research" button (in data-button-host) opens a side panel listing this verse's flags,
 *   with a form to flag the whole verse or one word.
 * - Every word gets a small flag button: OT word cards (.ote-card), NT interlinear cells
 *   (.greek_interlinear td.interlinear). A word with an open flag shows its flag filled.
 * - Flags are kept in search.models.ResearchFlag through translate/research.py.
 */
(function () {
    'use strict';

    var root = document.getElementById('researchFlags');
    if (!root) return;
    var d = root.dataset;
    var csrf = (document.querySelector('[name=csrfmiddlewaretoken]') || {}).value || '';
    var flags = [];
    var notReady = null;

    function esc(s) { var x = document.createElement('div'); x.textContent = s == null ? '' : String(s); return x.innerHTML; }
    // Escaped text with its web addresses made into links (a flag's question can cite our research).
    function linked(s) { return esc(s).replace(/https?:\/\/[^\s<"']+[^\s<"'.,;:)!?]/g, function (u) { return '<a href="' + u + '" target="_blank" rel="noopener">' + u + '</a>'; }); }

    // ---- Words on the page ----------------------------------------------------------------

    // "H1961=הָיָה=to be", "G746", "1254a" → "1961", "746", "1254a"
    function cleanStrongs(s) { return (String(s || '').match(/\d+[a-zA-Z]?/) || [''])[0]; }

    function readWords() {
        if (d.testament === 'ot') {
            return Array.prototype.map.call(document.querySelectorAll('.ote-card'), function (card, i) {
                var num = card.querySelector('.ote-card__num');
                var gloss = card.querySelector('.ote-gloss');
                return {
                    el: card,
                    host: card.querySelector('.ote-card__tools') || card.querySelector('.ote-card__head'),
                    position: parseInt(num && num.textContent, 10) || i + 1,
                    text: card.dataset.niqqud || card.dataset.consonantal || '',
                    gloss: gloss ? gloss.textContent.trim() : '',
                    strongs: cleanStrongs(card.dataset.strongs),
                };
            });
        }
        return Array.prototype.map.call(document.querySelectorAll('.greek_interlinear td.interlinear'), function (td, i) {
            var greek = td.querySelector('.greek');
            var eng = td.querySelector('.eng');
            return {
                el: td,
                host: td,
                position: i + 1,
                text: greek ? greek.textContent.trim() : '',
                gloss: eng ? eng.textContent.trim() : '',
                strongs: cleanStrongs(eng && eng.dataset.strongs),
            };
        });
    }
    var words = readWords();

    words.forEach(function (w) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'rsx-wordflag';
        b.title = 'Flag this word for research';
        b.setAttribute('aria-label', 'Flag ' + (w.text || 'this word') + ' for research');
        b.innerHTML = '<i class="fas fa-flag" aria-hidden="true"></i>';
        b.addEventListener('click', function (e) {
            e.preventDefault();
            e.stopPropagation();
            open(w);
        });
        w.host.insertBefore(b, w.host.firstChild);
        w.button = b;
    });

    // ---- Toolbar button --------------------------------------------------------------------

    var host = d.buttonHost ? document.querySelector(d.buttonHost) : null;
    var toolBtn = document.createElement('button');
    toolBtn.type = 'button';
    toolBtn.className = 'rsx-toolbtn ' + (d.buttonClass || '');
    toolBtn.title = 'Unresolved words and questions on this verse';
    toolBtn.innerHTML = '<i class="fas fa-flag" aria-hidden="true"></i> Research <span class="rsx-badge" hidden></span>';
    toolBtn.addEventListener('click', function () { open(null); });
    (host || root).insertBefore(toolBtn, host ? host.firstChild : null);

    // ---- Panel -------------------------------------------------------------------------------

    var panel = document.createElement('aside');
    panel.className = 'rsx-panel';
    panel.hidden = true;
    panel.setAttribute('aria-label', 'Research flags');
    panel.innerHTML =
        '<header class="rsx-panel__head"><strong>Research · ' + esc(d.book + ' ' + d.chapter + ':' + d.verse) + '</strong>' +
        '<a class="rsx-panel__all" href="' + esc(d.listUrl) + '" target="_blank" rel="noopener">All flags</a>' +
        '<button type="button" class="rsx-x" aria-label="Close">×</button></header>' +
        '<div class="rsx-alert" hidden></div>' +
        '<form class="rsx-form">' +
          '<label class="rsx-label" for="rsxTarget">Flag</label>' +
          '<select id="rsxTarget" class="rsx-target"></select>' +
          '<label class="rsx-label" for="rsxQuestion">What is unresolved?</label>' +
          '<textarea id="rsxQuestion" class="rsx-question" rows="4" placeholder="e.g. Is this a participle or a noun here? Check Gesenius §116 and the LXX."></textarea>' +
          '<div class="rsx-row"><label class="rsx-check"><input type="checkbox" class="rsx-public" checked> List publicly</label>' +
          '<button type="submit" class="rsx-btn rsx-btn--ok">Add flag</button></div>' +
        '</form>' +
        '<div class="rsx-list" aria-live="polite"></div>';
    document.body.appendChild(panel);

    var target = panel.querySelector('.rsx-target');
    var question = panel.querySelector('.rsx-question');
    var publicBox = panel.querySelector('.rsx-public');
    var listEl = panel.querySelector('.rsx-list');
    var alertEl = panel.querySelector('.rsx-alert');

    target.innerHTML = '<option value="">The whole verse</option>' + words.map(function (w, i) {
        return '<option value="' + i + '">Word ' + w.position + ': ' + esc(w.text) + (w.gloss ? ' — ' + esc(w.gloss) : '') + '</option>';
    }).join('');

    panel.querySelector('.rsx-x').addEventListener('click', close);
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && !panel.hidden) close();
    });

    function open(word) {
        panel.hidden = false;
        target.value = word ? String(words.indexOf(word)) : '';
        render();
        question.focus();
    }
    function close() { panel.hidden = true; }

    function say(msg) {
        alertEl.textContent = msg || '';
        alertEl.hidden = !msg;
    }

    // ---- Server -------------------------------------------------------------------------------

    function request(url, body) {
        var opts = { credentials: 'same-origin', headers: { 'X-CSRFToken': csrf } };
        if (body) {
            opts.method = 'POST';
            opts.headers['Content-Type'] = 'application/json';
            opts.body = JSON.stringify(body);
        }
        return fetch(url, opts).then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (j) {
                if (!r.ok) {
                    if (j.not_ready) notReady = j.error;
                    throw new Error(j.error || ('HTTP ' + r.status));
                }
                return j;
            });
        });
    }

    function load() {
        var q = '?book=' + encodeURIComponent(d.book) + '&chapter=' + encodeURIComponent(d.chapter) + '&verse=' + encodeURIComponent(d.verse);
        return request(d.apiList + q).then(function (j) {
            flags = j.flags || [];
            paint();
        }).catch(function (err) {
            say(err.message);
            paint();
        });
    }

    // ---- Drawing ------------------------------------------------------------------------------

    function paint() {
        var open = flags.filter(function (f) { return f.status === 'open'; });
        var badge = toolBtn.querySelector('.rsx-badge');
        badge.textContent = open.length;
        badge.hidden = !open.length;
        toolBtn.classList.toggle('rsx-toolbtn--on', open.length > 0);
        words.forEach(function (w) {
            var mine = open.filter(function (f) { return f.word_position === w.position; });
            w.button.classList.toggle('rsx-wordflag--on', mine.length > 0);
            w.button.title = mine.length ? 'Open question: ' + mine.map(function (f) { return f.question; }).join(' · ') : 'Flag this word for research';
        });
        if (!panel.hidden) render();
    }

    function render() {
        if (notReady) say(notReady);
        if (!flags.length) {
            listEl.innerHTML = '<p class="rsx-empty">Nothing flagged on this verse.</p>';
            return;
        }
        listEl.innerHTML = '';
        flags.forEach(function (f) {
            var item = document.createElement('article');
            item.className = 'rsx-item rsx-item--' + f.status;
            item.dataset.id = f.id;
            var what = f.word_text || f.word_gloss
                ? '<span class="rsx-item__word" lang="' + (d.testament === 'ot' ? 'he' : 'grc') + '">' + esc(f.word_text) + '</span>' +
                  '<span class="rsx-item__gloss">' + esc(f.word_gloss) + (f.word_position ? ' · word ' + f.word_position : '') + '</span>'
                : '<span class="rsx-item__gloss"><em>The whole verse</em></span>';
            item.innerHTML =
                '<div class="rsx-item__head">' + what +
                  '<span class="rsx-pill rsx-pill--' + f.status + '">' + f.status + '</span>' +
                  (f.is_public ? '' : '<span class="rsx-pill">private</span>') + '</div>' +
                '<div class="rsx-item__q">' + linked(f.question) + '</div>' +
                (f.resolution ? '<div class="rsx-item__r">' + esc(f.resolution) + '</div>' : '') +
                '<div class="rsx-item__meta">' + esc(f.created_by || '') + (f.created_at ? ' · ' + new Date(f.created_at).toLocaleDateString() : '') + '</div>' +
                '<div class="rsx-row">' +
                  (f.status === 'open'
                    ? '<button type="button" class="rsx-btn rsx-btn--ok" data-act="resolve">Resolve…</button>'
                    : '<button type="button" class="rsx-btn" data-act="reopen">Reopen</button>') +
                  '<button type="button" class="rsx-btn" data-act="edit">Edit</button>' +
                  '<button type="button" class="rsx-btn rsx-btn--del" data-act="delete">Delete</button></div>' +
                '<form class="rsx-edit" hidden>' +
                  '<label class="rsx-label">What is unresolved?</label><textarea name="question" rows="3">' + esc(f.question) + '</textarea>' +
                  '<label class="rsx-label">Resolution</label><textarea name="resolution" rows="2" placeholder="How it was settled (optional)">' + esc(f.resolution) + '</textarea>' +
                  '<div class="rsx-row"><label class="rsx-check"><input type="checkbox" name="is_public"' + (f.is_public ? ' checked' : '') + '> List publicly</label>' +
                  '<button type="submit" class="rsx-btn rsx-btn--ok">Save</button><button type="button" class="rsx-btn" data-act="cancel">Cancel</button></div>' +
                '</form>';
            listEl.appendChild(item);
        });
    }

    function upsert(flag) {
        var found = false;
        flags = flags.map(function (f) { if (f.id === flag.id) { found = true; return flag; } return f; });
        if (!found) flags.unshift(flag);
        paint();
        render();
    }

    // ---- Actions ------------------------------------------------------------------------------

    panel.querySelector('.rsx-form').addEventListener('submit', function (e) {
        e.preventDefault();
        var text = question.value.trim();
        if (!text) { question.focus(); return; }
        var w = target.value === '' ? null : words[Number(target.value)];
        var body = {
            testament: d.testament, book: d.book, chapter: Number(d.chapter), verse: Number(d.verse),
            question: text, is_public: publicBox.checked,
        };
        if (w) {
            body.word_position = w.position;
            body.word_text = w.text;
            body.word_gloss = w.gloss;
            body.strongs = w.strongs;
        }
        say('');
        request(d.apiSave, body).then(function (j) {
            question.value = '';
            upsert(j.flag);
        }).catch(function (err) { say(err.message); });
    });

    listEl.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-act]');
        if (!btn) return;
        var item = btn.closest('.rsx-item');
        var id = Number(item.dataset.id);
        var form = item.querySelector('.rsx-edit');
        var act = btn.dataset.act;
        if (act === 'edit' || act === 'resolve') {
            form.hidden = false;
            form.dataset.resolve = act === 'resolve' ? '1' : '';
            form.querySelector('[type=submit]').textContent = act === 'resolve' ? 'Mark resolved' : 'Save';
            form.querySelector(act === 'resolve' ? '[name=resolution]' : '[name=question]').focus();
        } else if (act === 'cancel') {
            form.hidden = true;
        } else if (act === 'reopen') {
            request(d.apiSave, { id: id, status: 'open' }).then(function (j) { upsert(j.flag); }).catch(function (err) { say(err.message); });
        } else if (act === 'delete') {
            if (!window.confirm('Delete this flag for good?')) return;
            request(d.apiDelete, { id: id }).then(function () {
                flags = flags.filter(function (f) { return f.id !== id; });
                paint();
                render();
            }).catch(function (err) { say(err.message); });
        }
    });

    listEl.addEventListener('submit', function (e) {
        e.preventDefault();
        var form = e.target;
        var id = Number(form.closest('.rsx-item').dataset.id);
        var body = { id: id, question: form.question.value, resolution: form.resolution.value, is_public: form.is_public.checked };
        if (form.dataset.resolve) body.status = 'resolved';
        request(d.apiSave, body).then(function (j) { upsert(j.flag); }).catch(function (err) { say(err.message); });
    });

    load();
})();
