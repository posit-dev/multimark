import pytest

from multimark import (
    markdown_to_html,
    markdown_to_latex,
    markdown_to_man,
    markdown_to_commonmark,
    markdown_to_xml,
    markdown_to_plaintext,
    markdown_to_json,
)

ALL_RENDERERS = [
    markdown_to_html,
    markdown_to_latex,
    markdown_to_man,
    markdown_to_commonmark,
    markdown_to_xml,
    markdown_to_plaintext,
    markdown_to_json,
]

SAMPLE = """\
See [the docs](https://posit.co "Posit") and ![a chart](https://img.example/c.png).

Also <https://auto.example>, [a ref][r], and [![badge](https://img.example/b.svg)](https://ci.example).

[r]: https://ref.example
"""


def _ids(fn):
    return fn.__name__


def _keep(url, image):
    return url


def _no_images(url, image):
    return None if image else url


def _drop_all(url, image):
    return None


def _calls(text, **kwargs):
    seen = []
    markdown_to_html(text, url_filter=lambda url, image: seen.append((url, image)) or url, **kwargs)
    return seen


# ---------------------------------------------------------------------------
# What the filter is called with
# ---------------------------------------------------------------------------


def test_called_for_each_link_and_image_in_order():
    assert _calls(SAMPLE) == [
        ("https://posit.co", False),
        ("https://img.example/c.png", True),
        ("https://auto.example", False),
        ("https://ref.example", False),
        ("https://ci.example", False),
        ("https://img.example/b.svg", True),
    ]


def test_called_for_extension_autolinks():
    assert _calls("Go to https://a.example/x now", extensions=["autolink"]) == [
        ("https://a.example/x", False)
    ]


def test_called_for_links_in_tables_and_footnotes():
    text = "| A |\n|---|\n| [x](https://t.example) |\n\nNote[^1]\n\n[^1]: [y](https://f.example)\n"
    calls = _calls(text, extensions=["table"], footnotes=True)
    assert calls == [("https://t.example", False), ("https://f.example", False)]


def test_url_is_decoded():
    text = "[a](https://a.example/?x=1&amp;y=2) [b](<https://b.example/a b>) [c](https://c.example/\\_x)"
    assert [url for url, _ in _calls(text)] == [
        "https://a.example/?x=1&y=2",
        "https://b.example/a b",
        "https://c.example/_x",
    ]


def test_empty_url():
    assert _calls("[a]() ![b]()") == [("", False), ("", True)]


def test_not_called_without_links():
    assert _calls("No *links* here.\n\n```\n[not](a.link)\n```\n") == []


# ---------------------------------------------------------------------------
# Keeping, rewriting, and dropping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_keeping_every_url_changes_nothing(renderer):
    assert renderer(SAMPLE, url_filter=_keep) == renderer(SAMPLE)


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_none_is_the_default(renderer):
    assert renderer(SAMPLE, url_filter=None) == renderer(SAMPLE)


def test_rewrite_urls():
    html = markdown_to_html(
        "[a](http://a.example) ![b](http://b.example/i.png)",
        url_filter=lambda url, image: url.replace("http://", "https://"),
    )
    assert html == (
        '<p><a href="https://a.example">a</a> '
        '<img src="https://b.example/i.png" alt="b" /></p>\n'
    )


def test_rewritten_autolink_keeps_its_text():
    html = markdown_to_html("<https://a.example>", url_filter=lambda url, image: url + "/x")
    assert html == '<p><a href="https://a.example/x">https://a.example</a></p>\n'


def test_drop_images():
    html = markdown_to_html(
        "See [docs](https://posit.co) ![a *chart*](https://evil.example/?d=secret).",
        url_filter=_no_images,
    )
    assert html == '<p>See <a href="https://posit.co">docs</a> a <em>chart</em>.</p>\n'


def test_dropped_link_keeps_its_formatting():
    html = markdown_to_html(
        "[**bold** and ~~gone~~](https://x.example)",
        extensions=["strikethrough"],
        url_filter=_drop_all,
    )
    assert html == "<p><strong>bold</strong> and <del>gone</del></p>\n"


