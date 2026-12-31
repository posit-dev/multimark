"""The User Guide's diagrams, drawn as SVG as their pages are rendered.

A page draws its diagram in a hidden cell, and gets back an HTML figure: the diagram's
description, which is what a screen reader reads (and what the page's Markdown copy keeps),
and the SVG, in a script that `assets/diagrams/diagrams.js` takes it from. (In a script, the
SVG stays out of the Markdown copy, which would otherwise have it as an image.) The SVG is the
whole diagram, so with reduced motion it's shown as it stands. Otherwise the script draws it in
as it comes into view, and then plays the motion that's listed with it on a loop: packets going
along its edges, its parts lit in turn and its labels changed. The colors are the homepage's,
from `assets/diagrams/diagrams.css`, so they follow the site's light and dark modes, and the
tree on the Parsing page is the page's own, as `parse()` gives it.
"""

from __future__ import annotations

import json
import math
from html import escape

from IPython.display import HTML

W = 696  # (the width of the page's column, so a unit is about a pixel)
NBSP = "\u00a0"
FORMATS = ("html", "latex", "man", "commonmark", "xml", "plaintext")
REFERENCE = "../reference/{}.html"

# The colors of the node types, as on the homepage
KINDS = {
    "document": "ink",
    "heading": "html",
    "paragraph": "latex",
    "emph": "man",
    "strong": "man",
    "text": "commonmark",
    "code": "xml",
    "link": "xml",
    "image": "xml",
    "math": "plaintext",
}

ROW = 19  # (a row in a group of functions)
HEAD = 25  # (the space for a group's header)
PAD = 7


