#!/usr/bin/env python3
"""Draws the README's figures into `assets/readme/`, a light and a dark SVG of each.

They're the docs homepage's set pieces, redone for a README: the wordmark drawing itself,
one document fanning out to six formats, the benchmark race and `walk()` making its way
through a tree. A README image can't run a script, but it does play the CSS animations in
its own <style>, so that's all they use (with system fonts, since it can't load any). The
outputs and the tree come from multimark itself and the timings are the Performance
guide's. Every animation finishes on the still picture, so with reduced motion (or wherever
nothing animates) the figures are complete as they stand.

Run it again after changing anything here:

    python scripts/readme_graphics.py
"""

from __future__ import annotations

import math
import random
import re
from html import escape
from pathlib import Path

import multimark as mm

OUT = Path(__file__).resolve().parent.parent / "assets" / "readme"

SANS = "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"
NBSP = "\u00a0"

FORMATS = ("html", "latex", "man", "commonmark", "xml", "plaintext")
NAMES = {
    "html": "HTML",
    "latex": "LaTeX",
    "man": "man",
    "commonmark": "CommonMark",
    "xml": "XML",
    "plaintext": "Plain text",
}
SUFFIXES = {"html": ".html", "latex": ".tex", "man": ".1", "commonmark": ".md", "xml": ".xml", "plaintext": ".txt"}

THEMES = {
    "light": {
        "ink": "#0f172a",
        "logo": "#000000",
        "muted": "#64748b",
        "faint": "#94a3b8",
        "panel": "#ffffff",
        "surface": "#f6f7f9",
        "border": "#e2e5ea",
        "accent": "#6d28d9",
        "esc": "#a16207",
        "html": "#e11d48",
        "latex": "#ea580c",
        "man": "#ca8a04",
        "commonmark": "#059669",
        "xml": "#0284c7",
        "plaintext": "#7c3aed",
    },
    "dark": {
        "ink": "#e6edf3",
        "logo": "#f3f3f3",
        "muted": "#8b949e",
        "faint": "#6e7681",
        "panel": "#0d1117",
        "surface": "#161b22",
        "border": "#30363d",
        "accent": "#a78bfa",
        "esc": "#ffd23f",
        "html": "#ff5c7a",
        "latex": "#ff9147",
        "man": "#ffd23f",
        "commonmark": "#3ddc97",
        "xml": "#38bdf8",
        "plaintext": "#a78bfa",
    },
}

# What every figure's animations are built from. `.draw` strokes a path in (it needs
# pathLength="1"), and `--t` and `--d` set when and for how long.
BASE_CSS = f"""
text {{ font-family: {SANS}; }}
.mono {{ font-family: {MONO}; }}
.draw {{ stroke-dasharray: 1 2; animation: draw var(--d, 0.6s) cubic-bezier(0.65, 0, 0.35, 1) var(--t, 0s) both; }}
@keyframes draw {{ from {{ stroke-dashoffset: 1.01; }} to {{ stroke-dashoffset: 0; }} }}
.rise {{ animation: rise 0.7s cubic-bezier(0.2, 0.8, 0.2, 1) var(--t, 0s) both; }}
@keyframes rise {{ from {{ opacity: 0; transform: translateY(8px); }} }}
.fade {{ animation: fade 0.8s ease-out var(--t, 0s) both; }}
@keyframes fade {{ from {{ opacity: 0; }} }}
.pop {{ transform-box: fill-box; transform-origin: center; animation: pop 0.5s cubic-bezier(0.3, 1.6, 0.5, 1) var(--t, 0s) both; }}
@keyframes pop {{ from {{ transform: scale(0); }} }}
"""
STILL_CSS = "@media (prefers-reduced-motion: reduce) { * { animation: none !important; } }\n"


def num(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def svg(t: dict, width: int, height: int, title: str, css: str, defs: list[str], body: list[str]) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">\n'
        f"<title>{escape(title)}</title>\n"
        f"<style>{BASE_CSS}{css}{STILL_CSS}</style>\n"
        f"<defs>{''.join(defs)}</defs>\n"
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" '
        f'fill="{t["panel"]}" stroke="{t["border"]}"/>\n' + "\n".join(body) + "\n</svg>\n"
    )


def spectrum(t: dict, id: str, x1, y1, x2, y2, units: str = "userSpaceOnUse") -> str:
    stops = "".join(f'<stop offset="{i / 5:.2f}" stop-color="{t[f]}"/>' for i, f in enumerate(FORMATS))
    return f'<linearGradient id="{id}" gradientUnits="{units}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{stops}</linearGradient>'


def keyframes(name: str, cycle: float, stops: list[tuple[float, str]]) -> str:
    """A @keyframes rule from (seconds into the cycle, declarations) pairs."""
    body = " ".join(f"{min(100, max(0, 100 * s / cycle)):.2f}% {{ {css} }}" for s, css in stops)
    return f"@keyframes {name} {{ {body} }}\n"


def rounded(points: list[tuple[float, float]], r: float = 7) -> str:
    """A polyline's path with its corners rounded off."""
    d = [f"M{num(points[0][0])},{num(points[0][1])}"]
    for (ax, ay), (px, py), (bx, by) in zip(points, points[1:], points[2:]):
        la, lb = math.hypot(ax - px, ay - py), math.hypot(bx - px, by - py)
        ra, rb = min(r, la / 2), min(r, lb / 2)
        d.append(
            f"L{num(px + (ax - px) * ra / la)},{num(py + (ay - py) * ra / la)}"
            f"Q{num(px)},{num(py)} {num(px + (bx - px) * rb / lb)},{num(py + (by - py) * rb / lb)}"
        )
    d.append(f"L{num(points[-1][0])},{num(points[-1][1])}")
    return "".join(d)