def test_drop_image_inside_link():
    text = "[![badge](https://img.example/b.svg)](https://ci.example)"
    assert markdown_to_html(text, url_filter=_drop_all) == "<p>badge</p>\n"
    assert markdown_to_html(text, url_filter=_no_images) == '<p><a href="https://ci.example">badge</a></p>\n'


def test_link_inside_dropped_image_is_still_filtered():
    text = "![a [b](https://in.example) c](https://img.example)"
    assert markdown_to_html(text, url_filter=_drop_all) == "<p>a b c</p>\n"
    assert markdown_to_html(text, url_filter=_no_images) == '<p>a <a href="https://in.example">b</a> c</p>\n'


def test_drop_reference_link():
    assert markdown_to_html("[a][r]\n\n[r]: https://r.example\n", url_filter=_drop_all) == "<p>a</p>\n"


def test_drop_in_table_cell():
    html = markdown_to_html("| A |\n|---|\n| [x](https://t.example) |\n", extensions=["table"], url_filter=_drop_all)
    assert "<td>x</td>" in html


@pytest.mark.parametrize(
    "renderer, expected",
    [
        (markdown_to_html, "<p>See docs and a chart.</p>\n"),
        (markdown_to_latex, "See docs and a chart.\n"),
        (markdown_to_man, ".PP\nSee docs and a chart.\n"),
        (markdown_to_commonmark, "See docs and a chart.\n"),
        (markdown_to_plaintext, "See docs and a chart.\n"),
    ],
    ids=lambda x: x.__name__ if callable(x) else "",
)
def test_drop_in_every_renderer(renderer, expected):
    text = "See [docs](https://posit.co) and ![a chart](https://img.example/c.png)."
    assert renderer(text, url_filter=_drop_all) == expected


def test_drop_in_xml():
    xml = markdown_to_xml("See [docs](https://posit.co).", url_filter=_drop_all)
    assert "<link" not in xml and "posit.co" not in xml and ">docs<" in xml


# ---------------------------------------------------------------------------
# With the other options
# ---------------------------------------------------------------------------


def test_safe_mode_still_applies():
    evil = lambda url, image: "javascript:alert(1)"
    assert markdown_to_html("[x](https://a.example)", url_filter=evil) == '<p><a href="">x</a></p>\n'
    assert markdown_to_html("[x](https://a.example)", url_filter=evil, unsafe=True) == (
        '<p><a href="javascript:alert(1)">x</a></p>\n'
    )


def test_raw_html_is_not_filtered():
    text = '<img src="https://evil.example/p.png">'
    assert markdown_to_html(text, url_filter=_drop_all) == "<!-- raw HTML omitted -->\n"
    assert markdown_to_html(text, url_filter=_drop_all, unsafe=True) == text + "\n"


def test_with_partial():
    calls = []
    html = markdown_to_html(
        "See [the docs](https://posit-dev.gi",
        partial=True,
        url_filter=lambda url, image: calls.append(url) or None,
    )
    assert calls == [""]
    assert html == "<p>See the docs</p>\n"


def test_with_math_renderer():
    # (math in a dropped image's description is rendered like any other math)
    html = markdown_to_html(
        "![$x$](https://img.example)",
        extensions=["math"],
        math_renderer=lambda tex, display: f"<m>{tex}</m>",
        url_filter=_drop_all,
    )
    assert html == "<p><m>x</m></p>\n"


def test_with_sourcepos():
    html = markdown_to_html("[a](https://a.example) b", sourcepos=True, url_filter=_drop_all)
    assert html == '<p data-sourcepos="1:1-1:24">a b</p>\n'


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [b"https://a.example", 1, ["https://a.example"]])
def test_non_str_return_raises(value):
    with pytest.raises(TypeError, match="url_filter"):
        markdown_to_html("[a](https://a.example)", url_filter=lambda url, image: value)


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_exception_propagates(renderer):
    def boom(url, image):
        raise RuntimeError("no")

    with pytest.raises(RuntimeError, match="no"):
        renderer(SAMPLE, url_filter=boom, extensions=["table"])
    with pytest.raises(RuntimeError, match="no"):
        renderer(SAMPLE, url_filter=boom)
