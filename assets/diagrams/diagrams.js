// The User Guide's diagrams, which are drawn as their pages are rendered (by user_guide/_diagrams)
// and come in a script each: put in place, drawn in as they come into view, and then played on
// a loop while they're in view, with packets going along their edges, their parts lit in turn
// and their labels changed. With reduced motion, each is shown as it stands.
(() => {
  "use strict";

  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
  const inOut = (k) => (k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2);
  const EASE = "cubic-bezier(0.2, 0.7, 0.2, 1)";
  const FADE = 0.15; // (the part of a packet's run that it fades in and out over)

  function setUp(fig) {
    const data = JSON.parse(fig.querySelector(".mm-dg-data").textContent);
    const canvas = fig.querySelector(".mm-dg-canvas");
    canvas.innerHTML = data.svg;
    if (still || !("IntersectionObserver" in window) || !canvas.animate) return;

    const parts = new Map();
    for (const el of canvas.querySelectorAll("[data-k]")) parts.set(el.dataset.k, el);

    // Each packet's runs along the edges (it fades in and out, unless it carries on from one
    // run to the next)
    const runs = new Map();
    for (const [k, edge, at, dur, back] of data.moves) {
      const el = parts.get(k);
      const path = parts.get(edge);
      if (!el || !path) continue;
      const line = path.querySelector(".mm-dg-line") || path;
      if (!runs.has(el)) runs.set(el, []);
      runs.get(el).push({ line, len: line.getTotalLength(), at, end: at + dur, back });
    }
    for (const list of runs.values()) {
      list.sort((a, b) => a.at - b.at);
      list.forEach((run, i) => {
        run.from = i > 0 && Math.abs(list[i - 1].end - run.at) < 2;
        run.on = i + 1 < list.length && Math.abs(list[i + 1].at - run.end) < 2;
      });
    }

    // The classes the parts have for a time (with its spans OR'd, for each part and class)
    const lights = new Map();
    for (const [k, start, end, cls] of data.lights) {
      const el = parts.get(k);
      if (!el) continue;
      const key = `${k} ${cls}`;
      if (!lights.has(key)) lights.set(key, { el, cls, spans: [], on: false });
      lights.get(key).spans.push([start, end]);
    }

    // The labels that change, and what they say from when
    const says = new Map();
    for (const [k, at, markup] of data.says) {
      const el = parts.get(k);
      if (!el) continue;
      if (!says.has(el)) says.set(el, { first: el.innerHTML, steps: [], now: -1 });
      says.get(el).steps.push([at, markup]);
    }
    for (const say of says.values()) say.steps.sort((a, b) => a[0] - b[0]);

    // The loop at t ms (worked out from scratch, so it can be at any point)
    function show(t) {
      for (const light of lights.values()) {
        const on = light.spans.some(([start, end]) => t >= start && t < end);
        if (on !== light.on) {
          light.el.classList.toggle(light.cls, on);
          light.on = on;
        }
      }
      for (const [el, list] of runs) {
        const run = list.find((r) => t >= r.at && t < r.end);
        if (!run) {
          el.style.opacity = 0;
          continue;
        }
        const k = (t - run.at) / (run.end - run.at);
        const p = run.line.getPointAtLength(run.len * (run.back ? 1 - inOut(k) : inOut(k)));
        el.setAttribute("transform", `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)})`);
        const fadeIn = run.from ? 1 : clamp(k / FADE, 0, 1);
        const fadeOut = run.on ? 1 : clamp((1 - k) / FADE, 0, 1);
        el.style.opacity = Math.min(fadeIn, fadeOut);
      }
      for (const [el, say] of says) {
        let now = -1;
        say.steps.forEach(([at], i) => {
          if (t >= at) now = i;
        });
        if (now !== say.now) {
          el.innerHTML = now < 0 ? say.first : say.steps[now][1];
          say.now = now;
        }
      }
    }

    // The parts come in in their turn: rising into place, fading in, or drawn along
    function reveal() {
      fig.classList.remove("mm-dg-armed");
      for (const el of canvas.querySelectorAll(".mm-dg-rise, .mm-dg-fade, .mm-dg-draw")) {
        const timing = {
          delay: Number(el.dataset.t || 0),
          duration: Number(el.dataset.d || 500),
          easing: EASE,
          fill: "backwards",
        };
        if (el.classList.contains("mm-dg-draw")) {
          const len = el.getTotalLength();
          const dash = `${len} ${len}`;
          el.animate(
            [
              { strokeDasharray: dash, strokeDashoffset: len },
              { strokeDasharray: dash, strokeDashoffset: 0 },
            ],
            { ...timing, easing: "cubic-bezier(0.65, 0, 0.35, 1)" },
          );
        } else if (el.classList.contains("mm-dg-rise")) {
          el.animate(
            [
              { opacity: 0, transform: "translateY(6px)" },
              { opacity: 1, transform: "none" },
            ],
            timing,
          );
        } else {
          el.animate([{ opacity: 0 }, { opacity: 1 }], timing);
        }
      }
    }

    // The loop's clock runs only while it's in view (and doesn't jump after a pause)
    let clock = 0;
    let last = 0;
    let frame = 0;
    let seen = false;
    let ready = false;
    let revealed = false;
    const tick = (now) => {
      if (last) clock += Math.min(now - last, 100);
      last = now;
      show(clock % data.loop);
      frame = requestAnimationFrame(tick);
    };
    const play = () => {
      if (ready && seen && !frame && data.loop > 0) {
        last = 0;
        frame = requestAnimationFrame(tick);
      }
    };
    const pause = () => {
      cancelAnimationFrame(frame);
      frame = 0;
    };

    fig.classList.add("mm-dg-armed");
    new IntersectionObserver(
      (entries) => {
        seen = entries[entries.length - 1].isIntersecting;
        if (seen && !revealed) {
          revealed = true;
          reveal();
          setTimeout(() => {
            ready = true;
            play();
          }, data.reveal);
        }
        if (seen) play();
        else pause();
      },
      { threshold: 0.3 },
    ).observe(fig);
  }

  for (const fig of document.querySelectorAll(".mm-dg")) {
    try {
      setUp(fig);
    } catch (err) {
      console.error("diagram:", err);
    }
  }

  // A printed page gets the diagrams whole
  window.addEventListener("beforeprint", () => {
    for (const fig of document.querySelectorAll(".mm-dg")) {
      fig.classList.remove("mm-dg-armed");
      for (const animation of fig.getAnimations({ subtree: true })) animation.finish();
    }
  });
})();