def polyline_length(points: list[tuple[float, float]]) -> float:
    return sum(math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(points, points[1:]))


# ── Highlighting (the homepage playground's, in Python) ──────────────────────────────────────

MARKUP = re.compile(
    r'(<!--[\s\S]*?-->|<[?!][^>]*>)|(</?)([\w:-]+)((?:\s+[\w:-]+(?:="[^"]*")?)*)(\s*/?>)|(&#?\w+;)|([^<&]+|[<&])'
)
ATTR = re.compile(r'(\s+)([\w:-]+)(?:(=)("[^"]*"))?')
LATEX = re.compile(r"(%[^\n]*)|(\\[a-zA-Z@]+\*?|\\.)|([{}[\]])|(\$+)|([^\\%{}[\]$]+)")
MAN = re.compile(r"(^\.[A-Za-z]+)|(\\f[BIRP]|\\f\[[^\]]*\]|\\\(..|\\\[[^\]]*\]|\\.)|([^\\\n.]+|[\s\S])", re.M)
MARKDOWN = re.compile(
    r"(`+[^`\n]*`+)|(^#{1,6}(?= ))|(^[ \t]*(?:[-*+]|\d+[.)])(?= ))|(\*\*|__|~~|\[[ xX]\]|\]\(|[*_|[\]()]|\$+)"
    r"|([^`#*_~|[\]()$\n-]+|[\s\S])",
    re.M,
)


def tokens(fmt: str, line: str) -> list[tuple[str | None, str]]:
    """A line of output as (kind, text) runs, kind being None for plain text."""
    runs: list[tuple[str | None, str]] = []
    if fmt in ("html", "xml"):
        for decl, open_, tag, attrs, close, entity, rest in MARKUP.findall(line):
            if decl:
                runs.append(("com", decl))
            elif tag:
                runs.append(("tag", open_ + tag))
                for space, key, eq, value in ATTR.findall(attrs):
                    runs += [(None, space), ("attr", key)] + ([(None, eq), ("str", value)] if eq else [])
                runs.append(("tag", close))
            else:
                runs.append(("esc", entity) if entity else (None, rest))
    elif fmt == "latex":
        for comment, command, brace, dollars, rest in LATEX.findall(line):
            kind = "com" if comment else "cmd" if command else "brace" if brace else "math" if dollars else None
            runs.append((kind, comment or command or brace or dollars or rest))
    elif fmt == "man":
        for macro, esc, rest in MAN.findall(line):
            runs.append(("macro", macro) if macro else ("esc", esc) if esc else (None, rest))
    elif fmt == "commonmark":
        for span, heading, bullet, punct, rest in MARKDOWN.findall(line):
            kind = "str" if span else "macro" if heading else "punct" if bullet or punct else None
            runs.append((kind, span or heading or bullet or punct or rest))
    else:
        runs.append((None, line))
    return [(kind, text) for kind, text in runs if text]


def clip(runs: list[tuple[str | None, str]], n: int) -> list[tuple[str | None, str]]:
    """Cuts runs down to n characters, ending in an ellipsis when anything's cut."""
    if sum(len(text) for _, text in runs) <= n:
        return runs
    out, left = [], n - 1
    for kind, text in runs:
        if left <= 0:
            break
        out.append((kind, text[:left]))
        left -= len(text)
    return out + [("more", "…")]


def paint(kind: str, t: dict) -> str:
    color = {
        "tag": t["xml"],
        "attr": t["plaintext"],
        "str": t["commonmark"],
        "cmd": t["latex"],
        "brace": t["plaintext"],
        "math": t["html"],
        "macro": t["plaintext"],
        "esc": t["esc"],
        "punct": t["html"],
        "com": t["muted"],
        "more": t["faint"],
    }[kind]
    style = ' font-weight="700"' if kind == "macro" else ' font-style="italic"' if kind == "com" else ""
    return f'fill="{color}"{style}'


def code(t: dict, x: float, y: float, size: float, runs, fill: str | None = None, extra: str = "", cls: str = "mono") -> str:
    """A line of monospace text (its spaces kept) from (kind, text) runs."""
    spans = "".join(
        escape(text.replace(" ", NBSP)) if kind is None else f"<tspan {paint(kind, t)}>{escape(text.replace(' ', NBSP))}</tspan>"
        for kind, text in runs
    )
    return f'<text class="{cls}" x="{num(x)}" y="{num(y)}" font-size="{size}" fill="{fill or t["ink"]}"{extra}>{spans}</text>'


# ── The hero: the wordmark drawing itself ────────────────────────────────────────────────────

# The logo's strokes, in its own 1584 × 256 space (they're drawn 14 wide, with round ends)
LOGO = (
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
)
# The i's dot, and the lines the letters sit on: the ascender, the x-height and the baseline
DOT = (690, 60, 7.5)
GUIDES = (60, 92, 193)


def stroke_length(d: str) -> float:
    """The length of one of the logo's strokes (all straight lines and quarter circles)."""
    total = x = y = 0.0
    for cmd, args in re.findall(r"([MLHVA])([^MLHVA]*)", d):
        n = [float(v) for v in re.split(r"[ ,]+", args.strip())]
        if cmd == "M":
            x, y = n
        elif cmd == "L":
            total += math.hypot(n[0] - x, n[1] - y)
            x, y = n
        elif cmd == "H":
            total += abs(n[0] - x)
            x = n[0]
        elif cmd == "V":
            total += abs(n[0] - y)
            y = n[0]
        else:
            total += math.pi * n[0] / 2
            x, y = n[5], n[6]
    return total


