from pathlib import Path

import pytest

from multimark import (
    heal,
    markdown_to_html,
    markdown_to_html_batch,
    markdown_to_latex,
    markdown_to_man,
    markdown_to_commonmark,
    markdown_to_xml,
    markdown_to_plaintext,
    Options,
)

ALL_RENDERERS = [
    markdown_to_html,
    markdown_to_latex,
    markdown_to_man,
    markdown_to_commonmark,
    markdown_to_xml,
    markdown_to_plaintext,
]

EXTENSIONS = ["table", "strikethrough", "autolink", "tasklist", "math"]

ROOT = Path(__file__).resolve().parent.parent
CORPUS = [ROOT / "README.md", *sorted((ROOT / "user_guide").glob("*.qmd"))]


def _ids(fn):
    return fn.__name__


def _heal(text):
    return heal(text, extensions=EXTENSIONS, footnotes=True)


# ---------------------------------------------------------------------------
# Emphasis
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("**bold", "**bold**"),
        ("*italic", "*italic*"),
        ("**bold*", "**bold**"),
        ("***a**", "***a***"),
        ("*a **b", "*a **b***"),
        ("**a** and *b", "**a** and *b*"),
        ("__init", "__init__"),
        ("Snake _case", "Snake _case_"),
        ("Para one\n\nPara **two", "Para one\n\nPara **two**"),
        ("> quote **b", "> quote **b**"),
        ("- item *em", "- item *em*"),
        ("## Head **b", "## Head **b**"),
    ],
)
def test_emphasis_is_closed(text, expected):
    assert _heal(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        # Can't open emphasis, so it's text
        ("2*3", "2*3"),
        ("snake_case", "snake_case"),
        # An opener with nothing after it yet is held back
        ("a **", "a "),
        ("a *", "a "),
        ("**a** *", "**a** "),
        # Already closed
        ("**a**", "**a**"),
    ],
)
def test_emphasis_left_or_held_back(text, expected):
    assert _heal(text) == expected


def test_trailing_backslash_dropped_before_closer():
    assert _heal("**a\\") == "**a**"
    # (an escaped backslash stays)
    assert _heal("*a\\\\") == "*a\\\\*"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("~~del", "~~del~~"),
        ("~~a~", "~~a~~"),
        ("It's 20~", "It's 20"),
        ("~a", "~a"),
    ],
)
def test_strikethrough(text, expected):
    assert _heal(text) == expected


def test_strikethrough_needs_extension():
    assert heal("~~del") == "~~del"


# ---------------------------------------------------------------------------
# Code spans and math
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("`code", "`code`"),
        ("Here's **the plan: run `pip ins", "Here's **the plan: run `pip ins`**"),
        ("``co`de", "``co`de``"),
        ("`a` and `b", "`a` and `b`"),
        ("`ends with `", "`ends with `"),
        # Markup after an unclosed backtick is code
        ("`a [b](c) d", "`a [b](c) d`"),
        ("``a `b` c", "``a `b` c``"),
        ("recognizes `$...$", "recognizes `$...$`"),
        # A backtick in a link's text is literal once the link is closed
        ("[a `b](c) and", "[a `b](c) and"),
        # Nothing to show yet
        ("Run `", "Run "),
        ("``", ""),
    ],
)
def test_code_spans(text, expected):
    assert _heal(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("$$\\frac{a}{b", "$$\\frac{a}{b}$$"),
        ("$$x %c", "$$x %c\n$$"),
        ("$$x\\", "$$x$$"),
        # A lone `$` is more often a price
        ("cost $5", "cost $5"),
        ("$x$ and $y", "$x$ and $y"),
    ],
)
def test_display_math(text, expected):
    assert _heal(text) == expected


def test_display_math_needs_extension():
    assert heal("$$x") == "$$x"


# ---------------------------------------------------------------------------
# Links, images, and footnotes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("[link](http://exa", "[link]()"),
        ("[link](<http://a", "[link]()"),
        ('[link](http://a "Ti', "[link]()"),
        ("See **the [docs](https://posit-dev.gi", "See **the [docs]()**"),
        ("[li", "li"),
        ("[a [b]", "a b"),
        ("see [cffi]", "see cffi"),
        ("[a](b) done", "[a](b) done"),
    ],
)
def test_links(text, expected):
    assert _heal(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("![img](http", ""),
        ("see ![img]", "see "),
        ("see ![im", "see "),
        ("see [^1", "see "),
        ("x [^1]", "x [^1]"),
    ],
)
def test_images_and_footnotes_held_back(text, expected):
    assert _heal(text) == expected


def test_footnote_definition_is_healed():
    assert _heal("a[^1]\n\n[^1]: x **y") == "a[^1]\n\n[^1]: x **y**"