def num(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def width(text: str, size: float, mono: bool = False) -> float:
    """About how wide a line of text is (a little generously, for Lato)."""
    return len(text) * size * (0.6 if mono else 0.54)


def code(text: str) -> str:
    """Code for a <text>, with its spaces kept."""
    return escape(text).replace(" ", NBSP)


def text(x: float, y: float, body: str, cls: str = "", anchor: str = "") -> str:
    """A <text> (with a body that's already escaped)."""
    c = f' class="{cls}"' if cls else ""
    a = f' text-anchor="{anchor}"' if anchor else ""
    return f'<text{c} x="{num(x)}" y="{num(y)}"{a}>{body}</text>'


def rect(x: float, y: float, w: float, h: float, rx: float = 10, cls: str = "mm-dg-box") -> str:
    return f'<rect class="{cls}" x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" rx="{num(rx)}"/>'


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


def series(items: list[str]) -> str:
    return items[0] if len(items) == 1 else " and ".join(items) if len(items) == 2 else ", ".join(items[:-1]) + ", and " + items[-1]


class Figure:
    """A diagram being drawn: its SVG, and the motion to play over it.

    The parts that move or change have keys (as `data-k`), and the motion is a list of what
    happens to them and when, in ms from the start of the loop: a packet going along an edge,
    a part given a class for a time (`mm-on`, to light it), and a label changed.
    """

    def __init__(self, name: str, height: float):
        self.name = name
        self.height = height
        self.defs: list[str] = []
        self.body: list[str] = []
        self.packets: list[str] = []  # (drawn last, over everything else)
        self.moves: list[list] = []
        self.lights: list[list] = []
        self.says: list[list] = []
        self.revealed = 0.0
        self.loop = 0.0

    def attrs(self, k: str = "", cls: str = "", t: float | None = None, how: str = "rise", d: float = 500) -> str:
        """A part's attributes: its key, its classes and when it's brought in (`how`: rising
        into place, fading in or drawn along), t ms into the reveal."""
        classes = cls.split()
        extra = f' data-k="{k}"' if k else ""
        if t is not None:
            classes.append(f"mm-dg-{how}")
            extra += f' data-t="{t:.0f}" data-d="{d:.0f}"'
            self.revealed = max(self.revealed, t + d)
        return (f' class="{" ".join(classes)}"' if classes else "") + extra

    def add(self, *markup: str) -> None:
        self.body.extend(markup)

    def packet(self, kind: str = "accent") -> str:
        k = f"p{len(self.packets)}"
        self.packets.append(
            f'<g class="mm-dg-packet mm-k-{kind}" data-k="{k}"><circle class="mm-dg-halo" r="8"/><circle r="4"/></g>'
        )
        return k

    def move(self, packet: str, edge: str, at: float, dur: float, back: bool = False) -> None:
        self.moves.append([packet, edge, round(at), round(dur), back])

    def light(self, k: str, start: float, end: float, cls: str = "mm-on") -> None:
        self.lights.append([k, round(start), round(end), cls])

    def say(self, k: str, at: float, markup: str) -> None:
        self.says.append([k, round(at), markup])

    def html(self, alt: str) -> HTML:
        svg = (
            f'<svg class="mm-dg-art" viewBox="0 0 {W} {num(self.height)}" aria-hidden="true">'
            + (f"<defs>{''.join(self.defs)}</defs>" if self.defs else "")
            + "".join(self.body)
            + "".join(self.packets)
            + "</svg>"
        )
        data = {
            "svg": svg,
            "loop": round(self.loop),
            "reveal": round(self.revealed),
            "moves": self.moves,
            "lights": self.lights,
            "says": self.says,
        }
        # (with "</" escaped, so nothing in it can end the script)
        payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
        return HTML(
            f'<div class="mm-dg mm-dg-{self.name}">\n'
            f'<p class="visually-hidden">{escape(alt)}</p>\n'
            '<div class="mm-dg-stage">\n'
            f'<div class="mm-dg-canvas" style="aspect-ratio: {W} / {num(self.height)}"></div>\n'
            "</div>\n"
            f'<script type="application/json" class="mm-dg-data">{payload}</script>\n'
            "</div>\n"
        )


# ── The pieces ───────────────────────────────────────────────────────────────────────────────


def box(fig: Figure, k: str, x: float, y: float, w: float, h: float, inner: str, *, t: float,
        kind: str = "accent", cls: str = "", rx: float = 10, href: str = "") -> None:
    """A box (with what's in it), which is lit in its kind's color."""
    g = f'<g{fig.attrs(k, f"mm-dg-part mm-k-{kind} {cls}", t=t)}>{rect(x, y, w, h, rx)}{inner}</g>'
    fig.add(f'<a href="{href}" tabindex="-1">{g}</a>' if href else g)


def edge(fig: Figure, k: str, points: list[tuple[float, float]], *, t: float, d: float = 400,
         kind: str = "accent", dashed: bool = False, head: bool = True, r: float = 7) -> None:
    """An edge through the points, ending in an arrowhead (unless `head=False`)."""
    # (leaving out the points that don't turn it, so a fork's straight branch is a line)
    points = [
        b for a, b, c in zip([None, *points], points, [*points[1:], None])
        if a is None or c is None or abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) > 1e-6
    ]
    tip = ""
    if head:
        (ax, ay), (bx, by) = points[-2], points[-1]
        n = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / n, (by - ay) / n
        cx, cy = bx - ux * 7.5, by - uy * 7.5
        points[-1] = (bx - ux * 5, by - uy * 5)
        tip = (
            f'<path{fig.attrs(cls="mm-dg-head", t=t + d - 150, how="fade", d=250)} '
            f'd="M{num(bx)},{num(by)}L{num(cx - uy * 4.2)},{num(cy + ux * 4.2)}L{num(cx + uy * 4.2)},{num(cy - ux * 4.2)}Z"/>'
        )
    # (a dashed edge fades in, since drawing it along would show it solid until it's done)
    line = fig.attrs(cls="mm-dg-line", t=t, how="fade" if dashed else "draw", d=d)
    cls = f"mm-dg-edge mm-k-{kind}" + (" mm-dg-dashed" if dashed else "")
    fig.add(f'<g class="{cls}" data-k="{k}"><path{line} d="{rounded(points, r)}"/>{tip}</g>')


def chip(fig: Figure, k: str, cx: float, cy: float, label: str, *, t: float, kind: str = "accent",
         cls: str = "", href: str = "") -> None:
    """A label on a pill, in code (with an edge under it, say)."""
    w, h = width(label, 11, mono=True) + 16, 19
    g = (
        f'<g{fig.attrs(k, f"mm-dg-chip mm-k-{kind} {cls}", t=t, how="fade")}>'
        + rect(cx - w / 2, cy - h / 2, w, h, h / 2)
        + text(cx, cy + 3.8, code(label), "mm-dg-code mm-dg-chip-text", "middle")
        + "</g>"
    )
    fig.add(f'<a href="{href}" tabindex="-1">{g}</a>' if href else g)


