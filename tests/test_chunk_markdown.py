import dataclasses
import re
from pathlib import Path

import pytest
from spec_parser import load_fixtures

from multimark import Chunk, NodeType, chunk_markdown, extract_code, parse

EXTENSIONS = ["table", "strikethrough", "autolink", "tasklist", "math"]

ROOT = Path(__file__).resolve().parent.parent
CORPUS = [ROOT / "README.md", *sorted((ROOT / "user_guide").glob("*.qmd"))]

DOC = """\
# Widgets

Widgets come in two sizes.

## Installing

Install them with pip.

## Using

Make a widget, then turn it on.

It stays on until you turn it off.
"""


def _chunks(text, *args, **kwargs):
    return [(c.headings, c.text) for c in chunk_markdown(text, *args, **kwargs)]


def _texts(text, *args, **kwargs):
    return [c.text for c in chunk_markdown(text, *args, **kwargs)]


# ---------------------------------------------------------------------------
# Sections and headings
# ---------------------------------------------------------------------------


def test_each_heading_starts_a_chunk():
    assert chunk_markdown(DOC) == [
        Chunk("Widgets come in two sizes.", ("Widgets",), 3, 3, 11, 37),
        Chunk("Install them with pip.", ("Widgets", "Installing"), 7, 7, 54, 76),
        Chunk(
            "Make a widget, then turn it on.\n\nIt stays on until you turn it off.",
            ("Widgets", "Using"),
            11,
            13,
            88,
            155,
        ),
    ]


def test_heading_path():
    text = "# A\n\na\n\n### B\n\nb\n\n## C\n\nc\n\n#### D\n\nd\n\n# E\n\ne\n"
    assert _chunks(text) == [
        (("A",), "a"),
        (("A", "B"), "b"),
        (("A", "C"), "c"),
        (("A", "C", "D"), "d"),
        (("E",), "e"),
    ]


def test_text_before_the_first_heading():
    assert _chunks("Intro.\n\n# A\n\na\n") == [((), "Intro."), (("A",), "a")]
    assert _chunks("No headings.\n\nAt all.\n") == [((), "No headings.\n\nAt all.")]


def test_sections_with_only_a_heading_have_no_chunk():
    assert _chunks("# A\n## B\n\nb\n# C\n") == [(("A", "B"), "b")]
    assert chunk_markdown("# Only\n## Headings\n") == []
    assert chunk_markdown("") == []
    assert chunk_markdown("\n\n  \n") == []


def test_headings_in_containers_dont_start_sections():
    text = "# A\n\n> # Quoted\n\n- # Listed\n\ntext\n"
    assert _chunks(text) == [(("A",), "> # Quoted\n\n- # Listed\n\ntext")]


def test_setext_headings():
    assert _chunks("Title\n=====\n\nx\n\nSub\n---\ny\n") == [(("Title",), "x"), (("Title", "Sub"), "y")]


def test_a_hash_in_a_code_block_isnt_a_heading():
    text = "# Setup\n\n```bash\n# install it\npip install x\n```\n"
    assert _chunks(text) == [(("Setup",), "```bash\n# install it\npip install x\n```")]


@pytest.mark.parametrize(
    "heading, name",
    [
        ("# Install `multimark`", "Install multimark"),
        ("# *Fast* and [safe](https://x.org)", "Fast and safe"),
        ("Two\nlines\n===", "Two lines"),
        ("#", ""),
        ("# Closed #", "Closed"),
        # Pandoc attributes are left out
        ("# Setup {#setup}", "Setup"),
        ("# Setup {#setup .unnumbered key=val}", "Setup"),
        ('# Setup {.cls title="a b"}', "Setup"),
        ("# Setup {-}", "Setup"),
        # but not braces that aren't attributes
        ("# Sets like {x}", "Sets like {x}"),
        ("# Use `{.class}`", "Use {.class}"),
        ("# Empty {}", "Empty {}"),
    ],
)
def test_heading_names(heading, name):
    (chunk,) = chunk_markdown(f"{heading}\n\nx\n")
    assert chunk.headings == (name,)


