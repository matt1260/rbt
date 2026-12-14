// Shared helpers for the particle-text variations: sample the verse into dots, track the pointer.
// Builds on ../night/base.js (NightScene). Only the first stanza (Revelation 1:9 paraphrase) is used.
(function () {
  const FAM = "'Cormorant Garamond', Georgia, serif";
  const rand = (a, b) => a + Math.random() * (b - a);

  // The verse is laid out below John, between the island and the Enter button,
  // then drawn to a hidden canvas whose pixels become particles.
  function sample(S, opts = {}) {
    const words = NightScene.speech(1)[0].words;
    const iy = S.island().y;
    const top = iy + Math.max(48, S.H * 0.06);
    const bottom = S.H - (S.H * 0.06 + 74);
    const maxSize = opts.maxSize || 30, minSize = opts.minSize || 12;
    const lay = NightScene.fit(S.ctx, words, FAM, Math.min(S.W * 0.9, 820), bottom - top, maxSize, minSize, 1.5);
    const y0 = top + Math.max(0, (bottom - top - lay.height) / 2);
    const off = document.createElement('canvas'); off.width = S.W; off.height = S.H;
    const o = off.getContext('2d', { willReadFrequently: true });
    o.font = `500 ${lay.size}px ${FAM}`; o.fillStyle = '#fff'; o.textBaseline = 'alphabetic';
    lay.lines.forEach(L => L.items.forEach(it => o.fillText(words[it.i].text, S.W / 2 + it.x, y0 + L.y + lay.size)));
    const step = lay.size >= 19 ? 2 : 1;
    const y1 = Math.max(0, Math.floor(y0 - 4)), y2 = Math.min(S.H, Math.ceil(y0 + lay.height + lay.size * .5));
    const d = o.getImageData(0, y1, S.W, y2 - y1).data;
    const parts = [];
    let minX = 1e9, maxX = -1e9;
    for (let y = 0; y < y2 - y1; y += step) for (let x = 0; x < S.W; x += step) {
      if (d[(y * S.W + x) * 4 + 3] > 110) {
        const hx = x + rand(-.3, .3), hy = y1 + y + rand(-.3, .3);
        parts.push({ hx, hy, x: hx, y: hy, vx: 0, vy: 0, a: 0, ph: rand(0, 6.3), line: Math.floor((hy - y0) / (lay.size * 1.5)) });
        if (hx < minX) minX = hx; if (hx > maxX) maxX = hx;
      }
    }
    parts.forEach(p => { p.fx = (p.hx - minX) / Math.max(1, maxX - minX); });
    return { parts, size: lay.size, step, dot: step === 2 ? 1.55 : 1.05, top: y0, height: lay.height, lines: lay.lines.length, text: words.map(w => w.text).join(' ') };
  }

  // Pointer (mouse or finger): position, smoothed velocity, and whether it is over the page.
  const ptr = { x: -1e4, y: -1e4, vx: 0, vy: 0, on: false, t: 0, taps: [] };
  addEventListener('pointermove', e => {
    const now = performance.now(), dt = Math.max(8, now - ptr.t) / 1000;
    if (ptr.on) { ptr.vx = ptr.vx * .5 + .5 * (e.clientX - ptr.x) / dt; ptr.vy = ptr.vy * .5 + .5 * (e.clientY - ptr.y) / dt; }
    ptr.x = e.clientX; ptr.y = e.clientY; ptr.t = now; ptr.on = true;
  }, { passive: true });
  addEventListener('pointerdown', e => { ptr.x = e.clientX; ptr.y = e.clientY; ptr.on = true; ptr.t = performance.now(); ptr.taps.push({ x: e.clientX, y: e.clientY }); });
  addEventListener('pointerup', e => { if (e.pointerType !== 'mouse') ptr.on = false; });
  document.addEventListener('mouseleave', () => { ptr.on = false; });
  addEventListener('blur', () => { ptr.on = false; });
  ptr.decay = dt => { const k = Math.exp(-dt * 7); ptr.vx *= k; ptr.vy *= k; };

  // Boot a page: scene with the island high enough to leave room for the verse below it.
  function boot(opts = {}) {
    const S = NightScene(document.getElementById('c'), { horizon: 0.30, island: 0.14 });
    S.writing = true;
    const sr = document.getElementById('sr');
    return S;
  }

  window.TextParticles = { sample, ptr, boot, rand, FAM };
})();