def circuit(rng: random.Random, width: int, height: int, zone: tuple, avoid: tuple, count: int, g: int = 16):
    """Traces on a g-pixel lattice, leading out from the edges of the zone (where the wordmark
    and its text are) to the panel's sides: runs, jogs, and diagonals at the A's slope."""
    x0, y0, x1, y1 = zone
    taken: set[tuple[int, int]] = set()

    def cells(a, b):
        n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 4))
        return {
            (round((a[0] + (b[0] - a[0]) * k / n) / 8), round((a[1] + (b[1] - a[1]) * k / n) / 8)) for k in range(n + 1)
        }

    def clear(a, b):
        if not (-2 * g <= b[0] <= width + 2 * g and g <= b[1] <= height - g):
            return False
        for k in range(1, 9):
            px, py = a[0] + (b[0] - a[0]) * k / 8, a[1] + (b[1] - a[1]) * k / 8
            if x0 < px < x1 and y0 < py < y1:
                return False
        return not (cells(a, b) & taken)

    ports = (
        [((x0, y), "W") for y in range(y0 + g, y1, g) if all(abs(y - v) > 10 for v in avoid)]
        + [((x1, y), "E") for y in range(y0 + g, y1, g) if all(abs(y - v) > 10 for v in avoid)]
        + [((x, y0), "N") for x in range(x0 + 2 * g, x1 - g, 3 * g)]
        + [((x, y1), "S") for x in range(x0 + 2 * g, x1 - g, 3 * g)]
    )
    rng.shuffle(ports)
    traces = []
    for port, heading in ports:
        if len(traces) == count:
            break
        if cells(port, port) & taken:
            continue
        hx = {"W": -1, "E": 1}.get(heading) or (-1 if port[0] < width / 2 else 1)
        points = [port]
        turn = False
        if heading in "NS":
            vy = -1 if heading == "N" else 1
            b = (port[0], port[1] + vy * rng.choice((1, 2, 2, 3) if heading == "N" else (1, 2)) * g)
            if not clear(port, b):
                continue
            points.append(b)
        while len(points) < 7 and 0 <= points[-1][0] <= width:
            a = points[-1]
            if not turn:
                options = [(a[0] + hx * k * g, a[1]) for k in rng.sample(range(2, 8), 6)]
            else:
                options = []
                for sy in rng.sample((-1, 1), 2):
                    options += [(a[0], a[1] + sy * k * g) for k in (1, 2, 3)]
                    options.append((a[0] + hx * 2 * g, a[1] + sy * 3 * g))
                rng.shuffle(options)
            b = next((b for b in options if clear(a, b)), None)
            if b is None:
                break
            points.append(b)
            turn = not turn
            if turn and len(points) >= 4 and rng.random() < 0.3:
                break
        if polyline_length(points) < 72:
            continue
        for a, b in zip(points, points[1:]):
            taken |= cells(a, b)
        traces.append(points)
    return traces


