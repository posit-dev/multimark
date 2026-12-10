// The homepage hero's animated backdrop: traces in the logo's geometry (level runs, verticals, the
// 2:3 diagonals of its m's and k, and the rounded corners of its u and t), drawn across a lattice
// by pens in the six output formats' colors, with signals running along them once they're done.
// They set out from the logo once it's drawn, and a click on the backdrop sends six out at once.
// In dark mode they glow. It's faint behind the logo, tagline and text, paused out of view, and
// still with reduced motion.
(() => {
  "use strict";

  const hero = document.querySelector(".gd-hero");
  if (!hero) return;
  const canvas = document.createElement("canvas");
  canvas.id = "mm-backdrop";
  canvas.setAttribute("aria-hidden", "true");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  hero.prepend(canvas);

  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const root = document.documentElement;
  const isDark = () =>
    root.classList.contains("quarto-dark") ||
    document.body.classList.contains("quarto-dark") ||
    root.getAttribute("data-bs-theme") === "dark";

  const rand = (lo, hi) => lo + Math.random() * (hi - lo);
  const randInt = (lo, hi) => Math.floor(rand(lo, hi + 1));
  const pick = (items) => items[(Math.random() * items.length) | 0];
  const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
  const smooth = (lo, hi, x) => {
    const k = clamp((x - lo) / (hi - lo), 0, 1);
    return k * k * (3 - 2 * k);
  };
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

  // The six formats' colors (HTML, LaTeX, man, CommonMark, XML, plain text, as in homepage.css)
  const THEMES = {
    light: {
      ink: [15, 23, 42],
      trail: 0.15,
      grid: 0.11,
      ring: 0.075,
      glow: 5,
      colors: [
        [225, 29, 72],
        [234, 88, 12],
        [202, 138, 4],
        [5, 150, 105],
        [2, 132, 199],
        [124, 58, 237],
      ],
    },
    dark: {
      ink: [230, 237, 243],
      trail: 0.14,
      grid: 0.1,
      ring: 0.085,
      glow: 14,
      colors: [
        [255, 92, 122],
        [255, 145, 71],
        [255, 210, 63],
        [61, 220, 151],
        [56, 189, 248],
        [167, 139, 250],
      ],
    },
  };
  const theme = () => (isDark() ? THEMES.dark : THEMES.light);

  /* ── The layout ───────────────────────────────────────────────────────────────────────────── */

  // The canvas's size (in CSS pixels); the logo and tagline's box in it, which is kept clear; and
  // the page's text over it, kept nearly so
  let W = 0;
  let H = 0;
  let dpr = 1;
  const focus = { left: 0, right: 0, top: 0, bottom: 0 };
  let texts = [];
  const TEXTS = [
    "#quarto-document-content > p:first-of-type",
    ".mm-cta",
    ".mm-stats",
    ".gd-homepage-sidebar",
  ];

  // The lattice the traces run on (its spacing, its origin, and the corners' radius, one spacing)
  let G = 26;
  let ox = 0;
  let oy = 0;
  const STEP = 4;
  const snapX = (x) => ox + Math.round((x - ox) / G) * G;
  const snapY = (y) => oy + Math.round((y - oy) / G) * G;

  const gap = (r, x, y) =>
    Math.hypot(Math.max(r.left - x, 0, x - r.right), Math.max(r.top - y, 0, y - r.bottom));
  const clearing = (x, y, over = 0.22) => {
    let k = 0.1 + 0.9 * smooth(0, 140, gap(focus, x, y));
    for (const r of texts) k = Math.min(k, over + (1 - over) * smooth(0, 80, gap(r, x, y)));
    return k;
  };

  // (A low-resolution mask of the clearing, laid over each frame, and the lattice's dots, drawn
  // once for each size and theme)
  const mask = document.createElement("canvas");
  const MASK = 8;
  const grid = document.createElement("canvas");
  let gridTheme = null;

  function layout() {
    const box = hero.getBoundingClientRect();
    const nav = document.getElementById("quarto-header");
    const navHeight = nav ? nav.offsetHeight : 0;
    const heroTop = box.top + window.scrollY;
    const top = navHeight - heroTop;
    const width = root.clientWidth;
    const height = Math.round(heroTop - navHeight + box.height + Math.min(420, window.innerHeight * 0.5));
    canvas.style.left = `${-box.left}px`;
    canvas.style.top = `${top}px`;
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;

    const parts = Array.from(hero.querySelectorAll(".mm-logo, .gd-hero-logo, .gd-hero-tagline"))
      .map((el) => el.getBoundingClientRect())
      .filter((r) => r.width > 0 && r.height > 0);
    if (parts.length > 0) {
      focus.left = Math.min(...parts.map((r) => r.left));
      focus.right = Math.max(...parts.map((r) => r.right));
      focus.top = Math.min(...parts.map((r) => r.top)) - box.top - top;
      focus.bottom = Math.max(...parts.map((r) => r.bottom)) - box.top - top;
    } else {
      focus.left = width * 0.3;
      focus.right = width * 0.7;
      focus.top = height * 0.15;
      focus.bottom = height * 0.45;
    }
    texts = TEXTS.map((selector) => document.querySelector(selector))
      .filter((el) => el !== null)
      .map((el) => el.getBoundingClientRect())
      .filter((r) => r.width > 0 && r.height > 0)
      .map((r) => ({
        left: r.left,
        right: r.right,
        top: r.top - box.top - top,
        bottom: r.bottom - box.top - top,
      }));

    const ratio = Math.min(2, window.devicePixelRatio || 1);
    const resized = Math.abs(width - W) > W * 0.1 || Math.abs(height - H) > H * 0.1;
    W = width;
    H = height;
    dpr = ratio;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);

    G = W < 720 ? 22 : 26;
    ox = (W / 2) % G;
    oy = (((focus.top + focus.bottom) / 2) % G + G) % G;

    mask.width = Math.ceil(W / MASK);
    mask.height = Math.ceil(H / MASK);
    const mctx = mask.getContext("2d");
    const image = mctx.createImageData(mask.width, mask.height);
    for (let j = 0; j < mask.height; j++) {
      for (let i = 0; i < mask.width; i++) {
        image.data[(j * mask.width + i) * 4 + 3] = Math.round(255 * clearing((i + 0.5) * MASK, (j + 0.5) * MASK));
      }
    }
    mctx.putImageData(image, 0, 0);
    gridTheme = null;
    return resized;
  }

  function paintGrid(th) {
    grid.width = canvas.width;
    grid.height = canvas.height;
    const g = grid.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.fillStyle = rgba(th.ink, th.grid);
    g.strokeStyle = rgba(th.ink, th.grid * 1.5);
    g.lineWidth = 1;
    g.beginPath();
    for (let x = ox, i = 0; x < W; x += G, i++) {
      for (let y = oy, j = 0; y < H; y += G, j++) {
        // (A cross at every sixth point, a dot at the rest)
        if (i % 6 === 0 && j % 6 === 0) {
          g.moveTo(x - 3.5, y);
          g.lineTo(x + 3.5, y);
          g.moveTo(x, y - 3.5);
          g.lineTo(x, y + 3.5);
        } else {
          g.fillRect(x - 0.75, y - 0.75, 1.5, 1.5);
        }
      }
    }
    g.stroke();
    gridTheme = th;
  }

  /* ── The traces ───────────────────────────────────────────────────────────────────────────── */

  // The directions a trace can take, as steps on the lattice, where it can turn next (corners
  // between level and upright runs are rounded, those into and out of diagonals are sharp, as in
  // the logo) and how many steps it runs before it turns
  const DIRS = {
    E: [1, 0],
    W: [-1, 0],
    N: [0, -1],
    S: [0, 1],
    NE: [2, -3],
    NW: [-2, -3],
    SE: [2, 3],
    SW: [-2, 3],
  };
  const NEXT = {
    E: ["N", "S", "NE", "SE", "N", "S"],
    W: ["N", "S", "NW", "SW", "N", "S"],
    N: ["E", "W"],
    S: ["E", "W"],
    NE: ["E"],
    SE: ["E"],
    NW: ["W"],
    SW: ["W"],
  };
  const RUNS = {
    E: [2, 9],
    W: [2, 9],
    N: [1, 4],
    S: [1, 4],
    NE: [1, 2],
    SE: [1, 2],
    NW: [1, 2],
    SW: [1, 2],
  };
  const upright = (d) => d.length === 1;

  // (Which trace has passed through each lattice cell, so that traces end where they meet)
  const cells = new Map();
  const cellKey = (x, y) => (Math.round((x - ox) / G) + 2048) * 4096 + Math.round((y - oy) / G) + 2048;
  const inFocus = (x, y) => {
    const pad = G * 0.9;
    return x > focus.left - pad && x < focus.right + pad && y > focus.top - pad && y < focus.bottom + pad;
  };

  // A route from a point in a direction, turning as it goes: its corners and the points of its
  // curves, and whether it ends on the canvas (where it gets a terminal dot)
  function route(x, y, dir, id, turns) {
    const pts = [x, y];
    let ended = true;
    let lastX = x;
    let lastY = y;
    let walked = 0;
    const ok = (nx, ny) => {
      if (nx < -G || nx > W + G || ny < -G || ny > H + G) {
        ended = false;
        return false;
      }
      if (inFocus(nx, ny)) return false;
      walked += 1;
      const owner = cells.get(cellKey(nx, ny));
      if (owner !== undefined && owner !== id && walked > 10) return false;
      lastX = nx;
      lastY = ny;
      return true;
    };
    for (let s = 0; s < turns; s++) {
      const [vx, vy] = DIRS[dir];
      const [lo, hi] = RUNS[dir];
      const k = randInt(lo, hi);
      const dx = vx * k * G;
      const dy = vy * k * G;
      const run = Math.hypot(dx, dy);
      const n = Math.max(1, Math.ceil(run / STEP));
      let clear = true;
      for (let i = 1; i <= n && clear; i++) clear = ok(x + (dx * i) / n, y + (dy * i) / n);
      pts.push(lastX, lastY);
      if (!clear) return { pts, ended };
      x += dx;
      y += dy;

      const next = pick(NEXT[dir]);
      if (upright(dir) && upright(next)) {
        const [h1x, h1y] = DIRS[dir];
        const [h2x, h2y] = DIRS[next];
        const turn = h1x * h2y - h1y * h2x;
        const cx = x - turn * G * h1y;
        const cy = y + turn * G * h1x;
        const a0 = Math.atan2(y - cy, x - cx);
        const m = Math.ceil((G * Math.PI) / 2 / STEP);
        for (let i = 1; i <= m; i++) {
          const a = a0 + (turn * Math.PI * i) / (2 * m);
          if (!ok(cx + G * Math.cos(a), cy + G * Math.sin(a))) return { pts, ended };
          pts.push(lastX, lastY);
        }
        x = lastX;
        y = lastY;
      }
      dir = next;
    }
    return { pts, ended };
  }

  let traces = [];
  let nextId = 1;
  let t = 0;

  function addTrace(x, y, dir, opts = {}) {
    const id = nextId++;
    const { pts, ended } = route(x, y, dir, id, opts.turns ?? randInt(3, 8));
    const n = pts.length / 2;
    const cum = new Float32Array(n);
    for (let i = 1; i < n; i++) {
      cum[i] = cum[i - 1] + Math.hypot(pts[2 * i] - pts[2 * i - 2], pts[2 * i + 1] - pts[2 * i - 1]);
    }
    const L = cum[n - 1];
    if (L < G * (opts.min ?? 3)) return null;
    // (Its cells, so that later traces stop where they meet it)
    const own = [];
    for (let i = 1; i < n; i++) {
      const x0 = pts[2 * i - 2];
      const y0 = pts[2 * i - 1];
      const len = cum[i] - cum[i - 1];
      const k = Math.max(1, Math.ceil(len / G));
      for (let j = 0; j <= k; j++) {
        const key = cellKey(x0 + ((pts[2 * i] - x0) * j) / k, y0 + ((pts[2 * i + 1] - y0) * j) / k);
        if (!cells.has(key)) {
          cells.set(key, id);
          own.push(key);
        }
      }
    }
    const width = opts.width ?? pick([1.25, 1.25, 1.75, 1.75, 2.5]);
    const trace = {
      id,
      pts,
      cum,
      L,
      ended,
      own,
      width,
      color: opts.color ?? randInt(0, 5),
      speed: opts.speed ?? rand(150, 240),
      head: opts.head ?? 0,
      tail: 0,
      hold: opts.hold ?? rand(3.5, 8),
      done: null,
      pulses: [],
      nextPulse: 0,
      flash: -10,
    };
    if (trace.head >= L) {
      trace.head = L;
      trace.done = t - rand(0, trace.hold * 0.6);
    }
    traces.push(trace);
    return trace;
  }

  function removeTrace(trace) {
    for (const key of trace.own) if (cells.get(key) === trace.id) cells.delete(key);
  }

  // Where new traces come from: out of the logo's sides, in from the page's edges, or anywhere
  function fromLogo(opts) {
    const pad = G * 0.9 + G;
    const side = Math.random();
    if (side < 0.4) {
      return addTrace(snapX(focus.right + pad), snapY(rand(focus.top, focus.bottom)), "E", opts);
    }
    if (side < 0.8) {
      return addTrace(snapX(focus.left - pad), snapY(rand(focus.top, focus.bottom)), "W", opts);
    }
    return addTrace(snapX(rand(focus.left, focus.right)), snapY(focus.bottom + pad), "S", opts);
  }

  function fromEdge(opts) {
    const side = Math.random();
    if (side < 0.4) return addTrace(snapX(-G * 0.5), snapY(rand(0, H * 0.8)), "E", opts);
    if (side < 0.8) return addTrace(snapX(W + G * 0.5), snapY(rand(0, H * 0.8)), "W", opts);
    return addTrace(snapX(rand(0, W)), snapY(0), "S", opts);
  }

  function fromAnywhere(opts) {
    const x = snapX(rand(0, W));
    const y = snapY(rand(0, H * 0.85));
    if (inFocus(x, y)) return null;
    return addTrace(x, y, pick(["E", "W", "N", "S"]), opts);
  }

  function spawn(opts) {
    const r = Math.random();
    return (r < 0.4 ? fromLogo : r < 0.7 ? fromEdge : fromAnywhere)(opts);
  }

  const target = () => clamp(Math.round((W * H) / 36000), 10, 40);
  let nextSpawn = 0;
  let launch = Infinity;
  let ripples = [];

  function initTraces(still) {
    for (const trace of traces) removeTrace(trace);
    traces = [];
    cells.clear();
    ripples = [];
    if (still) {
      for (let k = 0; k < target() * 3 && traces.length < target(); k++) spawn({ head: Infinity });
      return;
    }
    // (A few under way, and a burst out of the logo once it's drawn, or in a moment if it isn't)
    for (let k = 0; k < target() * 2 && traces.length < Math.round(target() * 0.4); k++) {
      const trace = spawn({});
      if (trace) trace.head = rand(0.2, 1) * trace.L;
    }
    launch = t + 3;
  }
  hero.addEventListener("mm:logo-drawn", () => {
    launch = t;
  });

  function burst(x, y, dirs, opts) {
    dirs.forEach((dir, k) => addTrace(x, y, dir, { color: k % 6, min: 2, ...opts }));
  }

  /* ── Each frame ───────────────────────────────────────────────────────────────────────────── */

  function update(dt) {
    if (t >= launch) {
      launch = Infinity;
      for (let k = 0; k < 12; k++) {
        fromLogo({ color: k % 6, speed: rand(240, 320), width: pick([1.75, 2.5]), turns: randInt(4, 8) });
      }
    }
    if (t >= nextSpawn && traces.length < target()) {
      spawn({});
      nextSpawn = t + rand(0.15, 0.5);
    }
    for (const trace of traces) {
      if (trace.done === null) {
        trace.head = Math.min(trace.L, trace.head + trace.speed * dt);
        if (trace.head >= trace.L) {
          trace.done = t;
          trace.flash = t;
          trace.nextPulse = t + rand(0.2, 1.5);
        }
      } else if (t - trace.done > trace.hold) {
        trace.tail = Math.min(trace.L, trace.tail + trace.speed * 1.4 * dt);
      } else if (t >= trace.nextPulse && trace.L > G * 5) {
        trace.pulses.push({ s: 0, speed: rand(260, 460), len: rand(28, 60) });
        trace.nextPulse = t + rand(0.9, 3.2);
      }
      for (const pulse of trace.pulses) {
        const before = pulse.s;
        pulse.s += pulse.speed * dt;
        if (before < trace.L && pulse.s >= trace.L) trace.flash = t;
      }
      trace.pulses = trace.pulses.filter((pulse) => pulse.s - pulse.len < trace.L);
    }
    traces = traces.filter((trace) => {
      if (trace.tail < trace.L) return true;
      removeTrace(trace);
      return false;
    });
    ripples = ripples.filter((ripple) => t - ripple.t < 0.9);
  }

  // (The point at a distance along a trace, and the path of a stretch of it)
  function at(trace, s) {
    const { pts, cum } = trace;
    const n = cum.length;
    if (s <= 0) return [pts[0], pts[1]];
    if (s >= cum[n - 1]) return [pts[2 * n - 2], pts[2 * n - 1]];
    let lo = 0;
    let hi = n - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (cum[mid] < s) lo = mid;
      else hi = mid;
    }
    const k = (s - cum[lo]) / (cum[hi] - cum[lo] || 1);
    return [pts[2 * lo] + (pts[2 * hi] - pts[2 * lo]) * k, pts[2 * lo + 1] + (pts[2 * hi + 1] - pts[2 * lo + 1]) * k];
  }

  function stretch(trace, s0, s1) {
    s0 = Math.max(0, s0);
    s1 = Math.min(trace.L, s1);
    if (s1 - s0 < 0.5) return false;
    const { pts, cum } = trace;
    const p0 = at(trace, s0);
    ctx.beginPath();
    ctx.moveTo(p0[0], p0[1]);
    for (let i = 1; i < cum.length && cum[i] < s1; i++) {
      if (cum[i] > s0) ctx.lineTo(pts[2 * i], pts[2 * i + 1]);
    }
    const p1 = at(trace, s1);
    ctx.lineTo(p1[0], p1[1]);
    return true;
  }

  function drawRings(th) {
    const cx = (focus.left + focus.right) / 2;
    const cy = (focus.top + focus.bottom) / 2;
    const r = Math.max(180, (focus.right - focus.left) / 2 + 60);
    ctx.save();
    ctx.translate(cx, cy);
    ctx.strokeStyle = rgba(th.ink, th.ring);
    ctx.lineWidth = 1;
    ctx.setLineDash([1.5, 8]);
    ctx.lineDashOffset = -t * 5;
    ctx.beginPath();
    ctx.arc(0, 0, r, 0, 2 * Math.PI);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.lineWidth = 1.5;
    for (let k = 0; k < 3; k++) {
      const a = t * 0.045 + (k * 2 * Math.PI) / 3;
      ctx.beginPath();
      ctx.arc(0, 0, r + 30, a, a + 0.5 + k * 0.18);
      ctx.stroke();
    }
    ctx.lineWidth = 1;
    ctx.beginPath();
    const turn = -t * 0.018;
    for (let k = 0; k < 144; k++) {
      const a = turn + (k * Math.PI) / 72;
      const len = k % 12 === 0 ? 11 : 4;
      const c = Math.cos(a);
      const s = Math.sin(a);
      ctx.moveTo(c * (r + 56), s * (r + 56));
      ctx.lineTo(c * (r + 56 + len), s * (r + 56 + len));
    }
    ctx.stroke();
    ctx.restore();
  }

  let pointer = null;

  function draw() {
    const th = theme();
    if (gridTheme !== th) paintGrid(th);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalCompositeOperation = "source-over";
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(grid, 0, 0);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    drawRings(th);

    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    const HOT = 110;
    for (const trace of traces) {
      const fade = trace.done === null ? 1 : 1 - smooth(trace.hold - 0.4, trace.hold + trace.L / (trace.speed * 1.4), t - trace.done) * 0.4;
      const alpha = th.trail * (2.2 / (trace.width + 0.9)) * 1.4 * fade;
      ctx.lineWidth = trace.width;
      ctx.strokeStyle = rgba(th.ink, alpha);
      if (stretch(trace, trace.tail, trace.head)) ctx.stroke();

      const color = th.colors[trace.color];
      // (The terminals: a ring where it starts, a dot where it ends)
      if (trace.tail === 0) {
        const [x, y] = at(trace, 0);
        ctx.beginPath();
        ctx.arc(x, y, trace.width + 1.8, 0, 2 * Math.PI);
        ctx.stroke();
      }
      if (trace.done !== null && trace.ended) {
        const [x, y] = at(trace, trace.L);
        const lit = 1 - smooth(0, 0.8, t - trace.flash);
        ctx.fillStyle = lit > 0 ? rgba(color, Math.max(alpha * 2, lit)) : rgba(th.ink, alpha * 2);
        ctx.beginPath();
        ctx.arc(x, y, trace.width * 1.3 + 1.6 + lit * 1.5, 0, 2 * Math.PI);
        ctx.fill();
      }

      // (While it's drawn: the stretch behind the pen, in its color, and the pen)
      if (trace.done === null) {
        const chunks = 6;
        for (let c = 0; c < chunks; c++) {
          const s0 = trace.head - HOT + (HOT * c) / chunks;
          if (stretch(trace, Math.max(trace.tail, s0), s0 + HOT / chunks + 0.5)) {
            ctx.strokeStyle = rgba(color, (0.85 * (c + 1)) / chunks);
            ctx.stroke();
          }
        }
        const [x, y] = at(trace, trace.head);
        ctx.save();
        ctx.shadowColor = rgba(color, 0.9);
        ctx.shadowBlur = th.glow;
        ctx.fillStyle = rgba(color, 1);
        ctx.beginPath();
        ctx.arc(x, y, trace.width + 1.4, 0, 2 * Math.PI);
        ctx.fill();
        ctx.restore();
      }

      // (The signals along it)
      if (trace.pulses.length > 0) {
        ctx.save();
        ctx.shadowColor = rgba(color, 0.9);
        ctx.shadowBlur = th.glow;
        ctx.lineWidth = trace.width + 1;
        for (const pulse of trace.pulses) {
          for (let c = 0; c < 3; c++) {
            const s0 = pulse.s - pulse.len + (pulse.len * c) / 3;
            if (stretch(trace, Math.max(trace.tail, s0), s0 + pulse.len / 3 + 0.5)) {
              ctx.strokeStyle = rgba(color, 0.3 + 0.35 * c);
              ctx.stroke();
            }
          }
        }
        ctx.restore();
      }
    }

    // The pointer's lens over the lattice
    if (pointer) {
      const R = 130;
      const i0 = Math.ceil((pointer.x - R - ox) / G);
      const j0 = Math.ceil((pointer.y - R - oy) / G);
      for (let i = i0; ox + i * G <= pointer.x + R; i++) {
        for (let j = j0; oy + j * G <= pointer.y + R; j++) {
          const x = ox + i * G;
          const y = oy + j * G;
          const k = 1 - smooth(0, R, Math.hypot(x - pointer.x, y - pointer.y));
          if (k <= 0) continue;
          ctx.fillStyle = rgba(th.colors[(((i + j) % 6) + 6) % 6], 0.6 * k);
          ctx.beginPath();
          ctx.arc(x, y, 0.8 + 1.4 * k, 0, 2 * Math.PI);
          ctx.fill();
        }
      }
    }

    for (const ripple of ripples) {
      const k = (t - ripple.t) / 0.9;
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = rgba(th.ink, 0.35 * (1 - k));
      ctx.beginPath();
      ctx.arc(ripple.x, ripple.y, 6 + 70 * Math.sqrt(k), 0, 2 * Math.PI);
      ctx.stroke();
    }

    // (Faint behind the logo, tagline and text)
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalCompositeOperation = "destination-in";
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(mask, 0, 0, canvas.width, canvas.height);
    ctx.globalCompositeOperation = "source-over";
  }

  /* ── Running it ───────────────────────────────────────────────────────────────────────────── */

  let ready = false;
  let still = false;
  let inView = true;
  let raf = 0;
  let last = 0;
  const running = () => raf !== 0;
  const live = () => ready && !still && inView && !document.hidden;

  function frame(now) {
    raf = 0;
    const dt = Math.min(0.05, Math.max(0, (now - last) / 1000));
    last = now;
    t += dt;
    update(dt);
    draw();
    if (live()) raf = requestAnimationFrame(frame);
  }

  function start() {
    if (ready && still !== motion.matches) {
      still = motion.matches;
      initTraces(still);
    }
    if (live()) {
      if (!running()) {
        last = performance.now();
        raf = requestAnimationFrame(frame);
      }
    } else {
      cancelAnimationFrame(raf);
      raf = 0;
      if (ready) draw();
    }
  }

  let pending = 0;
  function refit() {
    cancelAnimationFrame(pending);
    pending = requestAnimationFrame(() => {
      const resized = layout();
      if (resized || !ready) {
        still = motion.matches;
        initTraces(still);
      }
      ready = true;
      canvas.classList.add("mm-on");
      if (!running()) draw();
      start();
    });
  }

  window.addEventListener(
    "pointermove",
    (event) => {
      if (event.pointerType !== "mouse") return;
      const r = canvas.getBoundingClientRect();
      const x = event.clientX - r.left;
      const y = event.clientY - r.top;
      pointer = x >= 0 && x <= r.width && y >= 0 && y <= r.height * 0.8 ? { x, y } : null;
    },
    { passive: true },
  );
  document.addEventListener("pointerleave", () => {
    pointer = null;
  });

  // A click on the backdrop (not on a link, a button, code or the logo) sends out six traces,
  // one in each format's color
  document.addEventListener("pointerdown", (event) => {
    if (!ready || still || event.button !== 0) return;
    if (event.target.closest("a, button, input, select, textarea, label, summary, pre, code, .cell, .mm-cta, .mm-stats, svg, img")) return;
    const r = canvas.getBoundingClientRect();
    const x = event.clientX - r.left;
    const y = event.clientY - r.top;
    if (x < 0 || x > r.width || y < 0 || y > r.height * 0.8) return;
    const sx = snapX(x);
    const sy = snapY(y);
    if (inFocus(sx, sy)) return;
    ripples.push({ x: sx, y: sy, t });
    burst(sx, sy, ["E", "W", "N", "S", pick(["NE", "SE"]), pick(["NW", "SW"])], {
      speed: rand(300, 380),
      width: 2,
      hold: rand(2.5, 4),
      turns: randInt(3, 6),
    });
    if (!running()) start();
  });

  refit();
  if ("ResizeObserver" in window) new ResizeObserver(refit).observe(hero);
  window.addEventListener("resize", refit);
  motion.addEventListener("change", start);
  document.addEventListener("visibilitychange", start);
  if ("IntersectionObserver" in window) {
    new IntersectionObserver((entries) => {
      inView = entries[entries.length - 1].isIntersecting;
      start();
    }).observe(canvas);
  }
  // (A theme's toggle: redrawn at once, if it's still)
  const redraw = () => {
    if (ready && !running()) draw();
  };
  new MutationObserver(redraw).observe(root, { attributes: true, attributeFilter: ["class", "data-bs-theme"] });
  new MutationObserver(redraw).observe(document.body, { attributes: true, attributeFilter: ["class"] });
})();