def rows(x: float, y: float, w: float, key: str, items: list[tuple[str, str, str]]) -> str:
    """Functions in rows from y, each with a dot in its color and a link to its page."""
    out = []
    for i, (label, kind, href) in enumerate(items):
        ry = y + i * ROW
        out.append(
            f'<a href="{href}" tabindex="-1"><g class="mm-dg-row mm-k-{kind}" data-k="{key}-{i}">'
            + rect(x + 5, ry, w - 10, ROW, 5, "mm-dg-hit")
            + f'<circle class="mm-dg-dot" cx="{num(x + 15)}" cy="{num(ry + ROW / 2)}" r="3"/>'
            + text(x + 26, ry + ROW / 2 + 4, code(label), "mm-dg-code")
            + "</g></a>"
        )
    return "".join(out)


def group(fig: Figure, key: str, x: float, y: float, w: float, title: str,
          items: list[tuple[str, str, str]], *, t: float) -> float:
    """A box of functions under a header (if it has one), and its height."""
    top = HEAD if title else PAD
    h = top + len(items) * ROW + PAD
    head = text(x + 13, y + 16.5, escape(title.upper()), "mm-dg-eyebrow") if title else ""
    box(fig, key, x, y, w, h, head + rows(x, y + top, w, key, items), t=t)
    return h


def light_group(fig: Figure, key: str, count: int, at: float, hold: float = 1500, step: float = 130) -> None:
    """A group lit, and its rows lit in turn."""
    fig.light(key, at, at + hold)
    for i in range(count):
        fig.light(f"{key}-{i}", at + 100 + i * step, at + 650 + i * step)


# ── How the pieces fit ───────────────────────────────────────────────────────────────────────