def test_heading_with_math():
    (chunk,) = chunk_markdown("# The $x^2$ term\n\nx\n", extensions=["math"])
    assert chunk.headings == ("The $x^2$ term",)


# ---------------------------------------------------------------------------
# max_length
# ---------------------------------------------------------------------------


def test_max_length_cuts_between_blocks():
    assert _chunks(DOC, max_length=40) == [
        (("Widgets",), "Widgets come in two sizes."),
        (("Widgets", "Installing"), "Install them with pip."),
        (("Widgets", "Using"), "Make a widget, then turn it on."),
        (("Widgets", "Using"), "It stays on until you turn it off."),
    ]


def test_max_length_puts_as_many_blocks_as_fit_in_a_chunk():
    text = "aaaa\n\nbbbb\n\ncccc\n\ndddd\n\neeee\n"
    # "aaaa\n\nbbbb" is 10 characters
    assert _texts(text, max_length=10) == ["aaaa\n\nbbbb", "cccc\n\ndddd", "eeee"]
    assert _texts(text, max_length=9) == ["aaaa", "bbbb", "cccc", "dddd", "eeee"]
    assert _texts(text, max_length=16) == ["aaaa\n\nbbbb\n\ncccc", "dddd\n\neeee"]
    assert _texts(text, max_length=1000) == ["aaaa\n\nbbbb\n\ncccc\n\ndddd\n\neeee"]


def test_long_list_is_cut_between_items():
    text = "- one\n- two\n- three\n\nafter\n"
    assert _texts(text, max_length=12) == ["- one\n- two", "- three", "after"]
    # A list that fits stays whole, though it doesn't fit after the block before it
    assert _texts("intro\n\n- one\n- two\n", max_length=12) == ["intro", "- one\n- two"]


def test_long_list_item_is_cut_between_its_blocks():
    text = "1. one\n\n   more one\n\n   ```\n   code\n   ```\n2. two\n"
    assert _texts(text, max_length=20) == [
        "1. one\n\n   more one",
        "   ```\n   code\n   ```",
        "2. two",
    ]


def test_nested_lists():
    text = "- a\n  - b\n  - c\n\n    para of c\n- d\n"
    assert _texts(text, max_length=10) == ["- a\n  - b", "  - c", "    para of c", "- d"]


def test_long_block_quote_is_cut_between_its_blocks():
    assert _texts("> q1\n>\n> q2\n>\n> q3\n", max_length=11) == ["> q1\n>\n> q2", "> q3"]


def test_container_marker_lines_stay_with_the_first_block():
    # (an item can start with a blank line, with its first block on the next)
    assert _texts("-\n  foo\n\n  bar\n- baz\n", max_length=7) == ["-\n  foo", "  bar", "- baz"]


@pytest.mark.parametrize(
    "block",
    [
        "```py\n" + "x = 1\n" * 10 + "```",
        "    indented\n    code\n    block",
        "A long paragraph that goes on\nand on, over a few lines.",
        "| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |",
        "<div>\n<p>Some HTML</p>\n</div>",
    ],
)
def test_blocks_are_never_cut(block):
    text = f"before\n\n{block}\n\nafter\n"
    assert _texts(text, max_length=10, extensions=["table"]) == ["before", block, "after"]


def test_length_function():
    text = ("word " * 10).strip() + "\n\ntwo words\n\nthree more words\n"
    words = lambda s: len(s.split())  # noqa: E731
    assert _texts(text, max_length=5, length=words) == [
        ("word " * 10).strip(),
        "two words\n\nthree more words",
    ]


def test_length_is_given_the_chunk_text():
    seen = []

    def length(text):
        seen.append(text)
        return len(text)

    chunk_markdown(DOC, max_length=100, length=length)
    assert seen == ["Make a widget, then turn it on.\n\nIt stays on until you turn it off."]