def hero(t: dict) -> str:
    W, H = 960, 320
    s, cx, cy = 0.42, 480, 112
    ox, oy = cx - 785 * s, cy - 127 * s
    zone = (160, 64, 800, 272)
    rng = random.Random(7)

    css = """
.guide { opacity: 0.6; transform-box: fill-box; transform-origin: center; animation: guide 1.2s cubic-bezier(0.2, 0.8, 0.2, 1) var(--t) both; }
@keyframes guide { from { opacity: 0; transform: scaleX(0); } }
.wave { stroke-dasharray: 0.35 3; stroke-dashoffset: 0.35; opacity: 0; animation: wave 8s cubic-bezier(0.45, 0, 0.55, 1) var(--t) infinite; }
@keyframes wave { 0% { stroke-dashoffset: 0.36; opacity: 1; } 15% { stroke-dashoffset: -1.01; opacity: 1; } 15.01%, 100% { stroke-dashoffset: -1.01; opacity: 0; } }
.pulse { stroke-dashoffset: 1; opacity: 0; animation: pulse var(--d) linear var(--t) infinite; }
@keyframes pulse { 0% { stroke-dashoffset: 1; opacity: 1; } 45% { stroke-dashoffset: -1.01; opacity: 1; } 45.01%, 100% { stroke-dashoffset: -1.01; opacity: 0; } }
"""
    defs = [
        spectrum(t, "spectrum", 57, 0, 1513, 0),
        f'<pattern id="dots" x="-8" y="-8" width="16" height="16" patternUnits="userSpaceOnUse">'
        f'<circle cx="8" cy="8" r="1" fill="{t["faint"]}" fill-opacity="0.45"/></pattern>',
        f'<radialGradient id="hush" gradientUnits="userSpaceOnUse" cx="{cx}" cy="168" r="560" '
        f'gradientTransform="translate({cx} 168) scale(1 0.42) translate(-{cx} -168)">'
        '<stop offset="0.5" stop-color="#000"/><stop offset="0.78" stop-color="#fff"/></radialGradient>',
        f'<mask id="lattice"><rect width="{W}" height="{H}" fill="url(#hush)"/></mask>',
        f'<clipPath id="panel"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="13"/></clipPath>',
    ]
    body = [f'<rect class="fade" width="{W}" height="{H}" fill="url(#dots)" mask="url(#lattice)" clip-path="url(#panel)"/>']

    # The traces, with a pin where each starts and a pad where it ends (unless it runs off the edge)
    body.append(f'<g clip-path="url(#panel)" fill="none" stroke-linecap="round" stroke-linejoin="round">')
    traces = circuit(rng, W, H, zone, [oy + y * s for y in GUIDES], 18)
    colors = [FORMATS[i % 6] for i in range(len(traces))]
    rng.shuffle(colors)
    for i, (points, name) in enumerate(zip(traces, colors)):
        color, d, length = t[name], rounded(points), polyline_length(points)
        start, dur = 1.9 + i * 0.07, 0.45 + length / 450
        body.append(
            f'<path class="draw" pathLength="1" d="{d}" stroke="{color}" stroke-opacity="0.4" stroke-width="1.5" '
            f'style="--t:{start:.2f}s;--d:{dur:.2f}s"/>'
        )
        body.append(
            f'<path class="pulse" pathLength="1" d="{d}" stroke="{color}" stroke-width="2.4" '
            f'style="stroke-dasharray:{min(0.5, 26 / length):.3f} 3;--t:{3.4 + rng.uniform(0, 6):.2f}s;--d:{rng.uniform(5, 9):.2f}s"/>'
        )
        px, py = points[0]
        body.append(f'<circle class="fade" cx="{px}" cy="{py}" r="2.2" fill="{color}" style="--t:{start:.2f}s"/>')
        ex, ey = points[-1]
        if 6 < ex < W - 6:
            body.append(
                f'<circle class="pop" cx="{ex}" cy="{ey}" r="3.2" fill="{t["panel"]}" stroke="{color}" '
                f'stroke-width="1.5" style="--t:{start + dur:.2f}s"/>'
            )
    body.append("</g>")

    # The wordmark: drafting guides, then each stroke in the spectrum with the ink right behind it
    body.append(
        f'<g transform="translate({num(ox)} {num(oy)}) scale({s})" fill="none" stroke-linecap="round" stroke-linejoin="round">'
    )
    for i, y in enumerate(GUIDES):
        body.append(
            f'<line class="guide" x1="-20" y1="{y}" x2="1590" y2="{y}" stroke="{t["faint"]}" stroke-width="2.4" '
            f'stroke-dasharray="7 11" style="--t:{0.1 + i * 0.12:.2f}s"/>'
        )
    for i, d in enumerate(LOGO):
        start, dur = 0.45 + i * 0.11, 0.22 + stroke_length(d) / 1000
        body.append(
            f'<path class="draw" pathLength="1" d="{d}" stroke="url(#spectrum)" stroke-width="12" '
            f'style="--t:{start:.2f}s;--d:{dur:.2f}s"/>'
        )
        body.append(
            f'<path class="draw" pathLength="1" d="{d}" stroke="{t["logo"]}" stroke-width="14" '
            f'style="--t:{start + 0.2:.2f}s;--d:{dur:.2f}s"/>'
        )
    body.append(f'<circle class="pop" cx="{DOT[0]}" cy="{DOT[1]}" r="{DOT[2]}" fill="{t["logo"]}" style="--t:1.5s"/>')
    # (A shimmer of the spectrum sweeps along the strokes every few seconds)
    for d in LOGO:
        x = float(re.match(r"M([\d.]+)", d).group(1))
        body.append(
            f'<path class="wave" pathLength="1" d="{d}" stroke="url(#spectrum)" stroke-width="14" '
            f'style="--t:{3.6 + (x - 57) / 1456 * 0.9:.2f}s"/>'
        )
    body.append("</g>")

    body.append(
        f'<text class="rise" x="{cx}" y="194" text-anchor="middle" font-size="18" font-weight="500" '
        f'fill="{t["muted"]}" style="--t:2.0s">Fast Markdown rendering for Python, powered by cmark-gfm</text>'
    )
    for i, name in enumerate(FORMATS):
        x = cx + (i - 2.5) * 104
        body.append(
            f'<g class="rise" style="--t:{2.2 + i * 0.07:.2f}s">'
            f'<rect x="{num(x - 12)}" y="224" width="24" height="3" rx="1.5" fill="{t[name]}"/>'
            f'<text x="{num(x)}" y="247" text-anchor="middle" font-size="14" font-weight="600" fill="{t["ink"]}">{NAMES[name]}</text></g>'
        )
    title = "multimark: fast Markdown rendering for Python, powered by cmark-gfm. Renders to HTML, LaTeX, man, CommonMark, XML, and plain text."
    return svg(t, W, H, title, css, defs, body)


# ── One source, six destinations ─────────────────────────────────────────────────────────────

SAMPLE = "# Hello, _multimark_\n\nWrite __once__, render six ways.\n\n- [x] Tables and task lists\n- [ ] Math: $e^{i\\pi} + 1 = 0$\n"
SAMPLE_EXTENSIONS = ["tasklist", "math"]


def snippet(fmt: str) -> list[str]:
    """The first two lines of the sample's output (after the XML's prolog, for XML)."""
    out = getattr(mm, f"markdown_to_{fmt}")(SAMPLE, extensions=SAMPLE_EXTENSIONS)
    lines = [line for line in out.splitlines() if line.strip()]
    if fmt == "xml":
        lines = [line[2:] for line in lines[3:]]
    return lines[:2]


