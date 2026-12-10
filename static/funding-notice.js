/*
 * Site-wide funding notice: while gifts over the last 30 days are below the monthly running
 * costs, a strip says so, and that without support the site will have to be shut down.
 *
 * One file for every surface: the reader (search/templates/base.html), the WordPress pages
 * and the React front page (rbt-sanctum/functions.php enqueues it from read.realbible.tech).
 * The total comes from read.realbible.tech/donations/totals/ (PayPal + crypto, last 30 days),
 * the same figure as the meter on /support/. Nothing shows if that can't be read, and nothing
 * shows on /support/ itself, which has the full meter.
 *
 * RUNNING is the "Running costs" total on /support/ (rbt-sanctum/page-support.php,
 * $rbt_support_budget['running']); change both together.
 */
(function () {
    'use strict';

    var RUNNING = 210;
    var API = 'https://read.realbible.tech/donations/totals/';
    var EVENTS = 'https://read.realbible.tech/funding-notice/event/';  // closes and clicks, counted for staff at /funding-notice/stats/
    var KEY = 'rbtFundingNoticeUntil';
    var QUIET_DAYS = 3;  // a closed notice comes back after this long
    var LANGS = ['am', 'ar', 'bn', 'cs', 'de', 'el', 'es', 'fa', 'fr', 'ha', 'he', 'hi', 'hr', 'hu', 'id', 'ig', 'it',
        'ja', 'ko', 'mr', 'nl', 'om', 'pa', 'pl', 'pt', 'ro', 'ru', 'sr', 'sv', 'sw', 'ta', 'th', 'tr', 'uk', 'ur', 'vi', 'yo', 'zh'];

    if (window.rbtFundingNotice) return;  // loaded twice
    window.rbtFundingNotice = true;
    if (/\/support\/?$/.test(location.pathname)) return;
    try {
        var until = Number(localStorage.getItem(KEY));
        if (until && Date.now() < until) return;
    } catch (e) { /* private mode: show it */ }

    function supportUrl() {
        var lang = (document.documentElement.getAttribute('lang') || 'en').toLowerCase().split('-')[0];
        return 'https://www.realbible.tech/' + (LANGS.indexOf(lang) >= 0 ? lang + '/' : '') + 'support/';
    }
    // A close or a click, counted (no cookies, nothing identifying): text/plain, so no CORS preflight.
    function report(action) {
        var body = JSON.stringify({ action: action, site: /(^|\.)read\.realbible\.tech$/.test(location.hostname) ? 'reader' : 'www',
            path: location.pathname.slice(0, 200), lang: (document.documentElement.getAttribute('lang') || '').slice(0, 10) });
        try {
            if (navigator.sendBeacon && navigator.sendBeacon(EVENTS, new Blob([body], { type: 'text/plain' }))) return;
            fetch(EVENTS, { method: 'POST', body: body, mode: 'no-cors', keepalive: true, credentials: 'omit' });
        } catch (e) { /* not counted */ }
    }
    function money(n) { return '$' + Math.round(n).toLocaleString('en-US'); }

    var CSS =
        '.rbt-fn{box-sizing:border-box;background:#1f1a14;color:#efe6d8;font:14px/1.45 Inter,-apple-system,"Segoe UI",sans-serif;' +
        'border-bottom:2px solid #b78550;position:relative;z-index:2;text-align:left}' +
        '.rbt-fn *{box-sizing:border-box}' +
        '.rbt-fn__in{max-width:1180px;margin:0 auto;padding:10px 48px 10px 20px;display:flex;align-items:center;gap:10px 18px;flex-wrap:wrap}' +
        /* !important: page styles (WordPress article paragraphs) must not restyle the strip's text */
        '.rbt-fn p.rbt-fn__text{margin:0!important;padding:0!important;flex:1 1 420px;color:#efe6d8!important;' +
        'font:inherit!important;letter-spacing:normal!important;text-align:left!important}' +
        '.rbt-fn p.rbt-fn__text span{color:inherit!important;font:inherit!important}' +
        '.rbt-fn p.rbt-fn__text strong{color:#fff!important;font-weight:600!important;font-family:inherit!important}' +
        '.rbt-fn__nums{white-space:nowrap}' +
        '.rbt-fn__meter{display:block;flex:0 0 120px;height:6px;border-radius:3px;background:rgba(239,230,216,.18);overflow:hidden}' +
        '.rbt-fn__meter span{display:block;height:100%;background:#d19a5b;border-radius:3px}' +
        '.rbt-fn a.rbt-fn__go{flex:0 0 auto;display:inline-block;padding:7px 14px;border-radius:999px;background:#b78550;color:#fff;' +
        'font-weight:600;font-size:13px;text-decoration:none;white-space:nowrap}' +
        '.rbt-fn a.rbt-fn__go:hover,.rbt-fn a.rbt-fn__go:focus-visible{background:#9c6d3d;color:#fff}' +
        '.rbt-fn__x{position:absolute;top:50%;right:12px;transform:translateY(-50%);width:30px;height:30px;border:0;border-radius:50%;' +
        'background:transparent;color:#cdbfa9;font:20px/30px Inter,sans-serif;cursor:pointer;padding:0}' +
        '.rbt-fn__x:hover,.rbt-fn__x:focus-visible{background:rgba(239,230,216,.12);color:#fff}' +
        /* inside a WordPress page's content column, under its fixed nav */
        '.rbt-fn--inset{border:0;border-radius:12px;margin:0 0 2rem;border-left:3px solid #b78550}' +
        '.rbt-fn--inset .rbt-fn__in{padding:12px 46px 12px 16px}' +
        '.rbt-fn__short{display:none}' +
        /* phones: the short wording, then the meter beside the button */
        '@media (max-width:600px){.rbt-fn{font-size:13px;line-height:1.4}.rbt-fn__in{padding:9px 44px 10px 14px;gap:8px 12px}' +
        '.rbt-fn__text{flex-basis:100%}.rbt-fn__long{display:none}.rbt-fn__short{display:inline}' +
        '.rbt-fn__meter{flex:1 1 auto}.rbt-fn a.rbt-fn__go{padding:6px 12px;font-size:12.5px}.rbt-fn__x{top:6px;transform:none}}' +
        '@media print{.rbt-fn{display:none}}';

    function build(given) {
        var style = document.createElement('style');
        style.textContent = CSS;
        document.head.appendChild(style);

        var el = document.createElement('aside');
        el.className = 'rbt-fn';
        el.setAttribute('role', 'region');
        el.setAttribute('aria-label', 'Funding');
        el.setAttribute('lang', 'en');
        el.setAttribute('dir', 'ltr');
        var pct = Math.max(2, Math.min(100, 100 * given / RUNNING));
        el.innerHTML =
            '<div class="rbt-fn__in">' +
              '<p class="rbt-fn__text"><strong>This site may have to shut down.</strong> ' +
                '<span class="rbt-fn__long">Gifts in the last 30 days: <span class="rbt-fn__nums"><strong>' + money(given) + '</strong> of the <strong>' +
                money(RUNNING) + '</strong></span> a month it costs to keep it running. ' +
                'Without enough support, it will have to be taken offline.</span>' +
                '<span class="rbt-fn__short"><strong>' + money(given) + '</strong> of the <strong>' + money(RUNNING) +
                '</strong> a month it needs to stay online has been given.</span></p>' +
              '<span class="rbt-fn__meter" aria-hidden="true"><span style="width:' + pct.toFixed(1) + '%"></span></span>' +
              '<a class="rbt-fn__go" href="' + supportUrl() + '">Keep it online</a>' +
            '</div>' +
            '<button type="button" class="rbt-fn__x" aria-label="Hide this for ' + QUIET_DAYS + ' days" title="Hide for ' + QUIET_DAYS + ' days">&times;</button>';
        el.querySelector('.rbt-fn__x').addEventListener('click', function () {
            try { localStorage.setItem(KEY, String(Date.now() + QUIET_DAYS * 864e5)); } catch (e) { /* private mode */ }
            report('closed');
            el.remove();
            if (ro) ro.disconnect();
        });
        el.querySelector('.rbt-fn__go').addEventListener('click', function () { report('clicked'); });
        return el;
    }

    var ro = null;
    function place(el) {
        // WordPress pages: first thing in the content column, which already clears the fixed nav.
        var column = document.querySelector('.sanctum-wp-content');
        if (column) {
            el.classList.add('rbt-fn--inset');
            column.insertBefore(el, column.firstChild);
            return;
        }
        // The reader (sticky header) and the front page: top of the page, scrolling away. The
        // front page's nav (and the WordPress nav on pages without the column) is fixed over the
        // top, so the strip starts below it.
        document.body.insertBefore(el, document.body.firstChild);
        var nav = document.querySelector('.sanctum-nav, .sanctum-wp-nav');
        if (nav && getComputedStyle(nav).position === 'fixed') {
            var fit = function () { el.style.marginTop = nav.offsetHeight + 'px'; };
            fit();
            if (window.ResizeObserver) { ro = new ResizeObserver(fit); ro.observe(nav); }
        }
    }

    function start() {
        fetch(API, { credentials: 'omit' })
            .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
            .then(function (data) {
                var given = parseFloat(data && data.total_usd);
                if (!isFinite(given) || given < 0 || given >= RUNNING) return;
                place(build(given));
            })
            .catch(function () { /* no figure, no notice */ });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