def test_no_max_length_never_calls_length():
    def length(text):
        raise AssertionError

    assert len(chunk_markdown(DOC, length=length)) == 3


# ---------------------------------------------------------------------------
# Text and positions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_text_is_a_slice_of_the_document(newline):
    text = DOC.replace("\n", newline)
    for chunk in chunk_markdown(text, max_length=40):
        assert text[chunk.start : chunk.end] == chunk.text
        assert re.split(r"\r\n|\r|\n", text)[chunk.start_line - 1 : chunk.end_line] == re.split(
            r"\r\n|\r|\n", chunk.text
        )
    assert _texts(text) == [
        "Widgets come in two sizes.",
        "Install them with pip.",
        f"Make a widget, then turn it on.{newline}{newline}It stays on until you turn it off.",
    ]


def test_non_ascii_text():
    text = "# Café ☕\n\nÜber naïve 日本語 text.\n\n## 🚀 Launch\n\nGo.\n"
    chunks = chunk_markdown(text)
    assert [(c.headings, c.text) for c in chunks] == [
        (("Café ☕",), "Über naïve 日本語 text."),
        (("Café ☕", "🚀 Launch"), "Go."),
    ]
    for chunk in chunks:
        assert text[chunk.start : chunk.end] == chunk.text


def test_byte_order_mark():
    (chunk,) = chunk_markdown("\ufeffHello\n")
    assert (chunk.text, chunk.start, chunk.end) == ("Hello", 1, 6)


def test_last_line_without_a_line_ending():
    assert chunk_markdown("a\n\nb") == [Chunk("a\n\nb", (), 1, 3, 0, 4)]


def test_link_reference_definitions():
    # (they aren't blocks, so they're in a chunk only when blocks on both sides are)
    text = "a [x]\n\n[x]: https://x.org\n\nb\n\n[y]: https://y.org\n"
    assert _texts(text) == ["a [x]\n\n[x]: https://x.org\n\nb"]
    assert _texts(text, max_length=5) == ["a [x]", "b"]


# ---------------------------------------------------------------------------
# What's left out
# ---------------------------------------------------------------------------


def test_front_matter_is_left_out():
    text = "---\ntitle: Widgets\ntags: [a, b]\n---\n\n# Using\n\nTurn it on.\n"
    assert chunk_markdown(text) == [Chunk("Turn it on.", ("Using",), 8, 8, 46, 57)]
    assert _chunks("---\ntitle: X\n...\nBody.\n") == [((), "Body.")]
    assert _chunks("---\n---\nBody.\n") == [((), "Body.")]
    assert _chunks("\ufeff---\ntitle: X\n---\nBody.\n") == [((), "Body.")]


@pytest.mark.parametrize(
    "text, expected",
    [
        # A thematic break, then a blank line
        ("---\n\nText\n\n---\n\nMore\n", ["Text\n\n---\n\nMore"]),
        # Not at the top
        ("Text\n\n---\ntitle: X\n...\n", ["Text\n\n---\ntitle: X\n..."]),
        # Not closed
        ("---\nText\n", ["Text"]),
    ],
)
def test_what_isnt_front_matter(text, expected):
    assert _texts(text) == expected


def test_thematic_breaks_at_the_ends_of_chunks_are_left_out():
    text = "# A\n\n---\n\n# B\n\n---\n\nb\n\n---\n\nc\n\n---\n"
    assert _chunks(text) == [(("B",), "b\n\n---\n\nc")]
    assert _texts("a\n\n***\n\nb\n", max_length=1) == ["a", "b"]


def test_empty_containers_at_the_ends_of_chunks_are_left_out():
    assert _texts("- foo\n-\n- bar\n", max_length=1) == ["- foo", "- bar"]
    assert _texts("[foo]\n\n> [foo]: /url\n", max_length=1) == ["[foo]"]
    assert _texts(">\n\ntext\n") == ["text"]