def pipeline(alt: str) -> HTML:
    """The text parsed into a tree (healed first, with `partial=True`), and the tree written
    out by the renderers, as JSON, and in pieces by the functions that take what they need."""
    ref = REFERENCE.format
    groups = [
        ("render", "Renderers", [(f"markdown_to_{f}()", f, ref(f"markdown_to_{f}")) for f in FORMATS]),
        ("json", "JSON", [("markdown_to_json()", "accent", ref("markdown_to_json"))]),
        (
            "take",
            "Extracting and chunking",
            [(f"{f}()", "accent", ref(f)) for f in ("extract_code", "extract_tables", "chunk_markdown")],
        ),
    ]
    gx, gw, gap = 476, 208, 12
    heights = [HEAD + len(items) * ROW + PAD for _, _, items in groups]
    tops = [14 + sum(heights[:i]) + gap * i for i in range(len(groups))]
    mids = [y + h / 2 for y, h in zip(tops, heights)]
    cy = mids[1]
    fig = Figure("pipeline", tops[-1] + heights[-1] + 14)

    # The Markdown, with its markup in color
    mx, mw, mh = 12, 100, 108
    my = cy - mh / 2
    sample = [[("#", True), (" Notes", False)], [("Some ", False), ("*", True), ("text", False), ("*", True)],
              [("- [x]", True), (" done", False)]]
    lines = "".join(
        text(mx + 12, my + 54 + i * 18,
             "".join(f'<tspan class="mm-dg-mark">{code(s)}</tspan>' if mark else code(s) for s, mark in line),
             "mm-dg-code mm-dg-small-code")
        for i, line in enumerate(sample)
    )
    box(fig, "md", mx, my, mw, mh,
        text(mx + 12, my + 22, "Markdown", "mm-dg-bold")
        + f'<path class="mm-dg-rule" d="M{num(mx + 12)},{num(my + 33)}H{num(mx + mw - 12)}"/>' + lines, t=0)

    # cmark-gfm, which parses it (from the text as it is, or once it's healed)
    px, pw, ph = 156, 140, 70
    pc = px + pw / 2
    box(fig, "cmark", px, cy - ph / 2, pw, ph,
        text(pc, cy - 12, "cmark-gfm", "mm-dg-bold", "middle")
        + text(pc, cy + 6, "parses it, with the", "mm-dg-small", "middle")
        + text(pc, cy + 20, "extensions and options", "mm-dg-small", "middle"), t=180)
    hw, hh = 72, 26
    hy = cy - ph / 2 - 34 - hh
    box(fig, "heal", pc - hw / 2, hy, hw, hh, text(pc, hy + hh / 2 + 4, "heal()", "mm-dg-code", "middle"),
        t=420, href=ref("heal"))

    # The tree, and the Node that parse() gives for it
    tx, tw, th = 336, 104, 88
    tc = tx + tw / 2
    spots = {"doc": (tc, cy - 5), "h": (tc - 20, cy + 11), "p": (tc + 18, cy + 11), "t1": (tc - 20, cy + 27),
             "t2": (tc + 4, cy + 27), "s": (tc + 18, cy + 27), "t3": (tc + 32, cy + 27)}
    kinds = {"doc": "ink", "h": "html", "p": "latex", "t1": "commonmark", "t2": "commonmark", "s": "man",
             "t3": "commonmark"}
    links = [("doc", "h"), ("doc", "p"), ("h", "t1"), ("p", "t2"), ("p", "s"), ("p", "t3")]
    glyph = "".join(
        f'<path class="mm-dg-twig" d="M{num(spots[a][0])},{num(spots[a][1])}L{num(spots[b][0])},{num(spots[b][1])}"/>'
        for a, b in links
    ) + "".join(
        f'<circle class="mm-dg-dot mm-k-{kinds[n]}" cx="{num(x)}" cy="{num(y)}" r="{3.6 if n == "doc" else 3.2}"/>'
        for n, (x, y) in spots.items()
    )
    box(fig, "tree", tx, cy - th / 2, tw, th, text(tc, cy - 22, "The tree", "mm-dg-bold", "middle") + glyph, t=360)
    fig.add(
        f'<a href="{ref("parse")}" tabindex="-1"><g{fig.attrs(cls="mm-dg-caption", t=520, how="fade")}>'
        + text(tc, cy + th / 2 + 17, '<tspan class="mm-dg-code mm-dg-small-code">parse()</tspan> gives it', "mm-dg-small", "middle")
        + text(tc, cy + th / 2 + 31, 'as <tspan class="mm-dg-code mm-dg-small-code">Node</tspan>s', "mm-dg-small", "middle")
        + "</g></a>"
    )

    # The renderers and the rest, which the tree goes out to
    for n, ((key, title, items), y) in enumerate(zip(groups, tops)):
        group(fig, key, gx, y, gw, title, items, t=640 + 110 * n)

    # The edges (drawn in after the boxes they join)
    edge(fig, "md-cmark", [(mx + mw, cy), (px, cy)], t=150)
    edge(fig, "md-heal", [(mx + mw / 2, my), (mx + mw / 2, hy + hh / 2), (pc - hw / 2, hy + hh / 2)], t=300, dashed=True)
    edge(fig, "heal-cmark", [(pc, hy + hh), (pc, cy - ph / 2)], t=520, dashed=True)
    edge(fig, "cmark-tree", [(px + pw, cy), (tx, cy)], t=330)
    trunk = (tx + tw + gx) / 2
    for (key, *_), mid in zip(groups, mids):
        edge(fig, f"to-{key}", [(tx + tw, cy), (trunk, cy), (trunk, mid), (gx, mid)], t=520)
    chip(fig, "partial", (mx + mw / 2 + pc - hw / 2) / 2 + 2, hy + hh / 2, "partial=True", t=450, href="streaming.html")

    # The text goes through, straight to cmark-gfm and then by way of heal()
    spine = fig.packet()
    branches = [fig.packet() for _ in groups]

    def run(t: float, healed: bool) -> float:
        fig.light("md", t, t + 900)
        if healed:
            fig.light("partial", t + 150, t + 1500)
            fig.move(spine, "md-heal", t + 250, 750)
            fig.light("md-heal", t + 250, t + 1250)
            fig.light("heal", t + 950, t + 1750)
            fig.move(spine, "heal-cmark", t + 1150, 450)
            fig.light("heal-cmark", t + 1150, t + 1800)
            t += 1600
        else:
            fig.move(spine, "md-cmark", t + 250, 500)
            fig.light("md-cmark", t + 250, t + 1000)
            t += 750
        fig.light("cmark", t, t + 950)
        fig.move(spine, "cmark-tree", t + 350, 450)
        fig.light("cmark-tree", t + 350, t + 1050)
        t += 800
        fig.light("tree", t, t + 1150)
        for (key, *_), p in zip(groups, branches):
            fig.move(p, f"to-{key}", t + 300, 550)
            fig.light(f"to-{key}", t + 300, t + 1150)
        t += 850
        for key, _, items in groups:
            light_group(fig, key, len(items), t)
        return t + 1700

    fig.loop = run(run(0, False) + 300, True) + 500
    return fig.html(alt)


# ── The tree and its walk ────────────────────────────────────────────────────────────────────