# ---------------------------------------------------------------------------
# Blocks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Text\n-", "Text\n"),
        ("Text\n=", "Text\n"),
        ("Text\n\n-", "Text\n\n"),
        ("> ", ""),
        ("1.", ""),
        ("# ", ""),
        ("Para\n\n- **", "Para\n\n"),
        ("- [x", ""),
        ("- [", ""),
        ("- [ ] t", "- [ ] t"),
    ],
)
def test_bare_lines_held_back(text, expected):
    assert _heal(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("```py\nx = 1\n``", "```py\nx = 1\n"),
        ("~~~\nx\n~", "~~~\nx\n"),
        ("```py\nx = 1\n", "```py\nx = 1\n"),
        ("    code", "    code"),
        ("<div>\n**x", "<div>\n**x"),
    ],
)
def test_code_and_html_blocks(text, expected):
    assert _heal(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("| a | b |\n|--", "| a | b |\n|---|---|"),
        ("| a | b", "| a | b\n|---|---|"),
        ("| a | **b", "| a | **b**\n|---|---|"),
        ("> | a | b", "> | a | b\n> |---|---|"),
        ("- | a | b |\n", "- | a | b |\n  |---|---|"),
        ("| a | b |\n|---|---|\n| ", "| a | b |\n|---|---|\n"),
        ("| a | b |\n|---|---|\n| 1 | `c", "| a | b |\n|---|---|\n| 1 | `c`"),
    ],
)
def test_tables(text, expected):
    assert _heal(text) == expected


def test_tables_need_extension():
    assert heal("| a | b") == "| a | b"


def test_table_renders_from_header_row():
    html = markdown_to_html("| Name | Score |\n|--", extensions=["table"], partial=True)
    assert "<th>Name</th>" in html and "<th>Score</th>" in html


# ---------------------------------------------------------------------------
# Invariants, over every prefix of the docs
# ---------------------------------------------------------------------------


def _prefixes(step):
    for path in CORPUS:
        doc = path.read_text(encoding="utf-8")
        for i in range(0, len(doc) + 1, step):
            yield doc[:i]


def test_prefixes_heal_idempotently():
    for text in _prefixes(11):
        healed = _heal(text)
        assert _heal(healed) == healed, repr(text[-80:])


def test_text_ending_in_blank_line_is_unchanged():
    for text in _prefixes(13):
        assert _heal(text + "\n\n") == text + "\n\n", repr(text[-80:])


@pytest.mark.parametrize("path", CORPUS, ids=lambda p: p.name)
def test_complete_documents_unchanged(path):
    doc = path.read_text(encoding="utf-8")
    assert _heal(doc) == doc


@pytest.mark.parametrize("text", ["", "\n", "plain text", "a\n\nb\n"])
def test_complete_text_unchanged(text):
    assert _heal(text) == text


# ---------------------------------------------------------------------------
# partial= on the renderers
# ---------------------------------------------------------------------------


PARTIAL = "Intro\n\n- Some **bold and `code\n"


def _batch_html(text, **kwargs):
    return markdown_to_html_batch([text], **kwargs)


# Everything that takes `partial=`
PARTIAL_TAKERS = [*ALL_RENDERERS, _batch_html]


@pytest.mark.parametrize("renderer", PARTIAL_TAKERS, ids=_ids)
def test_partial_renders_healed_text(renderer):
    expected = renderer(heal(PARTIAL, extensions=EXTENSIONS), extensions=EXTENSIONS)
    assert renderer(PARTIAL, extensions=EXTENSIONS, partial=True) == expected


@pytest.mark.parametrize("renderer", PARTIAL_TAKERS, ids=_ids)
def test_partial_off_by_default(renderer):
    assert renderer("**bold") == renderer("**bold", partial=False)
    assert renderer("**bold") != renderer("**bold", partial=True)


def test_partial_html():
    assert markdown_to_html("Streaming *works", partial=True) == "<p>Streaming <em>works</em></p>\n"


def test_partial_uses_footnotes_option():
    text = "a[^1]\n\n[^1]: x **y"
    assert "<strong>y</strong>" in markdown_to_html(text, footnotes=True, partial=True)
    assert "<strong>y</strong>" in markdown_to_html(text, options=Options.FOOTNOTES, partial=True)


def test_partial_with_math_renderer():
    html = markdown_to_html(
        "$$x^2",
        extensions=["math"],
        math_renderer=lambda tex, display: f"<m>{tex}</m>",
        partial=True,
    )
    assert html == "<p><m>x^2</m></p>\n"


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, b"**bold", 42])
def test_non_str_raises(value):
    with pytest.raises(TypeError):
        heal(value)


@pytest.mark.parametrize("renderer", PARTIAL_TAKERS, ids=_ids)
def test_partial_non_str_raises(renderer):
    with pytest.raises(TypeError):
        renderer(b"**bold", partial=True)


def test_unknown_extension_raises():
    with pytest.raises(ValueError):
        heal("**bold", extensions=["nope"])