# ---------------------------------------------------------------------------
# Footnotes and extensions
# ---------------------------------------------------------------------------


def test_footnotes():
    text = "# A\n\nText.[^1]\n\n[^1]: The note.\n\n    More of it.\n\n# B\n\nb\n"
    # (in source order, though cmark moves footnote definitions to the end)
    assert _chunks(text, footnotes=True) == [
        (("A",), "Text.[^1]\n\n[^1]: The note.\n\n    More of it."),
        (("B",), "b"),
    ]
    assert _chunks(text, max_length=20, footnotes=True) == [
        (("A",), "Text.[^1]"),
        (("A",), "[^1]: The note."),
        (("A",), "    More of it."),
        (("B",), "b"),
    ]


def test_extensions():
    text = "| a |\n|---|\n    code\n\nafter\n"
    # Without the table extension, the indented line is part of a paragraph
    assert _texts(text, max_length=1) == ["| a |\n|---|\n    code", "after"]
    # and with it, it's an indented code block after a table
    assert _texts(text, max_length=1, extensions=["table"]) == ["| a |\n|---|", "    code", "after"]


def test_paragraph_that_a_table_interrupts_stays_with_it():
    text = "The results:\n| a | b |\n|---|---|\n| 1 | 2 |\n\nAfter.\n"
    assert _texts(text, max_length=1, extensions=["table"]) == [
        "The results:\n| a | b |\n|---|---|\n| 1 | 2 |",
        "After.",
    ]


# ---------------------------------------------------------------------------
# cmark's line numbers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        # An HTML block that an end condition closes
        ("<?php\n\n  echo '>';\n\n?>\nokay\n", ["<?php\n\n  echo '>';\n\n?>", "okay"]),
        ("<!-- a\nb -->\nx\n", ["<!-- a\nb -->", "x"]),
        ("<!-- a -->\n\nx\n", ["<!-- a -->", "x"]),
        # A setext heading in a list item
        ("- # Foo\n- Bar\n  ---\n  baz\n", ["- # Foo", "- Bar\n  ---", "  baz"]),
        # A code block that the list item holding it ends
        ("- ```\n  x\nafter\n", ["- ```\n  x", "after"]),
        # Blank lines at the end of a list, an item, or an indented code block
        ("- a\n\n- b\n\n\n\npara\n", ["- a", "- b", "para"]),
        ("    code\n\n\n    more\n\n\nx\n", ["    code\n\n\n    more", "x"]),
    ],
)
def test_block_ends(text, expected):
    assert _texts(text, max_length=1) == expected


# ---------------------------------------------------------------------------
# Every document
# ---------------------------------------------------------------------------

_CONTAINERS = {NodeType.BLOCK_QUOTE, NodeType.LIST, NodeType.ITEM, NodeType.FOOTNOTE_DEFINITION}
_ATX = re.compile(r"[ \t>]*(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)*#{1,6}(?:[ \t]|$)")
_UNDERLINE = re.compile(r"[ \t>]*(?:=+|-+)[ \t]*")

DOCUMENTS = [(path.name, path.read_text(encoding="utf-8")) for path in CORPUS] + [
    (f"{e.fixture_file}:{e.example}", e.markdown)
    for e in load_fixtures("spec.txt", "regression.txt", "extensions.txt")
    # (front matter is tested on its own)
    if not e.markdown.startswith("---")
]