def tree(doc) -> HTML:
    """A parsed tree, with its nodes numbered in the order that `walk()` comes to them, and the
    walk going through it, node by node."""
    nodes: list[dict] = []
    events: list[tuple[str, int]] = []
    index: dict = {}
    for event, node in doc.walk():
        if event == "exit":
            events.append(("exit", index[node]))
            continue
        kind = node.type_string
        if kind == "heading":
            detail = f"level {node.heading_level}"
        elif kind in ("link", "image"):
            detail = node.url or ""
        elif node.literal is not None:
            literal = node.literal if len(node.literal) <= 24 else node.literal[:23] + "…"
            detail = f'"{literal}"'
        else:
            detail = ""
        parent = index.get(node.parent) if node.parent is not None else None
        index[node] = len(nodes)
        nodes.append({"kind": kind, "detail": detail, "parent": parent, "kids": [],
                      "depth": 0 if parent is None else nodes[parent]["depth"] + 1})
        if parent is not None:
            nodes[parent]["kids"].append(len(nodes) - 1)
        events.append(("enter", len(nodes) - 1))

    # Laid out from the top down, each node over the middle of its children
    gap, top, level, h = 18, 46, 78, 40
    for n in nodes:
        n["w"] = 30 + max(width(n["kind"], 12, mono=True), width(n["detail"], 11, mono=True)) + 12

    def span(i: int) -> float:
        n = nodes[i]
        kids = sum(span(c) for c in n["kids"]) + gap * (len(n["kids"]) - 1)
        n["span"] = max(n["w"], kids)
        return n["span"]

    def place(i: int, left: float) -> None:
        n = nodes[i]
        n["y"] = top + n["depth"] * level
        if n["kids"]:
            x = left + (n["span"] - (sum(nodes[c]["span"] for c in n["kids"]) + gap * (len(n["kids"]) - 1))) / 2
            for c in n["kids"]:
                place(c, x)
                x += nodes[c]["span"] + gap
            mid = (nodes[n["kids"][0]]["x"] + nodes[n["kids"][-1]]["x"]) / 2
            n["x"] = min(max(mid, left + n["w"] / 2), left + n["span"] - n["w"] / 2)
        else:
            n["x"] = left + n["span"] / 2

    place(0, (W - span(0)) / 2)
    fig = Figure("tree", top + max(n["depth"] for n in nodes) * level + h / 2 + 20)

    # The edges, down from each node to its children (behind the nodes)
    for i, n in enumerate(nodes):
        if n["parent"] is None:
            continue
        p = nodes[n["parent"]]
        a, b = (p["x"], p["y"] + h / 2), (n["x"], n["y"] - h / 2)
        mid = p["y"] + level / 2
        points = [a, b] if abs(a[0] - b[0]) < 0.5 else [a, (a[0], mid), (b[0], mid), b]
        edge(fig, f"e{i}", points, t=250 + n["depth"] * 220, d=300, kind=KINDS.get(n["kind"], "accent"),
             head=False, r=8)

    for i, n in enumerate(nodes):
        x, y = n["x"] - n["w"] / 2, n["y"] - h / 2
        if n["detail"]:
            words = text(x + 30, n["y"] - 3, code(n["kind"]), "mm-dg-code mm-dg-bold") + text(
                x + 30, n["y"] + 12, code(n["detail"]), "mm-dg-code mm-dg-small-code mm-dg-muted")
        else:
            words = text(x + 30, n["y"] + 4.2, code(n["kind"]), "mm-dg-code mm-dg-bold")
        badge = (
            f'<circle class="mm-dg-badge" cx="{num(x + 15)}" cy="{num(n["y"])}" r="8.5"/>'
            + text(x + 15, n["y"] + 3.4, str(i + 1), "mm-dg-code mm-dg-badge-num", "middle")
        )
        box(fig, f"n{i}", x, y, n["w"], h, badge + words, t=n["depth"] * 220 + i * 25,
            kind=KINDS.get(n["kind"], "accent"), cls="mm-dg-node", rx=8)

    # What walk() just yielded
    def event_chip(event: str, name: str) -> str:
        if event:
            body = f'<tspan class="mm-dg-ev-{event}">{event}</tspan>{NBSP}{code(name)}'
            w = width(f"{event} {name}", 11.5, mono=True) + 20
        else:
            body = f'<tspan class="mm-dg-muted">{code(name)}</tspan>'
            w = width(name, 11.5, mono=True) + 20
        return rect(14, 12, w, 24, 12) + text(24, 28, body, "mm-dg-code mm-dg-event")

    fig.add(f'<g{fig.attrs("ev", "mm-dg-chip", t=0, how="fade")}>{event_chip("", "doc.walk()")}</g>')

    # The walker goes from node to node (up to where their paths meet, and down), lighting
    # each until the walk is through with it
    step, first = 720, 600
    at = [first + k * step for k in range(len(events))]
    end = at[-1] + 1500
    walker = fig.packet()

    def chain(i: int) -> list[int]:
        out = [i]
        while nodes[out[-1]]["parent"] is not None:
            out.append(nodes[out[-1]]["parent"])
        return out

    for k, (event, i) in enumerate(events):
        fig.say("ev", at[k], event_chip(event, nodes[i]["kind"]))
        if k == 0:
            continue
        up, down = chain(events[k - 1][1]), chain(i)
        meet = next(j for j in up if j in down)
        legs = [(j, True) for j in up[: up.index(meet)]] + [(j, False) for j in reversed(down[: down.index(meet)])]
        for n, (j, back) in enumerate(legs):
            fig.move(walker, f"e{j}", at[k] - 460 + n * 420 / len(legs), 420 / len(legs), back)
    fig.say("ev", end, event_chip("", "doc.walk()"))

    for i in range(len(nodes)):
        ks = [k for k, (_, j) in enumerate(events) if j == i]
        if len(ks) > 1:
            off = at[ks[-1]] + 300
        else:
            off = at[ks[0] + 1] - 380 if ks[0] + 1 < len(events) else end
        fig.light(f"n{i}", at[ks[0]], off)
        fig.light(f"n{i}", off, end, "mm-left")
        if nodes[i]["parent"] is not None:
            fig.light(f"e{i}", at[ks[0]] - 100, off)
    fig.loop = end + 900

    def name(i: int, full: bool) -> str:
        n = nodes[i]
        return f"{i + 1} {n['kind']}" + (f" ({n['detail']})" if full and n["detail"] else "")

    holds = [
        f"{name(i, i == 0)} holds {series([name(c, True) for c in n['kids']])}."
        for i, n in enumerate(nodes)
        if n["kids"]
    ]
    alt = "The tree, with its nodes numbered in the order that walk() comes to them. " + " ".join(holds)
    return fig.html(alt)


