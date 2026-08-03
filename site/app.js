(() => {
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const $ = id => document.getElementById(id);
  const root = document.documentElement;

  // The number changes once, digit by digit, from the earlier total to the later one.
  const roll = $('roll');
  if (roll && !still && roll.animate) {
    const a = roll.dataset.from, b = roll.dataset.to;
    if (a.length === b.length) {
      roll.textContent = '';
      [...b].forEach((d, i) => {
        const cell = document.createElement('i'), strip = document.createElement('b');
        const from = a[i], same = from === d || !/\d/.test(d);
        const seq = same ? [d] : [from, d];
        seq.forEach(ch => { const s = document.createElement('b'); s.textContent = ch; strip.append(s); });
        cell.append(strip); roll.append(cell);
        if (same) cell.style.overflow = "visible"; else strip.animate([{ transform: 'none' }, { transform: 'translateY(-.92em)' }], { duration: 760, delay: 700 + i * 45, easing: 'cubic-bezier(.65,0,.2,1)', fill: 'both' });
      });
    }
  }

  // One mark per order. Unchanged orders leave, the rest gather by kind of change.
  const scene = $('scene'), cv = $('cv'), field = $('field'), ledger = $('ledger'), says = [...$('say').children];
  const cells = JSON.parse($('cells').textContent);          // [kind index] per order, -1 when unchanged
  const kinds = ['new', 'removed', 'changed', 'moved', 'uncertain'];
  if (still) root.classList.add('still');
  const ctx = cv.getContext('2d');
  const ease = t => t < 0 ? 0 : t > 1 ? 1 : t * t * (3 - 2 * t);
  const part = (p, a, b) => ease((p - a) / (b - a));
  let W, H, marks = [], col = {}, step = 0;

  function colours() { const cs = getComputedStyle(root); for (const k of [...kinds, 'mark']) col[k] = cs.getPropertyValue('--' + k).trim(); }
  function layout() {
    const dpr = Math.min(2, devicePixelRatio || 1), box = field.getBoundingClientRect();
    W = box.width; H = box.height; cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    // Grid: the largest mark that lets every order fit
    let s = 40, cols; for (; s > 8; s--) { cols = Math.floor((W + s * .4) / (s * 1.4)); if (Math.ceil(cells.length / cols) * s * 2.1 <= H) break; }
    const gw = s, gh = s * 1.55, gx = (W - gw) / Math.max(1, cols - 1), rowsN = Math.ceil(cells.length / cols), gy = rowsN > 1 ? Math.min(gh * 1.5, (H - gh) / (rowsN - 1)) : 0, top = (H - (gy * (rowsN - 1) + gh)) / 2;
    const rows = [...ledger.children], base = ledger.getBoundingClientRect().top, seen = {};
    const most = Math.max(...kinds.map((_, k) => cells.filter(c => c === k).length)), lh = 16, lw = Math.min(14, (W - 4) / most - 3);
    marks = cells.map((k, i) => {
      const m = { k, x: (i % cols) * gx, y: top + Math.floor(i / cols) * gy, w: gw, h: gh, d: ((i * 37) % 100) / 100 };
      const li = rows.find(r => +r.dataset.k === k);
      if (k >= 0 && li) { const n = seen[k] = (seen[k] ?? -1) + 1, r = li.getBoundingClientRect(); m.tx = n * (lw + 3); m.ty = r.bottom - base - lh - 14; m.tw = lw; m.th = lh; }
      return m;
    });
  }
  const mix = (a, b, t) => a + (b - a) * t;
  function draw(p) {
    ctx.clearRect(0, 0, W, H);
    for (const m of marks) {
      const gone = part(p, .28 + m.d * .12, .42 + m.d * .12), hue = part(p, .24, .36), go = m.k < 0 ? 0 : part(p, .56 + m.d * .06, .8 + m.d * .06);
      const alpha = m.k < 0 ? 1 - gone : 1; if (alpha <= 0) continue;
      const x = mix(m.x, m.tx ?? m.x, go), y = mix(m.y, m.ty ?? m.y, go) + (m.k < 0 ? gone * 16 : 0), w = mix(m.w, m.tw ?? m.w, go), h = mix(m.h, m.th ?? m.h, go);
      const box = () => { ctx.beginPath(); ctx.roundRect(x, y, w, h, Math.min(3.5, w / 3)); ctx.fill(); };
      ctx.globalAlpha = alpha * (m.k >= 0 ? 1 - hue : 1);
      if (ctx.globalAlpha > 0) { ctx.fillStyle = col.mark; box(); }
      if (m.k >= 0 && hue > 0) { ctx.globalAlpha = hue; ctx.fillStyle = col[kinds[m.k]]; box(); }
    }
    ctx.globalAlpha = 1;
    ledger.style.setProperty('--led', part(p, .74, .86).toFixed(3));
    const n = p < .27 ? 0 : p < .62 ? 1 : 2;
    if (n !== step) { says[step].classList.remove('on'); says[n].classList.add('on'); step = n; }
  }
  let now = still ? 1 : 0, want = now, raf = 0;
  function read() { const r = scene.getBoundingClientRect(); want = still ? 1 : Math.min(1, Math.max(0, -r.top / (r.height - innerHeight))); }
  function tick() { raf = 0; now += (want - now) * .2; if (Math.abs(want - now) < .0006) now = want; draw(now); if (now !== want) raf = requestAnimationFrame(tick); }
  const kick = () => { read(); if (!raf && now !== want) raf = requestAnimationFrame(tick); };
  const fresh = () => { colours(); layout(); read(); now = want; draw(now); };
  fresh(); addEventListener('scroll', kick, { passive: true });
  new ResizeObserver(fresh).observe(field);
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', fresh);
  document.fonts?.ready.then(fresh);

  // The recording loads when it is near, and always has a stop button.
  const v = $('demo'), b = $('play');
  if (v) {
    // On a phone, a closer view of the same recording
    if (matchMedia('(max-width: 600px)').matches) { v.poster = 'img/demo-phone.webp'; v.src = 'img/demo-phone.mp4'; }
    let chosen = false;
    const label = () => { b.textContent = v.paused ? 'Play recording' : 'Pause'; };
    b.onclick = () => { chosen = true; v.paused ? v.play() : v.pause(); };
    v.onplay = v.onpause = label;
    if (!still) new IntersectionObserver(es => es.forEach(e => { if (!e.isIntersecting) v.pause(); else if (!chosen) v.play().catch(() => {}); }), { threshold: .45 }).observe(v);
  }
})();