def _leaf_blocks(text):
    """The blocks that hold no other blocks, as `(type, start line, end line, top level)`.

    The end lines don't come from cmark where it gets them wrong.
    """
    lines = re.split(r"\r\n|\r|\n", text)
    # (front matter isn't Markdown, so it's parsed as blank lines, as chunk_markdown() parses it)
    if text.startswith("---\n"):
        n_front = lines.index("---", 1) + 1
        text = "\n" * n_front + text.split("\n", n_front)[n_front]
    doc = parse(text, extensions=EXTENSIONS, footnotes=True)
    code_ends = {
        block.start_line: block.end_line
        for block in extract_code(text, extensions=EXTENSIONS, footnotes=True)
    }
    leaves = []

    def visit(node, top):
        for child in node.children:
            if child.type in _CONTAINERS:
                visit(child, False)
                continue
            if child.start_line == 0:
                # (a paragraph that a table interrupts)
                continue
            end = child.end_line
            if child.type == NodeType.CODE_BLOCK:
                end = code_ends[child.start_line]
            elif child.type == NodeType.HTML_BLOCK:
                end = child.start_line + child.literal.count("\n") - 1
            elif child.type == NodeType.HEADING:
                end = child.start_line
                if not _ATX.match(lines[end - 1]):
                    while not _UNDERLINE.fullmatch(lines[end - 1]):
                        end += 1
            leaves.append((child.type, child.start_line, end, top))

    visit(doc, True)
    return leaves


@pytest.mark.parametrize("max_length", [None, 1, 10, 40, 200, 1000])
def test_every_document(max_length):
    for name, text in DOCUMENTS:
        leaves = _leaf_blocks(text)
        chunks = chunk_markdown(text, max_length, extensions=EXTENSIONS, footnotes=True)
        previous_end = 0
        for chunk in chunks:
            assert text[chunk.start : chunk.end] == chunk.text, (name, chunk)
            assert previous_end < chunk.start_line <= chunk.end_line, (name, chunk)
            previous_end = chunk.end_line
            inside = [leaf for leaf in leaves if chunk.start_line <= leaf[1] <= chunk.end_line]
            # No chunk holds a heading that starts a section
            assert not any(kind == NodeType.HEADING and top for kind, _, _, top in inside)
            # and only a single block can be longer than max_length
            if max_length is not None and len(chunk.text) > max_length:
                assert len(inside) == 1, (name, chunk)
        # Each block (but the headings and thematic breaks) is whole in one chunk
        for kind, start, end, top in leaves:
            if kind == NodeType.THEMATIC_BREAK or (kind == NodeType.HEADING and top):
                continue
            homes = [chunk for chunk in chunks if chunk.start_line <= start and end <= chunk.end_line]
            assert len(homes) == 1, (name, kind, start, end)


@pytest.mark.parametrize("path", CORPUS, ids=lambda p: p.name)
def test_documents_with_front_matter(path):
    text = path.read_text(encoding="utf-8")
    chunks = chunk_markdown(text, 500, extensions=EXTENSIONS)
    assert chunks
    if path.suffix == ".qmd":
        n_front = text.split("\n").index("---", 1) + 1
        assert chunks[0].start_line > n_front
        assert not any("title:" in heading for chunk in chunks for heading in chunk.headings)


# ---------------------------------------------------------------------------
# Chunk and errors
# ---------------------------------------------------------------------------


def test_chunk_is_frozen():
    (chunk,) = chunk_markdown("x\n")
    with pytest.raises(dataclasses.FrozenInstanceError):
        chunk.text = "y"


@pytest.mark.parametrize("value", [None, b"# A\n", 42])
def test_non_str_raises(value):
    with pytest.raises(TypeError):
        chunk_markdown(value)


@pytest.mark.parametrize("max_length", [1.5, "10", True])
def test_non_int_max_length_raises(max_length):
    with pytest.raises(TypeError, match="max_length"):
        chunk_markdown("x", max_length)


@pytest.mark.parametrize("max_length", [0, -1])
def test_max_length_below_one_raises(max_length):
    with pytest.raises(ValueError, match="max_length"):
        chunk_markdown("x", max_length)


def test_non_callable_length_raises():
    with pytest.raises(TypeError, match="length"):
        chunk_markdown("x", 10, length=10)


def test_unknown_extension_raises():
    with pytest.raises(ValueError):
        chunk_markdown("x", extensions=["nope"])
