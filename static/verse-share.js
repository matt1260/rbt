// "Share this verse" on the verse page (search/templates/verse.html, static/verse-share.css).
//
// A verse with signs (pictures and videos) lets the reader pick the one to send. The link carries it as
// ?sign=<id>, and the page behind that link names the sign's card as its preview picture
// (search/share_card.py), so X, Facebook and message apps show it. The first sign is the page's own
// preview, so choosing it leaves the link as it is.
//
// Instagram and TikTok take no links from web pages, only a picture or a video from the phone or
// computer. Their buttons draw the verse and its sign as a picture in the app's shape, to hand to the
// app through the phone's share menu or to save.
(function () {
    'use strict';

    var box = document.getElementById('verseShare');
    var dataEl = document.getElementById('verseShareData');
    if (!box || !dataEl) return;
    var data = JSON.parse(dataEl.textContent);
    var signs = data.signs || [];
    var status = document.getElementById('verseShareStatus');
    var $ = function (id) { return document.getElementById(id); };

    // The verse's words only: the rendered verse also carries section headings, footnote markers and
    // image blocks with long notes (mirrored by plain_verse_text in search/share_card.py).
    function cleanVerseText(el) {
        if (!el) return '';
        var clone = el.cloneNode(true);
        clone.querySelectorAll('h1, h2, h3, h4, h5, h6, .rbt-media-row, .tooltip-container, .tooltip, .tooltip2, ' +
            '.touch-indicator, a.sdfootnoteanc, sup, .verse_ref, .note-location, img, figure, center, script, style')
            .forEach(function (x) { x.remove(); });
        clone.querySelectorAll('br, p, div, li').forEach(function (x) { x.before(' '); x.after(' '); });
        return clone.textContent.replace(/\s+/g, ' ').replace(/\s+([,.;:!?])/g, '$1').trim();
    }
    // The translation on a translated page, else the RBT Translation, else (NT) the RBT text.
    var source = ['translatedReader', 'paraphraseReader', 'englishReader'].map($)
        .filter(function (el) { return cleanVerseText(el); })[0];
    var fullText = cleanVerseText(source);
    var rtl = !!source && getComputedStyle(source).direction === 'rtl';

    function shorten(text, most) {
        if (text.length <= most) return text;
        var cut = text.slice(0, most), space = cut.lastIndexOf(' ');
        return (space > most * 0.75 ? cut.slice(0, space) : cut).replace(/[\s,;:]+$/, '') + '…';
    }
    var shareText = data.reference + (fullText ? ': "' + shorten(fullText, 240) + '"' : '');

    // ---- the chosen sign and the link ---------------------------------------------------
    function choice() {
        var picked = box.querySelector('input[name="verseShareSign"]:checked');
        return picked ? picked.value : '';
    }
    function chosenSign() {
        var id = choice();
        return signs.filter(function (s) { return s.id === id; })[0] || null;
    }
    function shareUrl() {
        var url = new URL(window.location.href);
        url.hash = '';
        url.searchParams.delete('sign');
        if (signs.length && choice() !== signs[0].id) url.searchParams.set('sign', choice());
        return url.toString();
    }
    function refresh() {
        var url = encodeURIComponent(shareUrl());
        $('shareOnX').href = 'https://x.com/intent/post?text=' + encodeURIComponent(shareText) + '&url=' + url;
        $('shareOnFacebook').href = 'https://www.facebook.com/sharer/sharer.php?u=' + url;
        var name = $('verseShareSignName'), sign = chosenSign();
        if (name) name.textContent = sign ? sign.title : 'No sign, the words only';
    }
    box.addEventListener('change', refresh);
    // a sign with no thumbnail yet: its own picture
    box.querySelectorAll('.vsh-sign img').forEach(function (img) {
        var fallback = function () {
            if (img.dataset.full && img.src !== img.dataset.full) img.src = img.dataset.full;
        };
        img.addEventListener('error', fallback);
        if (img.complete && !img.naturalWidth) fallback();
    });
    refresh();

    var clearing = 0;
    function say(text) {
        status.textContent = text;
        window.clearTimeout(clearing);
        clearing = window.setTimeout(function () { status.textContent = ''; }, 3500);
    }
    function copy(text) {
        return navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject(new Error('no clipboard'));
    }
    $('copyVerseLink').addEventListener('click', function () {
        copy(shareUrl()).then(function () { say('Link copied.'); },
            function () { say('Copying is not available here. Copy the address of this page instead.'); });
    });
    // Most desktop browsers have no share menu; there the buttons above are all there is.
    var native = $('nativeShare');
    if (!navigator.share) native.hidden = true;
    else native.addEventListener('click', function () {
        navigator.share({ title: data.reference, text: shareText, url: shareUrl() }).catch(function () {});
    });

    // ---- the picture for Instagram and TikTok ----------------------------------------------
    var APPS = {
        // 4:5, the tallest post Instagram's feed shows whole
        instagram: { name: 'Instagram', w: 1080, h: 1350, top: 80, bottom: 80, url: 'https://www.instagram.com/' },
        // full screen; the app lays its own buttons and caption over the foot of the picture
        tiktok: { name: 'TikTok', w: 1080, h: 1920, top: 170, bottom: 400, url: 'https://www.tiktok.com/upload' }
    };
    // the cards' font (search/share_card.py), fetched when a picture is first made
    var FACE = '"RBT Card", "Cormorant Garamond", "Frank Ruhl Libre", Georgia, "Times New Roman", serif';

    var fontReady = null;
    function cardFont() {
        if (!fontReady) {
            fontReady = new FontFace('RBT Card', 'url(' + box.dataset.font + ')', { weight: '300 700' }).load()
                .then(function (face) { document.fonts.add(face); }).catch(function () {});
        }
        return fontReady;
    }
    function loadPicture(url, options) {
        return fetch(url, options).then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.blob();
        }).then(function (blob) {
            return new Promise(function (resolve, reject) {
                var img = new Image();
                img.onload = function () { resolve(img); };
                img.onerror = reject;
                img.src = URL.createObjectURL(blob);
            });
        });
    }
    // The original where the browser may read it, else the thumbnail (also a video's still picture).
    function signPicture(sign) {
        if (!sign) return Promise.resolve(null);
        var thumb = function () { return loadPicture('/signs/thumb/' + sign.id + '.jpg'); };
        var first = sign.kind === 'video' ? thumb()
            : loadPicture(sign.url, { mode: 'cors', credentials: 'omit', cache: 'no-cache' }).catch(thumb);
        return first.catch(function () { return null; });
    }

    // Thai, Chinese and the like put no spaces between words.
    function pieces(text) {
        if (/[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff]/.test(text) && window.Intl && Intl.Segmenter) {
            var out = [];
            Array.from(new Intl.Segmenter(document.documentElement.lang || undefined, { granularity: 'word' }).segment(text))
                .forEach(function (s) {
                    // closing marks stay with the word before them
                    if (out.length && /^[\s\p{P}]+$/u.test(s.segment)) out[out.length - 1] += s.segment;
                    else out.push(s.segment);
                });
            return out;
        }
        return text.split(' ').map(function (word) { return word + ' '; });
    }
    function wrap(ctx, words, width) {
        var lines = [], line = '';
        words.forEach(function (word) {
            if (line && ctx.measureText((line + word).trimEnd()).width > width) { lines.push(line.trimEnd()); line = word; }
            else line += word;
        });
        if (line.trim()) lines.push(line.trimEnd());
        return lines;
    }
    function rounded(ctx, x, y, w, h, r) {
        ctx.beginPath();
        ctx.moveTo(x + r, y);
        ctx.arcTo(x + w, y, x + w, y + h, r);
        ctx.arcTo(x + w, y + h, x, y + h, r);
        ctx.arcTo(x, y + h, x, y, r);
        ctx.arcTo(x, y, x + w, y, r);
        ctx.closePath();
    }

    function draw(canvas, app, picture) {
        canvas.width = app.w;
        canvas.height = app.h;
        var ctx = canvas.getContext('2d');
        var side = 90, width = app.w - side * 2, room = app.h - app.top - app.bottom;
        ctx.fillStyle = '#fbf9f4';
        ctx.fillRect(0, 0, app.w, app.h);
        ctx.strokeStyle = '#d9ccb6';
        ctx.lineWidth = 3;
        ctx.strokeRect(26, 26, app.w - 52, app.h - 52);
        ctx.textAlign = 'center';
        ctx.textBaseline = 'alphabetic';
        ctx.direction = rtl ? 'rtl' : 'ltr';

        var signH = 0, signW = 0, gap = picture ? 50 : 0;
        if (picture) {
            var scale = Math.min(width / picture.naturalWidth, room * 0.56 / picture.naturalHeight);
            signW = picture.naturalWidth * scale;
            signH = picture.naturalHeight * scale;
        }
        // reference 60 + space 40, the words, space 60 + the site's name 30
        var textRoom = room - signH - gap - 100 - 90;
        var words = pieces(shorten(fullText, 700)), size = picture ? 66 : 84, lines, step;
        for (; ; size -= 2) {
            ctx.font = '600 ' + size + 'px ' + FACE;
            step = Math.round(size * 1.2);
            lines = wrap(ctx, words, width);
            if (lines.length * step <= textRoom || size <= 26) break;
        }
        var y = app.top + Math.max(0, (textRoom - lines.length * step) / 2);
        if (picture) {
            var x = (app.w - signW) / 2;
            ctx.save();
            rounded(ctx, x, y, signW, signH, 30);
            ctx.clip();
            ctx.drawImage(picture, x, y, signW, signH);
            ctx.restore();
            rounded(ctx, x, y, signW, signH, 30);
            ctx.stroke();
            y += signH + gap;
        }
        ctx.fillStyle = '#94703d';
        ctx.font = '700 60px ' + FACE;
        ctx.fillText(data.reference, app.w / 2, y + 48);
        y += 100;
        ctx.fillStyle = '#2a241c';
        ctx.font = '600 ' + size + 'px ' + FACE;
        lines.forEach(function (line, i) { ctx.fillText(line, app.w / 2, y + size * 0.86 + i * step); });
        y += lines.length * step + 60;
        ctx.fillStyle = '#94703d';
        ctx.direction = 'ltr';
        ctx.font = '700 30px ' + FACE;
        ctx.fillText('REAL BIBLE TRANSLATION  ·  ' + location.host, app.w / 2, y + 26);
    }

    var dialog = $('verseShareDialog');
    var phone = window.matchMedia('(pointer: coarse)');
    var file = null, current = null, making = 0;
    function fileName(extension) {
        return data.reference.toLowerCase().replace(/[^a-z0-9]+/g, '-') + '-rbt.' + extension;
    }
    function save(blob, name) {
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = name;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.setTimeout(function () { URL.revokeObjectURL(a.href); }, 60000);
    }
    function caption() {
        return data.reference + (fullText ? ': "' + shorten(fullText, 1500) + '"' : '') + '\n\n' + shareUrl();
    }
    function tell(text) { $('vshNote').textContent = text; }

    function openFor(key) {
        var app = current = APPS[key], sign = chosenSign(), turn = ++making;
        file = null;
        $('vshTitle').textContent = 'Post to ' + app.name;
        $('vshOpen').firstChild.textContent = 'Open ' + app.name + ' ';
        $('vshOpen').href = app.url;
        $('vshVideo').hidden = !(sign && sign.kind === 'video');
        $('vshSave').disabled = true;
        $('vshShare').hidden = true;
        tell('Making the picture…');
        if (!dialog.open) dialog.showModal();
        Promise.all([signPicture(sign), cardFont()]).then(function (got) {
            if (turn !== making) return;
            draw($('vshCanvas'), app, got[0]);
            $('vshCanvas').toBlob(function (blob) {
                if (turn !== making || !blob) return;
                file = new File([blob], fileName('jpg'), { type: 'image/jpeg' });
                $('vshSave').disabled = false;
                var sheet = phone.matches && navigator.canShare && navigator.canShare({ files: [file] });
                $('vshShare').hidden = !sheet;
                tell((sign && !got[0] ? 'The sign could not be loaded, so this has the words only. ' : '') + (sheet
                    ? 'Press Share picture and choose ' + app.name + '. Copy the text first to paste it as the caption.'
                    : app.name + ' takes no links from web pages. Save the picture, copy the text for the caption, and post them there.'));
            }, 'image/jpeg', 0.92);
        });
    }
    $('shareOnInstagram').addEventListener('click', function () { openFor('instagram'); });
    $('shareOnTikTok').addEventListener('click', function () { openFor('tiktok'); });
    $('vshShare').addEventListener('click', function () {
        navigator.share({ files: [file] }).catch(function () {});
    });
    $('vshSave').addEventListener('click', function () { save(file, file.name); tell('Picture saved.'); });
    $('vshCopy').addEventListener('click', function () {
        copy(caption()).then(function () { tell('Text and link copied. Paste them as the caption in ' + current.name + '.'); },
            function () { tell('Copying is not available here.'); });
    });
    $('vshVideo').addEventListener('click', function () {
        var sign = chosenSign(), button = this;
        button.disabled = true;
        tell('Fetching the video…');
        fetch(sign.url, { mode: 'cors', credentials: 'omit' }).then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.blob();
        }).then(function (blob) {
            save(blob, fileName(sign.url.split(/[?#]/)[0].split('.').pop()));
            tell('Video saved.');
        }).catch(function () {
            window.open(sign.url, '_blank', 'noopener');
            tell('The video is open in a new tab. Save it from there.');
        }).then(function () { button.disabled = false; });
    });
    dialog.addEventListener('click', function (e) {
        if (e.target === dialog || e.target.closest('[data-vsh-close]')) dialog.close();
    });
    // the word panel's keys (arrows, digits) stay out of it
    dialog.addEventListener('keydown', function (e) { e.stopPropagation(); });
}());