def formats(t: dict) -> str:
    W, H = 960, 440
    sx, sy, sw, sh = 32, 142, 284, 196
    cy = 240
    apex, left, right = (388, 196), (346, 278), (430, 278)
    entry = (left[0] + (left[1] - cy) / (left[1] - apex[1]) * (apex[0] - left[0]), cy)
    exit_ = (apex[0] + (cy + 6 - apex[1]) / (right[1] - apex[1]) * (right[0] - apex[0]), cy + 6)
    card_x, card_w, card_h, pitch, top = 488, 440, 50, 58, 70
    # A shot down the beam every 1.2 s; each reaches the prism half a second in and sets off
    # the next ray in turn, which lights its card as it arrives
    beam_at, beam_every = 1.2, 1.2
    cycle = beam_every * len(FORMATS)

    css = f"""
.shot {{ stroke-dasharray: 0.45 3; stroke-dashoffset: 0.45; opacity: 0; animation: shot {beam_every}s linear {beam_at}s infinite; }}
@keyframes shot {{ 0% {{ stroke-dashoffset: 0.46; opacity: 1; }} 60% {{ stroke-dashoffset: -1.01; opacity: 1; }} 60.01%, 100% {{ stroke-dashoffset: -1.01; opacity: 0; }} }}
.ray {{ stroke-dasharray: 0.3 3; stroke-dashoffset: 0.3; opacity: 0; animation: ray {cycle}s linear var(--t) infinite; }}
@keyframes ray {{ 0% {{ stroke-dashoffset: 0.31; opacity: 1; }} 12% {{ stroke-dashoffset: -1.01; opacity: 1; }} 12.01%, 100% {{ stroke-dashoffset: -1.01; opacity: 0; }} }}
.glow {{ opacity: 0; animation: glow {cycle}s ease-out var(--t) infinite; }}
@keyframes glow {{ 0% {{ opacity: 0; }} 2% {{ opacity: 1; }} 24%, 100% {{ opacity: 0; }} }}
"""
    defs = [
        spectrum(t, "spectrum", 0, 0, 1, 0, "objectBoundingBox"),
        spectrum(t, "glass", 0, 0, 0, 1, "objectBoundingBox"),
    ]
    body = [
        f'<text class="fade" x="32" y="44" font-size="17" font-weight="650" fill="{t["ink"]}">One source, six destinations</text>',
        code(
            t,
            928,
            44,
            12,
            [(None, "markdown_to_"), ("attr", "{html,latex,man,commonmark,xml,plaintext}"), (None, "(text)")],
            t["muted"],
            ' text-anchor="end"',
            "mono fade",
        ),
    ]

    # The source
    body.append(f'<g class="rise" style="--t:0.1s">')
    body.append(
        f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="10" fill="{t["surface"]}" stroke="{t["border"]}"/>'
    )
    for i, light in enumerate(("html", "man", "commonmark")):
        body.append(f'<circle cx="{sx + 18 + i * 14}" cy="{sy + 16}" r="4.5" fill="{t[light]}"/>')
    body.append(code(t, sx + 68, sy + 20, 12, [(None, "input.md")], t["muted"]))
    body.append(f'<line x1="{sx}" y1="{sy + 32}" x2="{sx + sw}" y2="{sy + 32}" stroke="{t["border"]}"/>')
    body.append("</g>")
    for k, line in enumerate(SAMPLE.splitlines()):
        if line:
            body.append(
                f'<g class="rise" style="--t:{0.3 + k * 0.06:.2f}s">'
                + code(t, sx + 16, sy + 60 + k * 22, 12.5, tokens("commonmark", line))
                + "</g>"
            )

    # The beam and the prism
    beam = f"M{sx + sw},{cy} H{num(entry[0])}"
    body.append(
        f'<path class="draw" pathLength="1" d="{beam}" stroke="{t["ink"]}" stroke-opacity="0.5" stroke-width="2" '
        f'style="--t:0.7s;--d:0.35s"/>'
    )
    body.append(
        f'<path class="shot" pathLength="1" d="{beam}" stroke="{t["ink"]}" stroke-width="3" stroke-linecap="round"/>'
    )
    prism = f"M{apex[0]},{apex[1]} L{right[0]},{right[1]} H{left[0]} Z"
    body.append(
        f'<g class="pop" style="--t:0.85s"><path d="{prism}" fill="url(#glass)" fill-opacity="0.14"/>'
        f'<path d="{prism}" fill="none" stroke="{t["ink"]}" stroke-opacity="0.75" stroke-width="1.6" stroke-linejoin="round"/>'
        f'<path d="M{num(entry[0])},{entry[1]} L{num(exit_[0])},{exit_[1]}" stroke="url(#spectrum)" stroke-width="2.2"/></g>'
    )

    # The rays and the cards
    for k, name in enumerate(FORMATS):
        y = top + k * pitch
        yc = y + card_h / 2
        ray = f"M{num(exit_[0])},{exit_[1]} C{num(exit_[0] + 34)},{exit_[1]} {card_x - 34},{yc} {card_x},{yc}"
        fired = beam_at + 0.5 + k * beam_every
        body.append(
            f'<path class="draw" pathLength="1" d="{ray}" fill="none" stroke="{t[name]}" stroke-opacity="0.45" '
            f'stroke-width="1.6" style="--t:{1.0 + k * 0.08:.2f}s;--d:0.5s"/>'
        )
        body.append(
            f'<path class="ray" pathLength="1" d="{ray}" fill="none" stroke="{t[name]}" stroke-width="2.8" '
            f'stroke-linecap="round" style="--t:{fired:.2f}s"/>'
        )
        body.append(f'<g class="rise" style="--t:{0.5 + k * 0.07:.2f}s">')
        body.append(
            f'<rect x="{card_x}" y="{y}" width="{card_w}" height="{card_h}" rx="9" fill="{t["surface"]}" stroke="{t["border"]}"/>'
        )
        body.append(
            f'<rect class="glow" x="{card_x}" y="{y}" width="{card_w}" height="{card_h}" rx="9" fill="{t[name]}" '
            f'fill-opacity="0.08" stroke="{t[name]}" stroke-width="1.6" style="--t:{fired + 0.62:.2f}s"/>'
        )
        body.append(f'<rect x="{card_x + 12}" y="{y + 15}" width="3" height="20" rx="1.5" fill="{t[name]}"/>')
        body.append(
            f'<text x="{card_x + 24}" y="{y + 22}" font-size="12.5" font-weight="650" fill="{t[name]}">{NAMES[name]}</text>'
        )
        body.append(code(t, card_x + 24, y + 38, 11, [(None, SUFFIXES[name])], t["muted"]))
        for j, line in enumerate(snippet(name)):
            body.append(code(t, card_x + 118, y + 21 + j * 16, 11.5, clip(tokens(name, line), 44)))
        body.append("</g>")

    title = (
        "One Markdown source, rendered by multimark's six functions: markdown_to_html, markdown_to_latex, "
        "markdown_to_man, markdown_to_commonmark, markdown_to_xml, and markdown_to_plaintext."
    )
    return svg(t, W, H, title, css, defs, body)