# ── A leak, with and without url_filter= ─────────────────────────────────────────────────────


def leak(alt: str) -> HTML:
    """An image's URL taking a secret out of a chat, and url_filter= keeping it in."""
    lanes = {"model": 96, "app": 264, "browser": 432, "site": 600}
    fig = Figure("leak", 400)
    bottom = fig.height - 12

    # The four of them, and their lifelines
    for n, (key, label, mono) in enumerate(
        [("model", "Model", False), ("app", "App", False), ("browser", "Browser", False),
         ("site", "attacker.example", True)]
    ):
        x = lanes[key]
        w = max(84, width(label, 12, mono) + 30)
        fig.add(f'<path{fig.attrs(cls="mm-dg-life", t=120 + n * 80, how="fade", d=600)} d="M{x},44V{bottom}"/>')
        box(fig, key, x - w / 2, 14, w, 30,
            text(x, 33.5, code(label) if mono else escape(label), "mm-dg-code" if mono else "mm-dg-bold", "middle"),
            t=n * 80, kind="html" if key == "site" else "accent", rx=15)

    # The model, reading what it was told to do
    box(fig, "note", lanes["model"] - 62, 60, 124, 40,
        text(lanes["model"], 76, "Reads hidden", "mm-dg-small mm-dg-ink", "middle")
        + text(lanes["model"], 90.5, "instructions", "mm-dg-small mm-dg-ink", "middle"),
        t=380, kind="html", cls="mm-dg-note", rx=6)
    edge(fig, "m1", [(lanes["model"], 142), (lanes["app"], 142)], t=520)
    chip(fig, "secret", (lanes["model"] + lanes["app"]) / 2, 124, "![](…/log?d=secret)", t=640, kind="html")

    # Without url_filter=, and with it
    def band(key: str, y: float, h: float, label: str, kind: str, inner: str, t: float) -> None:
        w = width(label, 11, mono=True) + 18
        fig.add(
            f'<g{fig.attrs(key, f"mm-dg-band mm-k-{kind}", t=t)}>'
            + rect(10, y, W - 20, h, 10, "mm-dg-band-bg")
            + rect(20, y + 8, w, 19, 9.5, "mm-dg-band-tab")
            + text(20 + w / 2, y + 21.5, code(label), "mm-dg-code mm-dg-small-code mm-dg-band-label", "middle")
            + inner
            + "</g>"
        )

    def arrow(k: str, a: str, b: str, y: float, label: str, *, t: float, kind: str, mono: bool = False) -> str:
        (x1, x2) = lanes[a], lanes[b]
        mark = (
            text((x1 + x2) / 2, y - 9, code(label), "mm-dg-code mm-dg-small-code", "middle")
            if mono else text((x1 + x2) / 2, y - 9, escape(label), "mm-dg-label", "middle")
        )
        return (
            f'<g class="mm-dg-edge mm-k-{kind}" data-k="{k}">'
            f'<path{fig.attrs(cls="mm-dg-line", t=t, how="draw", d=400)} d="M{x1},{y}H{x2 - 5}"/>'
            f'<path{fig.attrs(cls="mm-dg-head", t=t + 250, how="fade", d=250)} '
            f'd="M{x2},{y}L{x2 - 7.5},{y - 4.2}L{x2 - 7.5},{y + 4.2}Z"/>'
            f'<g{fig.attrs(t=t + 150, how="fade")}>{mark}</g></g>'
        )

    band("without", 162, 112, "without url_filter=", "html",
         arrow("a1", "app", "browser", 216, "HTML with the image", t=900, kind="html")
         + arrow("a2", "browser", "site", 256, "GET /log?d=secret", t=1100, kind="html", mono=True), t=760)
    blocked = (
        f'<g class="mm-dg-blocked"><circle cx="{lanes["browser"] + 28}" cy="361" r="6"/>'
        f'<path d="M{lanes["browser"] + 23.8},356.8L{lanes["browser"] + 32.2},365.2"/></g>'
    )
    band("with", 286, 100, "with url_filter=", "commonmark",
         arrow("b1", "app", "browser", 334, "HTML without the image", t=1200, kind="commonmark")
         + f'<g{fig.attrs("none", "mm-dg-part mm-dg-note mm-k-commonmark", t=1400)}>'
         + rect(lanes["browser"] - 12, 348, lanes["site"] - lanes["browser"] + 24 + 40, 26, 6)
         + blocked
         + text(lanes["browser"] + 42, 365.5, "Nothing is fetched", "mm-dg-label")
         + "</g>", t=1050)

    # The same reply twice: once with nothing in the way, and once with url_filter=
    def run(t: float, filtered: bool) -> float:
        p = fig.packet("html")
        here, there = ("with", "without") if filtered else ("without", "with")
        fig.light("note", t, t + 1100)
        fig.move(p, "m1", t + 500, 700)
        fig.light("m1", t + 500, t + 1500)
        fig.light("secret", t + 500, t + 1500)
        fig.light(here, t + 1200, t + 4100)
        fig.light(there, t + 1200, t + 4100, "mm-dim")
        if filtered:
            q = fig.packet("commonmark")
            fig.move(q, "b1", t + 1350, 700)
            fig.light("b1", t + 1350, t + 2600)
            fig.light("none", t + 2000, t + 3900)
        else:
            fig.move(p, "a1", t + 1350, 700)
            fig.light("a1", t + 1350, t + 2600)
            fig.move(p, "a2", t + 2150, 700)
            fig.light("a2", t + 2150, t + 3400)
            fig.light("site", t + 2800, t + 3900)
        return t + 4400

    fig.loop = run(run(0, False), True) + 400
    return fig.html(alt)


