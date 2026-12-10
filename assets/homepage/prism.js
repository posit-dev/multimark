// The homepage's playground: Markdown in, six formats out. The sample's outputs come pre-rendered;
// the first edit (or a toggled extension or option) loads Pyodide and the real multimark,
// compiled to WebAssembly, and from then on the output follows every keystroke, with the time
// each render takes. Also: the beam that fans out to the six formats, the tabs, the HTML's source
// and preview views, and the copy button.
(() => {
  "use strict";

  const box = document.querySelector(".mm-prism");
  const payload = box && box.querySelector(".mm-prism-data");
  if (!payload) return;
  const data = JSON.parse(payload.textContent);
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
  const NS = "http://www.w3.org/2000/svg";

  const $ = (selector) => box.querySelector(selector);
  const input = $(".mm-input");
  const chips = Array.from(box.querySelectorAll(".mm-chip"));
  const tabs = Array.from(box.querySelectorAll(".mm-tab"));
  const status = $(".mm-status");
  const statusText = $(".mm-status-text");
  const resetButton = $(".mm-reset");
  const progress = $(".mm-progress");
  const output = $(".mm-output");
  const call = $(".mm-call");
  const time = $(".mm-time");
  const view = $(".mm-view");
  const pre = $(".mm-code");
  const code = $(".mm-code code");
  const preview = $(".mm-preview");
  const copyButton = $(".mm-copy");
  const fan = $(".mm-fan");

  let format = "html";
  let mode = "source";
  let current = data.outputs.html;
  let live = null;

  const pressed = (chip) => chip.getAttribute("aria-pressed") === "true";
  const extensions = () => chips.filter((c) => c.dataset.ext && pressed(c)).map((c) => c.dataset.ext);
  const options = () => chips.filter((c) => c.dataset.opt && pressed(c)).map((c) => c.dataset.opt);
  const DEFAULTS = new Map(chips.map((chip) => [chip, pressed(chip)]));
  const pristine = () => input.value === data.sample && chips.every((chip) => pressed(chip) === DEFAULTS.get(chip));

  /* ── Highlighting ─────────────────────────────────────────────────────────────────────────── */

  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const tk = (kind, s) => `<span class="tk-${kind}">${esc(s)}</span>`;

  const MARKUP =
    /(<!--[\s\S]*?-->|<[?!][^>]*>)|(<\/?)([\w:-]+)((?:\s+[\w:-]+(?:="[^"]*")?)*)(\s*\/?>)|(&#?\w+;)|([^<&]+|[<&])/g;
  const ATTR = /(\s+)([\w:-]+)(?:(=)("[^"]*"))?/g;
  const LATEX = /(%[^\n]*)|(\\[a-zA-Z@]+\*?|\\.)|([{}[\]])|(\$+)|([^\\%{}[\]$]+)/g;
  const MAN = /(^\.[A-Za-z]+)|(\\f[BIRP]|\\f\[[^\]]*\]|\\\(..|\\\[[^\]]*\]|\\.)|([^\\\n.]+|[\s\S])/gm;
  const MARKDOWN =
    /(`+[^`\n]*`+)|(^#{1,6}(?= ))|(^[ \t]*(?:[-*+]|\d+[.)])(?= ))|(\*\*|__|~~|\[[ xX]\]|\]\(|[*_|[\]()]|\$+)|([^`#*_~|[\]()$\n-]+|[\s\S])/gm;

  function highlight(name, text) {
    switch (name) {
      case "html":
      case "xml":
        return text.replace(MARKUP, (m, decl, open, tag, attrs, close, entity, rest) => {
          if (decl) return tk("com", decl);
          if (tag) {
            const a = attrs.replace(ATTR, (_, space, key, eq, value) =>
              eq ? `${space}${tk("attr", key)}${esc(eq)}${tk("str", value)}` : `${space}${tk("attr", key)}`,
            );
            return `${tk("tag", open + tag)}${a}${tk("tag", close)}`;
          }
          if (entity) return tk("esc", entity);
          return esc(rest);
        });
      case "latex":
        return text.replace(LATEX, (m, comment, command, brace, math, rest) => {
          if (comment) return tk("com", comment);
          if (command) return tk("cmd", command);
          if (brace) return tk("brace", brace);
          if (math) return tk("math", math);
          return esc(rest);
        });
      case "man":
        return text.replace(MAN, (m, macro, escape, rest) => {
          if (macro) return tk("macro", macro);
          if (escape) return tk("esc", escape);
          return esc(rest);
        });
      case "commonmark":
        return text.replace(MARKDOWN, (m, span, heading, bullet, punct, rest) => {
          if (span) return tk("str", span);
          if (heading) return tk("macro", heading);
          if (bullet) return tk("punct", bullet);
          if (punct) return tk("punct", punct);
          return esc(rest);
        });
      default:
        return esc(text);
    }
  }

  /* ── The output ───────────────────────────────────────────────────────────────────────────── */

  function signature() {
    const args = ["text"];
    const exts = extensions();
    if (exts.length > 0) args.push(`extensions=[${exts.map((e) => `"${e}"`).join(", ")}]`);
    for (const option of options()) args.push(`${option}=True`);
    const text = `(${args.join(", ")})`;
    call.innerHTML = `<span class="mm-call-fn">markdown_to_${format}</span>${esc(text)}`;
    call.title = `markdown_to_${format}${text}`;
  }

  function typeset() {
    const { katex, MathJax } = window;
    if (katex) {
      for (const span of preview.querySelectorAll("span.math")) {
        const tex = span.textContent.replace(/^\\[([]|\\[)\]]$/g, "");
        katex.render(tex, span, { displayMode: span.classList.contains("display"), throwOnError: false });
      }
    } else if (MathJax && MathJax.typesetPromise) {
      MathJax.typesetPromise([preview]).catch(() => {});
    }
  }

  function show(text, us) {
    current = text;
    code.innerHTML = highlight(format, text);
    const previewing = format === "html" && mode === "preview";
    pre.hidden = previewing;
    preview.hidden = !previewing;
    if (previewing) {
      // (multimark's safe by default: the output carries no raw HTML or script URLs)
      preview.innerHTML = text;
      typeset();
    }
    time.textContent = us == null ? "" : `${us < 10 ? us.toFixed(1) : Math.round(us).toLocaleString("en-US")} µs`;
    time.title = us == null ? "" : "The average time multimark took to render it, here in WebAssembly";
    output.classList.remove("mm-stale");
  }

  let queued = 0;
  function update() {
    signature();
    resetButton.hidden = pristine();
    view.hidden = format !== "html";
    if (live) {
      clearTimeout(queued);
      queued = setTimeout(() => {
        const result = live(format, input.value, extensions(), options());
        const [text, us] = result.toJs();
        result.destroy();
        show(text, us);
      }, 60);
    } else if (pristine()) {
      show(data.outputs[format], null);
    } else {
      output.classList.add("mm-stale");
      boot();
    }
  }

  /* ── Pyodide ──────────────────────────────────────────────────────────────────────────────── */

  const PY = `
import time

import multimark as mm


def _render(fmt, text, exts, opts):
    fn = getattr(mm, "markdown_to_" + fmt)
    kw = dict.fromkeys(opts, True)
    exts = list(exts)
    out = fn(text, extensions=exts, **kw)
    # (The browser's clock is coarse, so it's the average of as many renders as fit in 12 ms)
    n, t0 = 0, time.perf_counter()
    while True:
        fn(text, extensions=exts, **kw)
        n += 1
        spent = time.perf_counter() - t0
        if spent > 0.012 or n >= 5000:
            break
    return out, spent / n * 1e6
`;

  function setStatus(state, text, done = null) {
    status.dataset.state = state;
    statusText.textContent = text;
    if (done !== null) {
      progress.classList.toggle("mm-done", done >= 1);
      progress.style.setProperty("--mm-p", String(done));
    }
  }

  const loadScript = (src) =>
    new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.onload = resolve;
      script.onerror = () => reject(new Error(`Couldn't load ${src}`));
      document.head.append(script);
    });

  let booting = null;
  function boot() {
    if (booting) return booting;
    progress.classList.remove("mm-done");
    setStatus("booting", "Loading Pyodide…", 0.08);
    booting = (async () => {
      if (!window.loadPyodide) await loadScript(`${PYODIDE}pyodide.js`);
      setStatus("booting", "Starting Python…", 0.3);
      const py = await window.loadPyodide({ indexURL: PYODIDE });
      setStatus("booting", "Installing multimark…", 0.6);
      await py.loadPackage("micropip");
      await py.pyimport("micropip").install("multimark");
      setStatus("booting", "Importing…", 0.9);
      py.runPython(PY);
      const version = py.runPython("mm.__version__");
      live = py.globals.get("_render");
      setStatus("live", `Live · multimark ${version} in WebAssembly`, 1);
      update();
    })().catch((error) => {
      console.warn(error);
      booting = null;
      setStatus("error", "Couldn't load Pyodide · showing the pre-rendered output", 0);
      progress.classList.add("mm-done");
      if (!pristine()) output.classList.add("mm-stale");
    });
    return booting;
  }

  /* ── The beam and the tabs ────────────────────────────────────────────────────────────────── */

  let photon = null;
  function drawFan() {
    const width = fan.clientWidth;
    if (!width) return;
    const H = 92;
    const cx = width / 2;
    const left = fan.getBoundingClientRect().left;
    fan.setAttribute("viewBox", `0 0 ${width} ${H}`);
    fan.replaceChildren();
    const el = (tag, attrs) => {
      const node = document.createElementNS(NS, tag);
      for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
      fan.append(node);
      return node;
    };
    tabs.forEach((tab) => {
      const r = tab.getBoundingClientRect();
      const tx = r.left + r.width / 2 - left;
      const d = `M${cx},54 C${cx},76 ${tx},${H - 30} ${tx},${H}`;
      const name = tab.dataset.format;
      el("path", { d, class: `mm-fan-ray mm-fmt-${name}${name === format ? " mm-active" : ""}`, "data-format": name });
      if (name === format && !still) el("path", { d, class: `mm-fan-flow mm-fmt-${name}` });
    });
    el("path", { d: `M${cx},0 V32`, class: "mm-fan-beam" });
    photon = el("path", { d: "", class: "mm-fan-photon", pathLength: 100 });
    el("path", { d: `M${cx},28 L${cx + 16},54 H${cx - 16} Z`, class: "mm-fan-prism" });
  }

  function flash() {
    if (still) return;
    output.classList.remove("mm-scan");
    void output.offsetWidth;
    output.classList.add("mm-scan");
    const ray = fan.querySelector(`.mm-fan-ray[data-format="${format}"]`);
    if (!photon || !ray) return;
    const d = ray.getAttribute("d").replace(/^M([\d.]+),54/, (_, x) => `M${x},0 V54`);
    photon.setAttribute("d", d);
    photon.setAttribute("class", `mm-fan-photon mm-fmt-${format}`);
    photon.style.stroke = "var(--mm-c)";
    photon.animate(
      [
        { strokeDasharray: "14 200", strokeDashoffset: 14 },
        { strokeDasharray: "14 200", strokeDashoffset: -100 },
      ],
      { duration: 520, easing: "cubic-bezier(0.4, 0, 0.2, 1)", fill: "both" },
    );
  }

  function choose(tab, focus = false) {
    format = tab.dataset.format;
    for (const other of tabs) {
      const on = other === tab;
      other.setAttribute("aria-selected", String(on));
      other.tabIndex = on ? 0 : -1;
    }
    if (focus) tab.focus();
    for (const name of tabs.map((t) => t.dataset.format)) output.classList.remove(`mm-fmt-${name}`);
    output.classList.add(`mm-fmt-${format}`);
    drawFan();
    update();
    flash();
  }

  /* ── Wiring it up ─────────────────────────────────────────────────────────────────────────── */

  tabs.forEach((tab, i) => {
    tab.tabIndex = tab.getAttribute("aria-selected") === "true" ? 0 : -1;
    tab.addEventListener("click", () => choose(tab));
    tab.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      choose(tabs[(i + step + tabs.length) % tabs.length], true);
    });
  });
  for (const chip of chips) {
    chip.addEventListener("click", () => {
      chip.setAttribute("aria-pressed", String(!pressed(chip)));
      update();
    });
  }
  input.addEventListener("input", update);
  input.addEventListener("focus", () => boot(), { once: true });
  resetButton.addEventListener("click", () => {
    input.value = data.sample;
    for (const [chip, on] of DEFAULTS) chip.setAttribute("aria-pressed", String(on));
    update();
  });
  for (const button of view.querySelectorAll("button")) {
    button.addEventListener("click", () => {
      mode = button.dataset.view;
      for (const other of view.querySelectorAll("button")) other.setAttribute("aria-pressed", String(other === button));
      show(current, null);
      update();
    });
  }
  copyButton.addEventListener("click", () => {
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(current).then(() => {
      const icon = copyButton.querySelector("i");
      icon.className = "bi bi-clipboard-check";
      copyButton.classList.add("mm-copied");
      setTimeout(() => {
        icon.className = "bi bi-clipboard";
        copyButton.classList.remove("mm-copied");
      }, 1600);
    });
  });

  output.classList.add(`mm-fmt-${format}`);
  signature();
  show(current, null);
  drawFan();
  if ("ResizeObserver" in window) new ResizeObserver(drawFan).observe(box);
})();