# ── The race ─────────────────────────────────────────────────────────────────────────────────

# Mean µs to render the 4,450-byte benchmark document to HTML (1,000 runs; user_guide/09-performance.qmd)
RACE = (
    ("multimark", "C", 98.6),
    ("cmarkgfm", "C", 114.3),
    ("mistune", "Python", 1773.0),
    ("commonmark.py", "Python", 3016.9),
    ("markdown-it-py", "Python", 3031.3),
)
SLOWDOWN = 2000


def race(t: dict) -> str:
    W, H = 960, 330
    x0, track = 246, 510
    slowest = max(us for _, _, us in RACE)
    begin, hold, gone = 0.8, 8.6, 9.1
    cycle = 9.6

    css = ".bar { transform-box: fill-box; transform-origin: left center; animation: var(--k) 9.6s linear infinite; }\n"
    css += ".then { animation: var(--k) 9.6s ease-out infinite; }\n"
    css += ".cursor { opacity: 0; animation: cursor 9.6s linear infinite; }\n"
    run = slowest * SLOWDOWN / 1e6
    css += keyframes(
        "cursor",
        cycle,
        [
            (0, "opacity: 0; transform: translateX(0);"),
            (begin - 0.2, "opacity: 0; transform: translateX(0);"),
            (begin, "opacity: 1; transform: translateX(0);"),
            (begin + run, f"opacity: 1; transform: translateX({track}px);"),
            (begin + run + 0.5, f"opacity: 0; transform: translateX({track}px);"),
            (cycle, f"opacity: 0; transform: translateX({track}px);"),
        ],
    )
    defs = [spectrum(t, "spectrum", 0, 0, 1, 0, "objectBoundingBox")]
    body = [
        f'<text class="fade" x="32" y="42" font-size="17" font-weight="650" fill="{t["ink"]}">Rendering 4 KB of Markdown to HTML</text>',
        f'<text class="fade" x="928" y="42" text-anchor="end" font-size="13" fill="{t["muted"]}">'
        f"each render slowed down {SLOWDOWN:,}× so you can watch it</text>",
    ]
    lanes = [92 + k * 42 for k in range(len(RACE))]
    for ms in range(0, 4):
        x = x0 + track * ms * 1000 / slowest
        body.append(
            f'<line x1="{num(x)}" y1="68" x2="{num(x)}" y2="274" stroke="{t["border"]}" stroke-dasharray="3 4"/>'
            + code(t, x, 292, 11, [(None, f"{ms} ms" if ms else "0")], t["faint"], ' text-anchor="middle"')
        )
    for k, ((name, engine, us), y) in enumerate(zip(RACE, lanes)):
        first = k == 0
        done = begin + us * SLOWDOWN / 1e6
        w = track * us / slowest
        css += keyframes(
            f"grow{k}",
            cycle,
            [
                (0, "transform: scaleX(0); opacity: 1;"),
                (begin, "transform: scaleX(0);"),
                (done, "transform: scaleX(1);"),
                (hold, "transform: scaleX(1); opacity: 1;"),
                (gone, "transform: scaleX(1); opacity: 0;"),
                (cycle, "transform: scaleX(1); opacity: 0;"),
            ],
        )
        css += keyframes(
            f"land{k}",
            cycle,
            [
                (0, "opacity: 0;"),
                (done, "opacity: 0;"),
                (done + 0.25, "opacity: 1;"),
                (hold, "opacity: 1;"),
                (gone, "opacity: 0;"),
                (cycle, "opacity: 0;"),
            ],
        )
        fill = 'fill="url(#spectrum)"' if first else f'fill="{t["faint"]}"'
        label = (
            f'<text x="32" y="{y + 5}" font-size="15" font-weight="700" fill="url(#spectrum)">{name}</text>'
            if first
            else f'<text x="32" y="{y + 5}" font-size="15" font-weight="550" fill="{t["ink"]}">{name}</text>'
        )
        timing = f"{us:,.1f} µs" if us < 1000 else f"{us / 1000:.2f} ms"
        ratio = "fastest" if first else f"{us / RACE[0][2]:.1f}×" if us / RACE[0][2] < 10 else f"{us / RACE[0][2]:.0f}×"
        body.append(f'<g class="rise" style="--t:{0.1 + k * 0.08:.2f}s">')
        body.append(label)
        body.append(
            f'<rect x="170" y="{y - 10}" width="56" height="20" rx="10" fill="{t["surface"]}" stroke="{t["border"]}"/>'
            + code(t, 198, y + 4, 11, [(None, engine)], t["muted"], ' text-anchor="middle"')
        )
        body.append(
            f'<rect x="{x0}" y="{y - 4}" width="{track}" height="8" rx="4" fill="{t["surface"]}" stroke="{t["border"]}"/>'
        )
        body.append("</g>")
        body.append(
            f'<rect class="bar" x="{x0}" y="{y - 4}" width="{num(w)}" height="8" rx="4" {fill} style="--k:grow{k}"/>'
        )
        body.append(
            f'<g class="then" style="--k:land{k}">'
            f'<circle cx="{num(x0 + w)}" cy="{y}" r="5.5" fill="{t["accent"] if first else t["muted"]}" '
            f'stroke="{t["panel"]}" stroke-width="2"/>'
            + code(t, 778, y + 5, 13, [(None, timing)])
            + code(
                t,
                928,
                y + 5,
                12.5,
                [(None, ratio)],
                t["accent"] if first else t["muted"],
                ' text-anchor="end"' + (' font-weight="700"' if first else ""),
            )
            + "</g>"
        )
    body.append(
        f'<line class="cursor" x1="{x0}" y1="66" x2="{x0}" y2="276" stroke="{t["accent"]}" stroke-width="1.5" stroke-opacity="0.7"/>'
    )
    body.append(
        f'<text class="fade" x="32" y="318" font-size="12.5" fill="{t["muted"]}" style="--t:0.6s">'
        "Mean of 1,000 renders of a 4,450-byte document. "
        "multimark and cmarkgfm wrap cmark-gfm (C); the rest are pure Python.</text>"
    )
    title = (
        "A race rendering a 4 KB Markdown document to HTML: multimark 98.6 µs, cmarkgfm 114.3 µs, "
        "mistune 1.77 ms, commonmark.py 3.02 ms, markdown-it-py 3.03 ms."
    )
    return svg(t, W, H, title, css, defs, body)


