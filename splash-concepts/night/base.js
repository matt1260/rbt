// Shared night scene for the "John on Patmos" splash variations:
// starry sky, crescent moon, glittering sea, a rocky islet with an oil lamp, and John writing.
// Each variation page draws its own spoken-text layer on top.
(function () {
  const rand = (a, b) => a + Math.random() * (b - a);

  // Paraphrase of Revelation 1:9 and 1:11 in RBT vocabulary (from the RBT reader text).
  const STANZAS = [
    { who: 'john', lines: [
      'I, Favored, your brother,',
      'your companion in the Squeezing',
      'and in patient waiting within Salvation,',
      'was born on the island called Fatherland — Patmos —',
      'because of the Ratio of God and the Testimony of Salvation.',
    ] },
    { who: 'voice', lines: [
      '“Write down in a book what you are looking at,',
      'and send it forth...”',
    ] },
  ];

  // Speaking schedule: word start times and durations, paced like a voice
  // (longer words take longer; pauses after commas, dashes and full stops).
  function speech(rate = 1, opts = {}) {
    const hold = opts.hold ?? 2.4, lead = opts.lead ?? 1.2;
    let t = lead;
    return STANZAS.map(st => {
      const words = [], s0 = t;
      st.lines.forEach((line, li) => {
        const toks = [];
        line.split(' ').forEach(w => (w === '—' && toks.length) ? (toks[toks.length - 1] += ' —') : toks.push(w));
        toks.forEach((w, wi) => {
          const letters = w.replace(/[^\p{L}]/gu, '').length;
          const dur = (0.13 + 0.052 * letters) / rate;
          const last = wi === toks.length - 1;
          words.push({ text: w, line: li, br: last, start: t, dur });
          t += dur;
          const end = w.slice(-1);
          t += (/[.!”]/.test(end) ? 0.8 : /[,;:]/.test(end) ? 0.32 : end === '—' ? 0.4 : 0.045) / rate;
          if (last) t += 0.15 / rate;
        });
      });
      const out = { ...st, words, start: s0, end: t, out: t + hold };
      t += hold + 1.4;
      return out;
    });
  }

  // Greedy line wrap that keeps the source line breaks; x is relative to the line centre.
  function layout(ctx, words, font, maxW, lineH) {
    ctx.font = font;
    const space = ctx.measureText(' ').width, lines = [];
    let cur = [], curW = 0;
    const flush = () => { if (cur.length) lines.push({ items: cur, w: curW }); cur = []; curW = 0; };
    words.forEach((w, i) => {
      const ww = ctx.measureText(w.text).width;
      if (cur.length && curW + space + ww > maxW) flush();
      const x = cur.length ? curW + space : 0;
      cur.push({ i, x, w: ww }); curW = x + ww;
      if (w.br) flush();
    });
    flush();
    lines.forEach((L, li) => { L.y = li * lineH; L.items.forEach(it => { it.x -= L.w / 2; }); });
    return { lines, height: lines.length * lineH };
  }
  // Largest font size (between min and max) whose wrapped text fits maxH.
  function fit(ctx, words, family, maxW, maxH, maxSize, minSize, lh = 1.32, style = '') {
    for (let s = maxSize; s >= minSize; s -= 1) {
      const L = layout(ctx, words, `${style}500 ${s}px ${family}`, maxW, s * lh);
      if (L.height <= maxH) return { ...L, size: s };
    }
    const L = layout(ctx, words, `${style}500 ${minSize}px ${family}`, maxW, minSize * lh);
    return { ...L, size: minSize };
  }

  function NightScene(cv, o = {}) {
    const ctx = cv.getContext('2d');
    const S = { ctx, cv, W: 0, H: 0, DPR: 1, ripples: [], speak: 0, writing: true, lookTarget: 0, look: 0, pen: { x: 0, y: 0 } };
    const hzF = typeof o.horizon === 'function' ? o.horizon : () => (o.horizon ?? 0.36);
    const isF = o.island ?? 0.30;
    let stars = [], glints = [];
    S.horizon = () => S.H * hzF(S);
    S.island = () => ({ x: S.W * 0.5, y: S.horizon() + (S.H - S.horizon()) * isF });
    S.moon = () => S.W < S.H ? { x: S.W * 0.84, y: S.horizon() * 0.84 } : { x: S.W * 0.84, y: S.H * 0.085 };
    S.zy = z => S.horizon() + (S.H - S.horizon()) * z;

    function resize() {
      S.DPR = Math.min(2, devicePixelRatio || 1);
      S.W = innerWidth; S.H = innerHeight;
      cv.width = S.W * S.DPR; cv.height = S.H * S.DPR;
      cv.style.width = S.W + 'px'; cv.style.height = S.H + 'px';
      const hz = S.horizon();
      stars = Array.from({ length: Math.round(S.W * hz / 1400) + 40 }, () => ({ x: rand(0, S.W), y: rand(0, hz - 4), r: rand(.3, 1.1), p: rand(0, 6.3), s: rand(.5, 2) }));
      glints = Array.from({ length: Math.round(S.W * S.H / 700) }, () => ({ u: rand(-1.4, 1.4), z: Math.pow(Math.random(), 1.6), p: rand(0, 6.3), s: rand(.6, 1.8) }));
      o.onResize && o.onResize(S);
    }
    addEventListener('resize', resize);

    function sky(t) {
      const hz = S.horizon(), W = S.W;
      const g = ctx.createLinearGradient(0, 0, 0, hz);
      g.addColorStop(0, '#03050c'); g.addColorStop(1, '#14213a');
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, hz);
      for (const s of stars) {
        const a = 0.35 + 0.65 * Math.pow(Math.sin(t * s.s + s.p) * .5 + .5, 2);
        ctx.fillStyle = `rgba(230,236,255,${a * .8})`; ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, 7); ctx.fill();
      }
      const m = S.moon();
      const mg = ctx.createRadialGradient(m.x, m.y, 10, m.x, m.y, 110);
      mg.addColorStop(0, 'rgba(255,248,225,.22)'); mg.addColorStop(1, 'rgba(255,248,225,0)');
      ctx.fillStyle = mg; ctx.fillRect(m.x - 110, m.y - 110, 220, 220);
      ctx.save(); ctx.beginPath(); ctx.arc(m.x, m.y, 14, 0, 7); ctx.clip();
      ctx.fillStyle = '#f6f0dc'; ctx.beginPath(); ctx.rect(m.x - 20, m.y - 20, 40, 40); ctx.arc(m.x + 6, m.y - 3, 12.6, 0, 7); ctx.fill('evenodd');
      ctx.restore();
    }

    function sea(t) {
      const hz = S.horizon(), W = S.W, H = S.H;
      const g = ctx.createLinearGradient(0, hz, 0, H);
      g.addColorStop(0, '#1b2a44'); g.addColorStop(.25, '#0b1628'); g.addColorStop(1, '#02050a');
      ctx.fillStyle = g; ctx.fillRect(0, hz, W, H - hz);
      const mx = S.moon().x;
      for (const p of glints) {
        const y = hz + (H - hz) * p.z, x = W / 2 + p.u * W * (0.35 + p.z * 0.9);
        let a = Math.pow(Math.max(0, Math.sin(t * p.s * 1.4 + p.p)), 5);
        a *= 0.05 + 0.75 * Math.exp(-Math.pow((x - mx) / (18 + 200 * p.z), 2));
        if (a < 0.02) continue;
        const len = 1 + 12 * p.z;
        ctx.strokeStyle = `rgba(225,232,255,${a})`; ctx.lineWidth = .6 + p.z;
        ctx.beginPath(); ctx.moveTo(x - len / 2, y); ctx.lineTo(x + len / 2, y); ctx.stroke();
      }
      // ripples (voice carried over the water)
      for (const r of S.ripples) {
        const k = r.age / r.life, rx = 10 + r.age * 70 * r.s;
        ctx.strokeStyle = `rgba(${r.c || '220,228,255'},${0.35 * r.s * (1 - k) * (1 - k)})`; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.ellipse(r.x, r.y, rx, rx * 0.13, 0, 0, 7); ctx.stroke();
      }
      const { x: ix, y: iy } = S.island();
      for (let i = 0; i < 26; i++) {
        const yy = iy + 6 + i * 4.5, w = 3 + i * 0.9 + Math.sin(t * 3 + i) * 2;
        const a = (1 - i / 26) * (0.25 + 0.2 * Math.sin(t * 5 + i * 1.7)) * (1 + S.speak * .6);
        ctx.strokeStyle = `rgba(255,190,110,${Math.max(0, a)})`; ctx.lineWidth = 1.2;
        ctx.beginPath(); ctx.moveTo(ix + 9 - w / 2 + Math.sin(t * 2 + i) * 2, yy); ctx.lineTo(ix + 9 + w / 2, yy); ctx.stroke();
      }
    }

    function john(x, y, s, t) {
      ctx.save(); ctx.translate(x, y); ctx.scale(s, s);
      const cyc = t % 7, writing = S.writing && cyc < 5.4;
      const wx = writing ? Math.sin(t * 10) * 0.9 + ((cyc * 1.1) % 2.4) - 1.2 : -0.5;
      const wy = writing ? -Math.abs(Math.sin(t * 10)) * 0.5 : -2;
      const pause = S.writing && !writing ? -Math.sin((cyc - 5.4) / 1.6 * Math.PI) * 1.6 : 0;
      const look = pause - S.look * 2.4, back = -S.look * 1.2;
      ctx.fillStyle = '#05070c';
      ctx.beginPath();
      ctx.moveTo(-5, 0); ctx.quadraticCurveTo(-6.5, -9, -2, -15); ctx.quadraticCurveTo(1.5, -17, 4.5, -14.5);
      ctx.lineTo(6.5, -9); ctx.lineTo(11, -7.2); ctx.quadraticCurveTo(13.2, -6.6, 13, -4); ctx.lineTo(14.5, 0); ctx.closePath(); ctx.fill();
      const hx = 4.6 + back, hy = -18 + look;
      ctx.beginPath(); ctx.arc(hx, hy, 3, 0, 7); ctx.fill();
      ctx.beginPath(); ctx.moveTo(hx + 1.4, hy + 1); ctx.quadraticCurveTo(hx + 3.6, hy + 4, hx + .6, hy + 4.4); ctx.lineTo(hx, hy + 3); ctx.fill();
      ctx.strokeStyle = 'rgba(255,190,110,.55)'; ctx.lineWidth = .5;
      ctx.beginPath(); ctx.moveTo(6.5, -9); ctx.lineTo(11, -7.2); ctx.quadraticCurveTo(13.2, -6.6, 13, -4); ctx.lineTo(14.5, 0); ctx.stroke();
      ctx.beginPath(); ctx.arc(hx, hy, 3, -1.2, 1.1); ctx.stroke();
      ctx.save(); ctx.translate(9.5, -8.4); ctx.rotate(-0.22);
      ctx.fillStyle = '#ffe2b0'; ctx.fillRect(-3, -0.8, 7.5, 1.6);
      ctx.restore();
      ctx.strokeStyle = '#05070c'; ctx.lineWidth = 1.9; ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(3, -13.5); ctx.quadraticCurveTo(6.5, -9, 9.8 + wx, -9.8 + wy); ctx.stroke();
      ctx.strokeStyle = 'rgba(255,200,130,.8)'; ctx.lineWidth = .4;
      ctx.beginPath(); ctx.moveTo(9.8 + wx, -9.8 + wy); ctx.lineTo(12 + wx, -13.6 + wy); ctx.stroke();
      ctx.restore();
      S.pen = { x: x + (12 + wx) * s, y: y + (-13.6 + wy) * s };
    }

    function rock(t) {
      const { x, y } = S.island();
      const fl = 0.85 + 0.15 * Math.sin(t * 13) * Math.sin(t * 7.3) + S.speak * 0.35;
      const lg = ctx.createRadialGradient(x + 22, y - 10, 1, x + 22, y - 10, 90 + S.speak * 20);
      lg.addColorStop(0, `rgba(255,190,110,${.38 * fl})`); lg.addColorStop(1, 'rgba(255,190,110,0)');
      ctx.fillStyle = lg; ctx.fillRect(x - 90, y - 120, 224, 224);
      ctx.fillStyle = '#070a10';
      ctx.beginPath();
      ctx.moveTo(x - 46, y + 2); ctx.lineTo(x - 36, y - 6); ctx.lineTo(x - 30, y - 4); ctx.lineTo(x - 22, y - 15); ctx.lineTo(x - 14, y - 11);
      ctx.lineTo(x - 6, y - 9); ctx.lineTo(x + 8, y - 8); ctx.lineTo(x + 26, y - 7); ctx.lineTo(x + 36, y - 3); ctx.lineTo(x + 44, y + 2); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = 'rgba(255,190,110,.35)'; ctx.lineWidth = .8;
      ctx.beginPath(); ctx.moveTo(x - 6, y - 9); ctx.lineTo(x + 8, y - 8); ctx.lineTo(x + 26, y - 7); ctx.lineTo(x + 36, y - 3); ctx.stroke();
      for (let i = 0; i < 2; i++) {
        const k = (t * 0.22 + i / 2) % 1;
        ctx.strokeStyle = `rgba(200,215,240,${0.25 * (1 - k)})`; ctx.lineWidth = .7;
        ctx.beginPath(); ctx.ellipse(x, y + 2, 48 + k * 18, 3 + k * 2.5, 0, 0, 7); ctx.stroke();
      }
      ctx.fillStyle = '#2a1c10'; ctx.beginPath(); ctx.ellipse(x + 24, y - 8.5, 3, 1.3, 0, 0, 7); ctx.fill();
      const fy = y - 11.5 - fl, fr = 6 + S.speak * 2;
      const fg = ctx.createRadialGradient(x + 26, fy, .2, x + 26, fy, fr);
      fg.addColorStop(0, 'rgba(255,245,210,1)'); fg.addColorStop(.35, 'rgba(255,190,100,.85)'); fg.addColorStop(1, 'rgba(255,150,60,0)');
      ctx.fillStyle = fg; ctx.beginPath(); ctx.arc(x + 26, fy, fr, 0, 7); ctx.fill();
      john(x + 3, y - 8.5, 1.05, t);
    }

    S.addRipple = (x, y, s = 1, c) => S.ripples.push({ x, y, s, c, age: 0, life: 3.2 });
    S.draw = (t, dt) => {
      S.look += (S.lookTarget - S.look) * Math.min(1, dt * 2.5);
      S.speak *= Math.exp(-dt * 3.5);
      for (const r of S.ripples) r.age += dt;
      S.ripples = S.ripples.filter(r => r.age < r.life);
      ctx.setTransform(S.DPR, 0, 0, S.DPR, 0, 0);
      sky(t); sea(t); rock(t);
    };
    resize();
    return S;
  }

  // Shared loop helper: calls step(t, dt) every frame after fonts are ready.
  NightScene.run = async (step) => {
    try { await document.fonts.load("500 48px 'Cormorant Garamond'"); await document.fonts.load("italic 500 48px 'Cormorant Garamond'"); } catch (e) {}
    const start = performance.now(); let last = 0;
    const frame = now => { const t = (now - start) / 1000, dt = Math.min(0.05, t - last); last = t; step(t, dt); requestAnimationFrame(frame); };
    requestAnimationFrame(frame);
  };
  NightScene.STANZAS = STANZAS;
  NightScene.speech = speech;
  NightScene.layout = layout;
  NightScene.fit = fit;
  NightScene.reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  window.NightScene = NightScene;
})();