# ── Markdown at both ends of an LLM app ──────────────────────────────────────────────────────


def llm_flow(alt: str) -> HTML:
    """The documents going into a model, and its replies coming out, with what multimark has
    for each."""
    shown = [("partial=True", "accent", "#showing-a-reply-as-it-streams"), ("url_filter=", "accent", "#keeping-a-reply-safe")]
    used = [("extract_code()", "accent", "#taking-whats-needed-out-of-a-reply"),
            ("extract_tables()", "accent", "#taking-whats-needed-out-of-a-reply"),
            ("markdown_to_json()", "accent", "#sending-the-tree-to-a-front-end")]
    prep = [("chunk_markdown()", "accent", "#chunks-for-retrieval"),
            ("markdown_to_plaintext()", "accent", "#plain-text-for-embeddings-and-token-counts"),
            ("markdown_to_commonmark()", "accent", "#cache-keys-and-finding-copies")]

    gx, gw, gy = 496, 188, 46
    h1 = HEAD + len(shown) * ROW + PAD
    h2 = HEAD + len(used) * ROW + PAD
    y2 = gy + h1 + 12
    cy = (gy + y2 + h2) / 2
    fig = Figure("llm", y2 + h2 + 14)

    # Where the page goes into each end
    for x, label, href, end in [(12, "The documents going in", "#the-documents-going-in", 320),
                                (gx, "The replies coming out", "#the-replies-coming-out", gx + gw)]:
        fig.add(
            f'<a href="{href}" tabindex="-1"><g{fig.attrs(cls="mm-dg-zone", t=0, how="fade")}>'
            + text(x, 22, escape(label), "mm-dg-zone-label")
            + f'<path class="mm-dg-rule" d="M{x},31H{end}"/></g></a>'
        )

    # The documents, and what's done with them before they go into the prompt
    pages = "".join(rect(18 + 7 * n, cy - 38 + 5 * n, 44, 56, 5, "mm-dg-page") for n in range(3))
    marks = (
        text(39, cy - 4, '<tspan class="mm-dg-mark">#</tspan>', "mm-dg-code mm-dg-small-code")
        + "".join(f'<path class="mm-dg-scribble" d="M{48 if n == 0 else 39},{cy - 8 + n * 9}H{66 - 6 * (n % 2)}"/>'
                  for n in range(4))
    )
    box(fig, "docs", 10, cy - 46, 70, 92, pages + marks + text(47, cy + 40, "Documents", "mm-dg-bold mm-dg-label", "middle"),
        t=100, cls="mm-dg-docs")
    ph = PAD + len(prep) * ROW + PAD
    group(fig, "prep", 112, cy - ph / 2, 208, "", prep, t=220)

    # The model
    mx, r = 398, 34
    fig.defs.append(
        '<linearGradient id="mm-dg-llm-spectrum" x1="0" y1="0" x2="1" y2="1">'
        + "".join(f'<stop offset="{n / 5:.2f}" style="stop-color: var(--mm-{f})"/>' for n, f in enumerate(FORMATS))
        + "</linearGradient>"
    )
    fig.add(
        f'<g{fig.attrs("model", "mm-dg-model", t=380)}>'
        f'<circle class="mm-dg-model-ring" cx="{mx}" cy="{num(cy)}" r="{r + 6}"/>'
        f'<circle class="mm-dg-model-body" cx="{mx}" cy="{num(cy)}" r="{r}" stroke="url(#mm-dg-llm-spectrum)"/>'
        + text(mx, cy + 4.5, "Model", "mm-dg-bold", "middle")
        + "</g>"
    )

    # The replies, and what's done with them
    group(fig, "shown", gx, gy, gw, "Shown in the app", shown, t=560)
    group(fig, "used", gx, y2, gw, "Used by the app's code", used, t=640)

    edge(fig, "docs-prep", [(82, cy), (112, cy)], t=200, d=250)
    edge(fig, "prep-model", [(320, cy), (mx - r, cy)], t=330, d=300)
    fig.add(f'<g{fig.attrs(t=430, how="fade")}>{text((320 + mx - r) / 2, cy - 8, "prompt", "mm-dg-small", "middle")}</g>')
    trunk = (mx + r + gx) / 2 + 2
    for key, mid in [("shown", gy + h1 / 2), ("used", y2 + h2 / 2)]:
        edge(fig, f"to-{key}", [(mx + r, cy), (trunk, cy), (trunk, mid), (gx, mid)], t=500, d=350)
    fig.add(f'<g{fig.attrs(t=600, how="fade")}>{text((mx + r + trunk) / 2, cy - 8, "reply", "mm-dg-small", "middle")}</g>')

    # A document goes in, and a reply comes out
    fig.light("docs", 0, 900)
    p = fig.packet()
    fig.move(p, "docs-prep", 250, 450)
    fig.light("docs-prep", 250, 1000)
    light_group(fig, "prep", len(prep), 700, hold=1300, step=150)
    fig.move(p, "prep-model", 1550, 550)
    fig.light("prep-model", 1550, 2300)
    fig.light("model", 2100, 3300)
    for key, items, t in [("shown", shown, 3250), ("used", used, 3350)]:
        q = fig.packet()
        fig.move(q, f"to-{key}", 2750, 550)
        fig.light(f"to-{key}", 2750, 3600)
        light_group(fig, key, len(items), t, hold=1600, step=150)
    fig.loop = 5600
    return fig.html(alt)