# ── Walking the tree ─────────────────────────────────────────────────────────────────────────

WALK_SOURCE = "# Hello, *world*\n\nA [link](https://x.org) and `code`."
KINDS = {
    "document": "ink",
    "heading": "html",
    "paragraph": "latex",
    "emph": "man",
    "strong": "man",
    "text": "commonmark",
    "code": "xml",
    "link": "xml",
}


def walk_rows():
    """The tree as rows (depth, type, detail, source position) and the walk as (event, row) pairs."""
    rows, events, open_ = [], [], []
    for event, node in mm.parse(WALK_SOURCE).walk():
        if event == "enter":
            kind = node.type_string
            detail = (
                f"level {node.heading_level}"
                if kind == "heading"
                else node.url
                if kind == "link"
                else f'"{node.literal}"'
                if node.literal is not None
                else ""
            )
            pos = f"{node.start_line}:{node.start_column}–{node.end_line}:{node.end_column}"
            rows.append((len(open_), kind, detail, pos))
            events.append(("enter", len(rows) - 1))
            if node.first_child is not None:
                open_.append(len(rows) - 1)
        else:
            events.append(("exit", open_.pop()))
    return rows, events


def tree(t: dict) -> str:
    W, H = 960, 424
    rows, events = walk_rows()
    step, first = 0.62, 0.8
    at = [first + k * step for k in range(len(events))]
    last = at[-1]
    hold, gone = last + 1.6, last + 2.1
    cycle = round(gone + 0.4, 1)
    row_y = [62 + r * 28 for r in range(len(rows))]
    row_x = [40 + depth * 30 for depth, *_ in rows]
    pos_x = 452
    con_x, con_y, con_w = 500, 58, 428
    line_y = [con_y + 50 + k * 17.6 for k in range(len(events))]

    css = f".walk {{ animation: var(--k) {cycle}s cubic-bezier(0.5, 0, 0.3, 1) infinite; }}\n"
    css += ".lit, .walker, .caret { opacity: 0; }\n"

    def spot(r):
        return f"transform: translate({row_x[r] + 12}px, {row_y[r] + 11}px);"

    # The walker hops from node to node
    stops = [(0, f"opacity: 0; {spot(events[0][1])}"), (first - 0.2, "opacity: 0;"), (first, f"opacity: 1; {spot(events[0][1])}")]
    for k in range(1, len(events)):
        stops += [(at[k] - 0.3, spot(events[k - 1][1])), (at[k], spot(events[k][1]))]
    stops += [(hold, "opacity: 1;"), (gone, "opacity: 0;"), (cycle, f"opacity: 0; {spot(events[-1][1])}")]
    css += keyframes("walker", cycle, stops)

    # ... with the console's caret keeping pace a line at a time
    def line(k):
        return f"transform: translateY({line_y[k] - line_y[0]:.1f}px);"

    stops = [(0, f"opacity: 0; {line(0)}"), (first - 0.2, "opacity: 0;"), (first, f"opacity: 1; {line(0)}")]
    for k in range(1, len(events)):
        stops += [(at[k] - 0.3, line(k - 1)), (at[k], line(k))]
    stops += [(hold, "opacity: 1;"), (gone, "opacity: 0;"), (cycle, f"opacity: 0; {line(len(events) - 1)}")]
    css += keyframes("caret", cycle, stops)

    # A node's lit from when it's entered until the walk moves past it (its exit, if it has one)
    for r in range(len(rows)):
        on = next(k for k, (e, i) in enumerate(events) if i == r)
        off = max(k for k, (e, i) in enumerate(events) if i == r)
        start, end = at[on], (at[off + 1] - 0.3 if off + 1 < len(events) else hold)
        css += keyframes(
            f"lit{r}",
            cycle,
            [(0, "opacity: 0;"), (start - 0.15, "opacity: 0;"), (start, "opacity: 1;"), (end, "opacity: 1;"),
             (end + 0.3, "opacity: 0;"), (cycle, "opacity: 0;")],
        )
    # Each event's line is printed as it happens
    for k in range(len(events)):
        css += keyframes(
            f"say{k}",
            cycle,
            [(0, "opacity: 0;"), (at[k] - 0.1, "opacity: 0;"), (at[k] + 0.1, "opacity: 1;"), (hold, "opacity: 1;"),
             (gone, "opacity: 0;"), (cycle, "opacity: 0;")],
        )

    src = WALK_SOURCE.replace("\n", "\\n")
    body = [
        f'<g class="fade">'
        + code(
            t,
            32,
            36,
            12.5,
            [(None, "doc = "), ("cmd", "parse"), (None, "("), ("str", f'"{src}"'), (None, ")")],
        )
        + "</g>"
    ]

    # The tree: elbows from each parent down to its children, then the nodes
    open_: list[int] = []
    for r, (depth, *_) in enumerate(rows):
        del open_[depth:]
        if open_:
            p = open_[-1]
            px, top, mid = row_x[p] + 12, row_y[p] + 22, row_y[r] + 11
            body.append(
                f'<path class="draw" pathLength="1" d="M{px},{top} V{mid - 6} Q{px},{mid} {px + 6},{mid} H{row_x[r]}" '
                f'fill="none" stroke="{t["faint"]}" stroke-opacity="0.7" stroke-width="1.4" '
                f'style="--t:{0.2 + r * 0.05:.2f}s;--d:0.4s"/>'
            )
        open_.append(r)
    body.append(
        code(t, pos_x, row_y[0] - 8, 10.5, [(None, "line:col")], t["faint"], ' text-anchor="end"', "mono fade")
    )
    for r, (depth, kind, detail, pos) in enumerate(rows):
        x, y, color = row_x[r], row_y[r], t[KINDS.get(kind, "muted")]
        w = 22 + len(kind) * 7.9 + (8 + len(detail) * 7.1 if detail else 0) + 12
        body.append(f'<g class="rise" style="--t:{0.15 + r * 0.05:.2f}s">')
        body.append(
            f'<rect x="{x}" y="{y}" width="{num(w)}" height="22" rx="11" fill="{t["surface"]}" stroke="{t["border"]}"/>'
        )
        body.append(
            f'<rect class="walk lit" x="{x}" y="{y}" width="{num(w)}" height="22" rx="11" fill="{color}" '
            f'fill-opacity="0.12" stroke="{color}" stroke-width="1.5" style="--k:lit{r}"/>'
        )
        body.append(f'<circle cx="{x + 12}" cy="{y + 11}" r="3.5" fill="{color}"/>')
        runs = [("kind", kind)] + ([(None, " "), ("detail", detail)] if detail else [])
        spans = "".join(
            f'<tspan font-weight="650">{escape(text)}</tspan>'
            if part == "kind"
            else f'<tspan fill="{t["muted"]}" font-size="11.5">{escape(text.replace(" ", NBSP))}</tspan>'
            if part == "detail"
            else NBSP
            for part, text in runs
        )
        body.append(f'<text class="mono" x="{x + 22}" y="{y + 15.5}" font-size="13" fill="{t["ink"]}">{spans}</text>')
        # (Where in the source it came from, with a leader across to it)
        body.append(
            f'<line x1="{num(x + w + 8)}" y1="{y + 11}" x2="{num(pos_x - len(pos) * 6.9 - 8)}" y2="{y + 11}" '
            f'stroke="{t["faint"]}" stroke-opacity="0.6" stroke-dasharray="0 5" stroke-linecap="round"/>'
        )
        body.append(code(t, pos_x, y + 15, 11.5, [(None, pos)], t["faint"], ' text-anchor="end"'))
        body.append(
            code(t, pos_x, y + 15, 11.5, [(None, pos)], color, f' text-anchor="end" style="--k:lit{r}"', "mono walk lit")
        )
        body.append("</g>")
    body.append(
        f'<g class="walk walker" style="--k:walker"><circle r="7" fill="none" stroke="{t["accent"]}" stroke-width="2"/>'
        f'<circle r="11" fill="{t["accent"]}" fill-opacity="0.18"/></g>'
    )

    # The console
    body.append(f'<g class="rise" style="--t:0.3s">')
    body.append(
        f'<rect x="{con_x}" y="{con_y}" width="{con_w}" height="{H - con_y - 18}" rx="10" fill="{t["surface"]}" stroke="{t["border"]}"/>'
    )
    for i, light in enumerate(("html", "man", "commonmark")):
        body.append(f'<circle cx="{con_x + 18 + i * 14}" cy="{con_y + 16}" r="4.5" fill="{t[light]}"/>')
    body.append(
        code(
            t,
            con_x + 68,
            con_y + 20,
            12,
            [(None, "for event, node in doc."), ("cmd", "walk"), (None, "(): ...")],
            t["muted"],
        )
    )
    body.append(f'<line x1="{con_x}" y1="{con_y + 32}" x2="{con_x + con_w}" y2="{con_y + 32}" stroke="{t["border"]}"/>')
    body.append("</g>")
    body.append(
        f'<rect class="walk caret" x="{con_x + 10}" y="{line_y[0] - 13}" width="{con_w - 20}" height="18" rx="5" '
        f'fill="{t["accent"]}" fill-opacity="0.14" style="--k:caret"/>'
    )
    for k, (event, r) in enumerate(events):
        depth, kind, detail, _ = rows[r]
        runs = [
            ("enter" if event == "enter" else "exit", f"{event:<6}"),
            (None, "  " * depth),
            ("kind", kind),
        ] + ([(None, "  "), ("detail", detail)] if detail and event == "enter" else [])
        spans = "".join(
            f'<tspan fill="{t["commonmark"] if part == "enter" else t["html"]}">{escape(text.replace(" ", NBSP))}</tspan>'
            if part in ("enter", "exit")
            else f'<tspan fill="{t["muted"]}">{escape(text.replace(" ", NBSP))}</tspan>'
            if part == "detail"
            else escape(text.replace(" ", NBSP))
            for part, text in runs
        )
        body.append(
            f'<text class="mono walk" x="{con_x + 20}" y="{num(line_y[k])}" font-size="12.5" fill="{t["ink"]}" '
            f'style="--k:say{k}">{spans}</text>'
        )

    title = (
        "parse() turns Markdown into a tree of nodes, and walk() visits each one, entering it "
        "and (for container nodes) exiting it after its children."
    )
    return svg(t, W, H, title, css, [], body)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, draw in (("hero", hero), ("formats", formats), ("race", race), ("tree", tree)):
        for theme, t in THEMES.items():
            path = OUT / f"{name}.{theme}.svg"
            path.write_text(draw(t), encoding="utf-8")
            print(f"wrote {path.relative_to(OUT.parent.parent)} ({path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
