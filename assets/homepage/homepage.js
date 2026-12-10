// The homepage's showcase: the logo drawn stroke by stroke, the tagline set letter by letter,
// sections that rise into view, the stats counted up, the race, the tree walked node by node,
// the terminal typed out, and the install command's copy button. (The playground is prism.js's,
// the backdrop backdrop.js's.) With reduced motion, everything is shown in place at once.
(() => {
  "use strict";

  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const FORMATS = ["html", "latex", "man", "commonmark", "xml", "plaintext"];
  const NS = "http://www.w3.org/2000/svg";

  const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
  const inOut = (k) => (k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2);
  const out = (k) => 1 - (1 - k) ** 3;
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const svg = (tag, attrs = {}) => {
    const el = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, String(value));
    return el;
  };
  const spectrum = (gradient) => {
    FORMATS.forEach((name, i) => {
      const stop = svg("stop", { offset: i / 5 });
      stop.style.stopColor = `var(--mm-${name})`;
      gradient.append(stop);
    });
    return gradient;
  };

  // Things to do as an element comes into view (once, or each time it comes and goes)
  const watch = (el, enter, leave = null, options = { threshold: 0.2 }) => {
    if (!("IntersectionObserver" in window)) {
      enter();
      return;
    }
    const io = new IntersectionObserver((entries) => {
      const seen = entries[entries.length - 1].isIntersecting;
      if (seen) {
        enter();
        if (!leave) io.disconnect();
      } else if (leave) {
        leave();
      }
    }, options);
    io.observe(el);
  };

  function copy(button, text) {
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(text).then(() => {
      const icon = button.querySelector("i");
      if (icon) icon.className = "bi bi-clipboard-check";
      button.classList.add("mm-copied");
      setTimeout(() => {
        if (icon) icon.className = "bi bi-clipboard";
        button.classList.remove("mm-copied");
      }, 1600);
    });
  }

  /* ── The logo ─────────────────────────────────────────────────────────────────────────────── */

  // The wordmark's strokes, in the picture's coordinates, left to right (the dot of its i apart)
  const LOGO = [
    "M64,194 L132,92 L166,92 L234,194",
    "M193,128 L216,92 L252,92 L318,193",
    "M348,92 V168 A25,25 0 0 0 373,193 H475 A25,25 0 0 0 500,168 V94",
    "M544,60 V192",
    "M588,60 V169 A24,24 0 0 0 612,193 H657",
    "M588,92 H654",
    "M690,108 V192",
    "M722,193 L790,92 L824,92 L892,194",
    "M851,128 L874,92 L909,92 L976,193",
    "M1006,92 H1157 V164 A29,29 0 0 1 1128,193 H1006 V160 L1089,93",
    "M1200,192 V122 A30,30 0 0 1 1230,92 H1318",
    "M1352,60 V192",
    "M1352,92 L1505,193",
    "M1506,92 L1438,143",
  ];
  const SEG = 70;

  function logo(hero) {
    const img = hero.querySelector("img.gd-hero-logo");
    if (!img) return;
    const art = svg("svg", { class: "mm-logo", viewBox: "0 0 1584 256", role: "img", "aria-label": "multimark" });
    const defs = svg("defs");
    defs.append(spectrum(svg("linearGradient", { id: "mm-logo-spectrum", gradientUnits: "userSpaceOnUse", x1: 64, y1: 0, x2: 1506, y2: 0 })));
    // (The lettering's guides: its ascender, x-height and baseline)
    const guides = svg("g", { class: "mm-logo-guides" });
    for (const y of [60, 92, 193]) guides.append(svg("line", { x1: 20, x2: 1564, y1: y, y2: y }));
    const ink = svg("g", { class: "mm-logo-ink" });
    const pulse = svg("g", { class: "mm-logo-pulse" });
    const pens = svg("g", { class: "mm-logo-pens" });
    const dot = svg("circle", { class: "mm-logo-dot", cx: 690, cy: 60, r: 7.5 });
    art.append(defs, guides, ink, pulse, pens, dot);
    const strokes = LOGO.map((d, i) => {
      const stroke = { ink: svg("path", { d }), pulse: svg("path", { d }), pen: svg("circle", { r: 10 }), len: 0 };
      stroke.pen.style.fill = `var(--mm-${FORMATS[i % 6]})`;
      stroke.pen.style.opacity = "0";
      ink.append(stroke.ink);
      pulse.append(stroke.pulse);
      pens.append(stroke.pen);
      return stroke;
    });
    hero.insertBefore(art, img);
    hero.classList.add("mm-logo-live");
    for (const stroke of strokes) {
      stroke.len = stroke.ink.getTotalLength();
      stroke.ink.style.strokeDasharray = `${stroke.len} ${stroke.len + 1}`;
      stroke.ink.style.strokeDashoffset = String(stroke.len);
      stroke.pulse.style.strokeDasharray = `${SEG} ${stroke.len + SEG}`;
      stroke.pulse.style.strokeDashoffset = String(SEG);
    }
    guides.style.transformBox = "fill-box";
    guides.style.transformOrigin = "center";
    dot.style.transformBox = "fill-box";
    dot.style.transformOrigin = "center";

    // Drawing it (pens leading the ink, a spark of the spectrum at each pen) or sending a signal
    // through the finished strokes
    let raf = 0;
    let busy = false;
    function run(drawing) {
      cancelAnimationFrame(raf);
      busy = true;
      const plan = strokes.map((stroke, i) =>
        drawing ? { delay: 180 + i * 78, dur: 300 + stroke.len * 0.72 } : { delay: i * 42, dur: 240 + stroke.len * 0.5 },
      );
      const end = Math.max(...plan.map((p) => p.delay + p.dur));
      if (drawing) {
        dot.style.opacity = "0";
        guides.animate(
          [
            { transform: "scaleX(0)", opacity: 0 },
            { transform: "scaleX(1)", opacity: 1, offset: 0.3 },
            { transform: "scaleX(1)", opacity: 1, offset: 0.75 },
            { transform: "scaleX(1)", opacity: 0.45 },
          ],
          { duration: end + 400, easing: "ease-out", fill: "both" },
        );
      }
      const t0 = performance.now();
      const tick = (now) => {
        const ms = now - t0;
        strokes.forEach((stroke, i) => {
          const k = clamp((ms - plan[i].delay) / plan[i].dur, 0, 1);
          const e = inOut(k);
          if (drawing) {
            stroke.ink.style.strokeDashoffset = String(stroke.len * (1 - e));
            stroke.pulse.style.strokeDashoffset = String(SEG - stroke.len * e);
            stroke.pulse.style.opacity = String(1 - clamp((ms - plan[i].delay - plan[i].dur) / 260, 0, 1));
            if (k > 0 && k < 1) {
              const p = stroke.ink.getPointAtLength(stroke.len * e);
              stroke.pen.setAttribute("cx", p.x);
              stroke.pen.setAttribute("cy", p.y);
              stroke.pen.style.opacity = "1";
            } else {
              stroke.pen.style.opacity = "0";
            }
          } else {
            stroke.pulse.style.opacity = "1";
            stroke.pulse.style.strokeDashoffset = String(SEG - (stroke.len + SEG) * e);
          }
        });
        if (drawing && ms >= end - 120 && dot.style.opacity === "0") {
          dot.style.opacity = "1";
          dot.animate([{ transform: "scale(0)" }, { transform: "scale(1.9)" }, { transform: "scale(1)" }], {
            duration: 480,
            easing: "ease-out",
          });
        }
        if (ms < end + 300) {
          raf = requestAnimationFrame(tick);
          return;
        }
        busy = false;
        if (drawing) hero.dispatchEvent(new CustomEvent("mm:logo-drawn", { bubbles: true }));
      };
      raf = requestAnimationFrame(tick);
    }

    run(true);
    art.addEventListener("click", () => run(true));
    art.addEventListener("pointerenter", () => {
      if (!busy) run(false);
    });
    // (And now and then, while it's in view, a signal on its own)
    let seen = true;
    watch(hero, () => (seen = true), () => (seen = false), { threshold: 0 });
    setInterval(() => {
      if (seen && !busy && !document.hidden) run(false);
    }, 7000);
  }

  // The tagline, set letter by letter, each letter arriving in a color of the spectrum
  function tagline(hero) {
    const line = hero.querySelector(".gd-hero-tagline");
    if (!line) return;
    const text = line.textContent.trim();
    const letters = text.replace(/\s+/g, "").length;
    const said = document.createElement("span");
    said.className = "visually-hidden";
    said.textContent = text;
    line.replaceChildren(said);
    let i = 0;
    text.split(/\s+/).forEach((word, w) => {
      if (w > 0) line.append(" ");
      const span = document.createElement("span");
      span.className = "mm-word";
      span.setAttribute("aria-hidden", "true");
      for (const ch of word) {
        const char = document.createElement("span");
        char.className = "mm-char";
        char.textContent = ch;
        char.style.setProperty("--d", String(900 + i * 15));
        char.style.setProperty("--mm-c", `var(--mm-${FORMATS[Math.floor((i / letters) * 6)]})`);
        span.append(char);
        i += 1;
      }
      line.append(span);
    });
    requestAnimationFrame(() => requestAnimationFrame(() => line.classList.add("mm-typed")));
  }

  /* ── Sections ─────────────────────────────────────────────────────────────────────────────── */

  // Each section's eyebrow: its number, a stroke from the logo (the top of an m) and its subject
  function eyebrows() {
    let n = 0;
    for (const section of document.querySelectorAll("section.mm-heading")) {
      const heading = section.querySelector(":scope > h2");
      if (!heading) continue;
      n += 1;
      const brow = document.createElement("div");
      brow.className = "mm-eyebrow";
      brow.setAttribute("aria-hidden", "true");
      brow.innerHTML =
        `<span class="mm-eyebrow-num">${String(n).padStart(2, "0")}</span>` +
        '<svg viewBox="0 0 46 12"><path d="M1 11H12L18 2H28L34 11H45"/></svg><span></span>';
      brow.lastChild.textContent = section.dataset.eyebrow || "";
      section.insertBefore(brow, heading);
    }
  }

  // Rising into place: the lead, the calls to action and the stats first, then each section's
  // parts (and each feature card) as they come into view
  const hooks = new WeakMap();
  function rise() {
    if (still || !("IntersectionObserver" in window)) return;
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          entry.target.classList.add("mm-in");
          io.unobserve(entry.target);
          const hook = hooks.get(entry.target);
          if (hook) hook();
        }
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.08 },
    );
    const arm = (el, delay) => {
      el.classList.add("mm-rise");
      el.style.setProperty("--mm-delay", String(delay));
      io.observe(el);
    };
    const content = document.getElementById("quarto-document-content");
    const lead = content && content.querySelector(":scope > p");
    [lead, document.querySelector(".mm-cta"), document.querySelector(".mm-stats")].forEach((el, i) => {
      if (el) arm(el, 250 + i * 110);
    });
    for (const section of document.querySelectorAll("section.mm-heading")) {
      section.classList.add("mm-armed");
      let k = 0;
      for (const child of section.children) {
        if (child.classList.contains("mm-cards")) {
          Array.from(child.children).forEach((card, j) => arm(card, (j % 3) * 90));
        } else {
          arm(child, Math.min(k, 4) * 80);
          k += 1;
        }
      }
    }
    window.addEventListener("beforeprint", () => {
      for (const el of document.querySelectorAll(".mm-rise")) el.classList.add("mm-in");
    });
  }

  /* ── The stats ────────────────────────────────────────────────────────────────────────────── */

  function stats() {
    const bar = document.querySelector(".mm-stats");
    if (!bar || still) return;
    const nums = Array.from(bar.querySelectorAll(".mm-stat-num[data-count]")).map((el) => ({
      el,
      to: Number(el.dataset.count),
      from: Number(el.dataset.from || 0),
      prefix: el.dataset.prefix || "",
      suffix: el.dataset.suffix || "",
    }));
    const show = (n, v) => {
      n.el.textContent = n.prefix + Math.round(v).toLocaleString("en-US") + n.suffix;
    };
    for (const n of nums) show(n, n.from);
    bar.style.setProperty("--mm-drawn", "0");
    watch(bar, () => {
      bar.style.setProperty("--mm-drawn", "1");
      const t0 = performance.now() + 450;
      const tick = (now) => {
        const k = clamp((now - t0) / 1600, 0, 1);
        for (const n of nums) show(n, n.from + (n.to - n.from) * out(k));
        if (k < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
  }

  /* ── The race ─────────────────────────────────────────────────────────────────────────────── */

  // Every library sets off together, its bar growing with the clock until it's done, so the bars
  // end in proportion to the times (as they're drawn without the script)
  function race() {
    const box = document.querySelector(".mm-race");
    if (!box) return;
    const replay = box.querySelector(".mm-race-replay");
    if (still) {
      if (replay) replay.hidden = true;
      return;
    }
    const clock = box.querySelector(".mm-race-clock");
    const lanes = Array.from(box.querySelectorAll(".mm-lane")).map((el) => ({
      el,
      us: Number(el.dataset.us),
      fill: el.querySelector(".mm-lane-fill"),
      time: el.querySelector(".mm-lane-time"),
    }));
    const fastest = Math.min(...lanes.map((lane) => lane.us));
    const slowest = Math.max(...lanes.map((lane) => lane.us));
    const scale = Number(box.dataset.scale || 1000);
    const fmt = (us) =>
      `${us.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} µs`;
    let raf = 0;

    function reset() {
      for (const lane of lanes) {
        lane.fill.style.setProperty("--p", "0");
        lane.el.classList.remove("mm-done");
        lane.time.textContent = fmt(0);
      }
      clock.textContent = fmt(0);
    }

    function go() {
      cancelAnimationFrame(raf);
      reset();
      const t0 = performance.now() + 300;
      const tick = (now) => {
        const us = clamp(((now - t0) * 1000) / scale, 0, slowest);
        clock.textContent = fmt(us);
        for (const lane of lanes) {
          lane.fill.style.setProperty("--p", (Math.min(us, lane.us) / slowest).toFixed(5));
          if (us >= lane.us) {
            if (!lane.el.classList.contains("mm-done")) {
              lane.el.classList.add("mm-done");
              lane.time.innerHTML =
                fmt(lane.us) +
                (lane.us === fastest ? "" : ` <span class="mm-x">${(lane.us / fastest).toFixed(1)}×</span>`);
            }
          } else {
            lane.time.textContent = fmt(us);
          }
        }
        if (us < slowest) raf = requestAnimationFrame(tick);
      };
      raf = requestAnimationFrame(tick);
    }

    reset();
    watch(box, go, null, { threshold: 0.5 });
    if (replay) replay.addEventListener("click", go);
  }

  /* ── The tree ─────────────────────────────────────────────────────────────────────────────── */

  const KINDS = {
    document: "var(--mm-ink)",
    heading: "var(--mm-html)",
    paragraph: "var(--mm-latex)",
    emph: "var(--mm-man)",
    strong: "var(--mm-man)",
    text: "var(--mm-commonmark)",
    code: "var(--mm-xml)",
    link: "var(--mm-xml)",
    math: "var(--mm-plaintext)",
  };

  function tree() {
    const box = document.querySelector(".mm-tree");
    const source = box && box.querySelector(".mm-tree-data");
    if (!source) return;
    const data = JSON.parse(source.textContent);
    const ROW = 30;
    const INDENT = 24;
    const PAD = 6;
    const trim = (s) => (s.length > 22 ? `${s.slice(0, 21)}…` : s);

    const art = svg("svg", { "aria-hidden": "true" });
    const links = svg("g");
    const rows = svg("g");
    const walker = svg("circle", { class: "mm-tree-walker", r: 4.5 });
    art.append(links, rows, walker);
    let width = 0;
    const nodes = data.nodes.map((node, i) => {
      const x = PAD + node.depth * INDENT;
      const y = PAD + i * ROW + ROW / 2;
      const detail = trim(node.detail || "");
      const w = 26 + node.type.length * 7.3 + (detail ? 8 + detail.length * 6.7 : 0);
      width = Math.max(width, x + w + PAD);
      const g = svg("g", { class: "mm-tree-node" });
      const color = KINDS[node.type] || "var(--mm-accent)";
      g.style.setProperty("--mm-c", color);
      g.append(
        svg("rect", { x, y: y - 11, width: w, height: 22, rx: 7 }),
        svg("circle", { class: "mm-tree-tick", cx: x + 10, cy: y, r: 3 }),
      );
      const type = svg("text", { class: "mm-tree-type", x: x + 19, y: y + 4 });
      type.textContent = node.type;
      g.append(type);
      if (detail) {
        const more = svg("text", { class: "mm-tree-detail", x: x + 19 + node.type.length * 7.3 + 8, y: y + 4 });
        more.textContent = detail;
        g.append(more);
      }
      rows.append(g);
      if (node.parent >= 0) {
        const px = PAD + data.nodes[node.parent].depth * INDENT + 10;
        const py = PAD + node.parent * ROW + ROW / 2 + 11;
        links.append(svg("path", { class: "mm-tree-link", d: `M${px},${py} V${y - 7} A7,7 0 0 0 ${px + 7},${y} H${x}` }));
      }
      return { g, x: x + 10, y, type: node.type, color };
    });
    const height = PAD * 2 + nodes.length * ROW;
    art.setAttribute("viewBox", `0 0 ${Math.ceil(width)} ${height}`);
    art.style.maxWidth = `${Math.ceil(width)}px`;
    const badge = document.createElement("span");
    badge.className = "mm-tree-event";
    badge.setAttribute("aria-hidden", "true");
    const fallback = box.querySelector(".mm-tree-fallback");
    if (fallback) fallback.remove();
    box.append(art, badge);

    const place = (node) => {
      walker.style.transform = `translate(${node.x}px, ${node.y}px)`;
    };
    place(nodes[0]);
    if (still) {
      badge.hidden = true;
      walker.style.display = "none";
      return;
    }
    walker.style.transition = "transform 0.38s cubic-bezier(0.2, 0.8, 0.2, 1)";

    // The walk, an event at a time, with the printout above it keeping pace
    const printout = box.closest(".mm-ast")?.querySelector(".cell-output-stdout pre");
    const code = printout && printout.querySelector("code");
    let lines = [];
    if (code && code.textContent.trim().split("\n").length === data.events.length) {
      lines = code.textContent
        .trim()
        .split("\n")
        .map((text) => {
          const line = document.createElement("span");
          line.className = "mm-console-line";
          line.textContent = text;
          return line;
        });
      code.replaceChildren(...lines);
    }

    let step = -1;
    let timer = 0;
    let walking = false;
    function reset() {
      for (const node of nodes) node.g.classList.remove("mm-on", "mm-left");
      for (const line of lines) line.classList.add("mm-wait");
      for (const line of lines) line.classList.remove("mm-now");
      if (printout) printout.scrollTop = 0;
      place(nodes[0]);
      badge.innerHTML = "<b>walk()</b>";
      badge.style.setProperty("--mm-c", "var(--mm-accent)");
    }
    function show(k) {
      const [event, index] = data.events[k];
      const node = nodes[index];
      node.g.classList.toggle("mm-on", event === "enter");
      node.g.classList.toggle("mm-left", event !== "enter");
      place(node);
      badge.innerHTML = `<b>${event}</b> ${node.type}`;
      badge.style.setProperty("--mm-c", node.color);
      const line = lines[k];
      if (line) {
        if (k > 0) lines[k - 1].classList.remove("mm-now");
        line.classList.remove("mm-wait");
        line.classList.add("mm-now");
        line.style.setProperty("--mm-c", node.color);
        const a = line.getBoundingClientRect();
        const b = printout.getBoundingClientRect();
        const over = a.bottom - (b.bottom - parseFloat(getComputedStyle(printout).paddingBottom));
        if (over > 0) printout.scrollTop += over;
      }
    }
    function next() {
      step += 1;
      if (step >= data.events.length) {
        timer = setTimeout(() => {
          reset();
          step = -1;
          timer = setTimeout(next, 700);
        }, 2600);
        return;
      }
      show(step);
      timer = setTimeout(next, 640);
    }
    reset();
    watch(
      box,
      () => {
        if (walking) return;
        walking = true;
        timer = setTimeout(next, 500);
      },
      () => {
        walking = false;
        clearTimeout(timer);
      },
      { threshold: 0.35 },
    );
  }

  /* ── The feature cards ────────────────────────────────────────────────────────────────────── */

  function cards() {
    const icons = document.querySelectorAll(".mm-card .mm-icon");
    if (icons.length === 0) return;
    const defs = svg("svg", { width: 0, height: 0, "aria-hidden": "true" });
    defs.style.position = "absolute";
    defs.append(spectrum(svg("linearGradient", { id: "mm-icon-spectrum", gradientUnits: "userSpaceOnUse", x1: 2, y1: 2, x2: 30, y2: 30 })));
    document.body.append(defs);
    if (still) return;
    const draw = (icon, delay) => {
      icon.querySelectorAll("path").forEach((path, i) => {
        path.setAttribute("pathLength", "1");
        path.animate(
          [
            { strokeDasharray: "1 1", strokeDashoffset: 1 },
            { strokeDasharray: "1 1", strokeDashoffset: 0 },
          ],
          { duration: 650, delay: delay + i * 110, easing: "cubic-bezier(0.6, 0, 0.2, 1)", fill: "backwards" },
        );
      });
    };
    icons.forEach((icon, i) => {
      const card = icon.closest(".mm-card");
      hooks.set(card, () => draw(icon, 250 + (i % 3) * 90));
      card.addEventListener("mouseenter", () => draw(icon, 0));
    });
  }

  /* ── The terminal ─────────────────────────────────────────────────────────────────────────── */

  function terminal() {
    const term = document.querySelector(".mm-term");
    if (!term || still) return;
    const lines = Array.from(term.querySelectorAll(".mm-line")).map((el) => ({
      el,
      text: el.textContent,
      typed: !el.classList.contains("mm-line-out"),
    }));
    for (const line of lines) line.el.textContent = "";
    const caret = document.createElement("span");
    caret.className = "mm-caret";
    watch(
      term,
      async () => {
        await sleep(300);
        for (const line of lines) {
          if (!line.typed) {
            await sleep(240);
            line.el.textContent = line.text;
            await sleep(260);
            continue;
          }
          const prompt = line.text.match(/^(\$ |>>> )/)?.[0] ?? "";
          const typed = document.createTextNode(prompt);
          line.el.replaceChildren(typed, caret);
          await sleep(prompt === "$ " ? 420 : 260);
          for (const ch of line.text.slice(prompt.length)) {
            typed.data += ch;
            await sleep(18 + Math.random() * 38);
          }
          await sleep(line.text.length > prompt.length ? 320 : 0);
        }
      },
      null,
      { threshold: 0.5 },
    );
  }

  /* ── Setting it all up ────────────────────────────────────────────────────────────────────── */

  const hero = document.querySelector(".gd-hero");
  if (hero && !still) {
    logo(hero);
    tagline(hero);
  }
  for (const button of document.querySelectorAll("[data-copy]")) {
    button.addEventListener("click", () => copy(button, button.dataset.copy));
  }
  eyebrows();
  cards();
  rise();
  stats();
  race();
  tree();
  terminal();
})();
