import sys

import pytest

from multimark import VALID_EXTENSIONS, Options, markdown_to_html, markdown_to_html_batch


DOCS = [
    "# Heading\n\nA paragraph with **bold** and *italic*.\n",
    "text with a [link](http://example.com) and `code`",
    "",
    "plain line",
    "<div>raw html</div>",
    "- one\n- two\n- three\n",
]


def _ref(docs, **kw):
    return [markdown_to_html(d, **kw) for d in docs]


no_threads = pytest.mark.skipif(
    sys.platform == "emscripten", reason="Emscripten cannot start threads"
)


def test_batch_matches_per_call():
    assert markdown_to_html_batch(DOCS) == _ref(DOCS)


def test_batch_empty():
    assert markdown_to_html_batch([]) == []


def test_batch_single():
    assert markdown_to_html_batch(["**hi**"]) == [markdown_to_html("**hi**")]


def test_batch_options_parity():
    for kw in ({"smart": True}, {"unsafe": True}, {"sourcepos": True}):
        assert markdown_to_html_batch(DOCS, **kw) == _ref(DOCS, **kw), kw


@no_threads
def test_batch_workers_preserve_order():
    docs = [f"# Doc {i}\n\nParagraph {i}\n" for i in range(500)]
    ref = _ref(docs)
    for w in (1, 2, 4, 8):
        assert markdown_to_html_batch(docs, workers=w) == ref, w


@no_threads
def test_batch_workers_more_than_docs():
    assert markdown_to_html_batch(DOCS, workers=64) == _ref(DOCS)


# (something for each extension to change)
EXT_DOCS = [
    "| a | b |\n|---|---|\n| 1 | ~~2~~ |\n",
    "- [x] done\n- [ ] not done\n",
    "Visit www.example.com",
    "<xmp>raw</xmp>",
    "$x^2$ and $$y$$",
    "",
]


@pytest.mark.parametrize("extension", sorted(VALID_EXTENSIONS))
def test_batch_extension_parity(extension):
    for kw in ({}, {"unsafe": True}, {"footnotes": True, "sourcepos": True}):
        expected = _ref(EXT_DOCS, extensions=[extension], **kw)
        assert markdown_to_html_batch(EXT_DOCS, extensions=[extension], **kw) == expected, kw


def test_batch_all_extensions():
    extensions = sorted(VALID_EXTENSIONS)
    html = markdown_to_html_batch(EXT_DOCS, extensions=extensions)
    assert html == _ref(EXT_DOCS, extensions=extensions)
    assert "<td><del>2</del></td>" in html[0]
    assert 'type="checkbox"' in html[1]


@no_threads
def test_batch_workers_with_extensions():
    docs = [f"| Doc |\n|---|\n| ~~{i}~~ |\n" for i in range(500)]
    extensions = ["table", "strikethrough"]
    ref = _ref(docs, extensions=extensions)
    for w in (2, 4, 8):
        assert markdown_to_html_batch(docs, extensions=extensions, workers=w) == ref, w


# (each cut off partway, as while streaming in)
PARTIAL_DOCS = [
    "Intro\n\n- Some **bold and `code",
    "| Name | Score |\n|--",
    "Read [the docs](https://posit-dev.git",
    "~~struck",
    "Complete.\n",
    "",
]


def test_batch_partial():
    """Each text is healed before rendering, as with `markdown_to_html()`."""
    extensions = ["table", "strikethrough"]
    expected = _ref(PARTIAL_DOCS, extensions=extensions, partial=True)
    assert expected != _ref(PARTIAL_DOCS, extensions=extensions)
    assert markdown_to_html_batch(PARTIAL_DOCS, extensions=extensions, partial=True) == expected


def test_batch_partial_uses_footnotes_option():
    text = "a[^1]\n\n[^1]: x **y"
    for kw in ({"footnotes": True}, {"options": Options.FOOTNOTES}):
        [html] = markdown_to_html_batch([text], partial=True, **kw)
        assert "<strong>y</strong>" in html, kw


@no_threads
def test_batch_partial_with_workers():
    docs = [f"Doc {i} has **bold and `co" for i in range(500)]
    ref = _ref(docs, partial=True)
    for w in (2, 4, 8):
        assert markdown_to_html_batch(docs, partial=True, workers=w) == ref, w
