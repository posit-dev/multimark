import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner
from spec_parser import load_fixtures

from multimark import Node, NodeType, Options, markdown_to_html, markdown_to_json, parse
from multimark import _mdast
from multimark._binding import lib
from multimark._cli import main
from multimark._mdast import _dumps_iteratively, _ends_with_blank_line, _item_spread, _take_apart

EXTENSIONS = ["table", "strikethrough", "autolink", "tasklist", "math"]

ROOT = Path(__file__).resolve().parent.parent
CORPUS = [ROOT / "README.md", *sorted((ROOT / "user_guide").glob("*.qmd"))]
FIXTURES = [
    *(e.markdown for e in load_fixtures("spec.txt", "regression.txt")),
    *(e.markdown for e in load_fixtures("extensions.txt")),
    *(path.read_text(encoding="utf-8") for path in CORPUS),
]

# Every type of node that the tree can have, and the fields that each one has
FIELDS = {
    "root": {"children"},
    "paragraph": {"children"},
    "heading": {"depth", "children"},
    "thematicBreak": set(),
    "blockquote": {"children"},
    "list": {"ordered", "start", "spread", "children"},
    "listItem": {"spread", "checked", "children"},
    "code": {"lang", "meta", "value"},
    "html": {"value"},
    "text": {"value"},
    "emphasis": {"children"},
    "strong": {"children"},
    "delete": {"children"},
    "inlineCode": {"value"},
    "break": set(),
    "link": {"url", "title", "children"},
    "image": {"url", "title", "alt"},
    "footnoteReference": {"identifier", "label"},
    "footnoteDefinition": {"identifier", "label", "children"},
    "table": {"align", "children"},
    "tableRow": {"children"},
    "tableCell": {"children"},
    "math": {"meta", "value", "data"},
    "inlineMath": {"value", "data"},
}


def _tree(text, **kwargs):
    return json.loads(markdown_to_json(text, **kwargs))


def _blocks(text, **kwargs):
    return _tree(text, **kwargs)["children"]


def _inlines(text, **kwargs):
    (paragraph,) = _blocks(text, **kwargs)
    assert paragraph["type"] == "paragraph"
    return paragraph["children"]


def _text(value):
    return {"type": "text", "value": value}


def _paragraph(*children):
    return {"type": "paragraph", "children": list(children)}


def _nodes(tree):
    """Every node in a tree, depth first."""
    stack = [tree]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.get("children", [])))


def _inline_math(tex, display=False):
    return {
        "type": "inlineMath",
        "value": tex,
        "data": {
            "hName": "code",
            "hProperties": {"className": ["language-math", "math-display" if display else "math-inline"]},
            "hChildren": [_text(tex)],
        },
    }


# ---------------------------------------------------------------------------
# The shape of the tree
# ---------------------------------------------------------------------------


def test_heading():
    assert _tree("# Hello, *world*!") == {
        "type": "root",
        "children": [
            {
                "type": "heading",
                "depth": 1,
                "children": [
                    _text("Hello, "),
                    {"type": "emphasis", "children": [_text("world")]},
                    _text("!"),
                ],
            }
        ],
    }


def test_setext_heading():
    assert _blocks("Title\n-----\n") == [{"type": "heading", "depth": 2, "children": [_text("Title")]}]


def test_inlines():
    text = "Some *em*, **strong**, `code`,  \nand ~~gone~~."
    assert _inlines(text, extensions=["strikethrough"]) == [
        _text("Some "),
        {"type": "emphasis", "children": [_text("em")]},
        _text(", "),
        {"type": "strong", "children": [_text("strong")]},
        _text(", "),
        {"type": "inlineCode", "value": "code"},
        _text(","),
        {"type": "break"},
        _text("and "),
        {"type": "delete", "children": [_text("gone")]},
        _text("."),
    ]


def test_strikethrough_needs_its_extension():
    assert _inlines("~~gone~~") == [_text("~~gone~~")]


def test_blockquote_and_thematic_break():
    assert _blocks("> quote\n\n---\n") == [
        {"type": "blockquote", "children": [_paragraph(_text("quote"))]},
        {"type": "thematicBreak"},
    ]


def test_empty_document():
    assert _tree("") == {"type": "root", "children": []}
    assert markdown_to_json("") == '{"type":"root","children":[]}'


def test_text_is_merged():
    # (cmark splits text at escapes and entities, which mdast doesn't)
    assert _inlines("a\\*b &amp; c") == [_text("a*b & c")]
    assert _inlines("a\\*b", normalize=True) == [_text("a*b")]


def test_soft_line_breaks():
    assert _inlines("a\nb") == [_text("a\nb")]
    assert _inlines("a\nb", hardbreaks=True) == [_text("a"), {"type": "break"}, _text("b")]
    assert _inlines("a\nb", options=Options.NOBREAKS) == [_text("a b")]


def test_hard_line_breaks():
    assert _inlines("a\\\nb") == [_text("a"), {"type": "break"}, _text("b")]


def test_smart():
    assert _inlines('"Hi" -- there...', smart=True) == [_text("“Hi” – there…")]


def test_entities_and_non_ascii_are_written_as_is():
    assert markdown_to_json("caf&eacute; ☃") == (
        '{"type":"root","children":[{"type":"paragraph","children":'
        '[{"type":"text","value":"café ☃"}]}]}'
    )


def test_partial():
    assert _inlines("**bold and `co", partial=True) == [
        {"type": "strong", "children": [_text("bold and "), {"type": "inlineCode", "value": "co"}]}
    ]
    assert _inlines("**bold and `co") == [_text("**bold and `co")]


# ---------------------------------------------------------------------------
# Lists
# ---------------------------------------------------------------------------


def _item(*children, spread=False, checked=None):
    return {"type": "listItem", "spread": spread, "checked": checked, "children": list(children)}


def test_bullet_list():
    assert _blocks("- a\n- b\n") == [
        {
            "type": "list",
            "ordered": False,
            "start": None,
            "spread": False,
            "children": [_item(_paragraph(_text("a"))), _item(_paragraph(_text("b")))],
        }
    ]


def test_ordered_list():
    (block,) = _blocks("3. a\n4. b\n")
    assert (block["ordered"], block["start"]) == (True, 3)
    (block,) = _blocks("1) a\n")
    assert (block["ordered"], block["start"]) == (True, 1)


def test_loose_list():
    (block,) = _blocks("- a\n\n- b\n")
    assert block["spread"] is True
    assert [item["spread"] for item in block["children"]] == [False, False]


def test_spread_item():
    # (a blank line between an item's blocks makes the item spread, not the list)
    (block,) = _blocks("- a\n\n  b\n- c\n")
    assert block["spread"] is False
    assert block["children"][0] == _item(_paragraph(_text("a")), _paragraph(_text("b")), spread=True)
    assert block["children"][1]["spread"] is False


def test_blank_line_at_the_end_of_a_nested_list():
    (block,) = _blocks("- a\n  - b\n\n- c\n")
    assert block["spread"] is True
    assert [item["spread"] for item in block["children"]] == [False, False]
    assert block["children"][0]["children"][1]["spread"] is False


def test_blank_line_at_the_end_of_a_list_is_not_spread():
    (block, paragraph) = _blocks("- a\n- b\n\nAfter\n")
    assert block["spread"] is False
    assert paragraph == _paragraph(_text("After"))


def test_task_list_items():
    (block,) = _blocks("- [x] done\n- [ ] to do\n- other\n", extensions=["tasklist"])
    assert [item["checked"] for item in block["children"]] == [True, False, None]
    assert block["children"][0]["children"] == [_paragraph(_text("done"))]


def test_task_list_items_need_their_extension():
    (block,) = _blocks("- [x] done\n")
    assert block["children"][0]["checked"] is None


def _lists(node):
    for event, child in node.walk():
        if event == "enter" and child.type == NodeType.LIST:
            yield child


def test_spread_agrees_with_cmark():
    """The spreads come from the blank lines, as remark finds them, and agree with cmark.

    cmark decides whether each list is tight, and renders it so. The tree finds spread
    lists and items the way remark does, and should come to the same answer without the
    tree's falling back on cmark's.
    """
    checked = 0
    for markdown in FIXTURES:
        doc = parse(markdown, extensions=EXTENSIONS, footnotes=True)
        for node in _lists(doc):
            items = list(node.children)
            spread = any(
                item.next is not None
                and (
                    lib.mm_node_last_line_blank(item._ptr)
                    or _ends_with_blank_line(lib.cmark_node_last_child(item._ptr))
                )
                for item in items
            )
            spread = spread or any(_item_spread(item._ptr) for item in items)
            assert spread == (not node.list_tight), markdown
            checked += 1
    assert checked > 100


def test_spread_follows_a_changed_list_tight():
    doc = parse("- a\n- b\n")
    doc.first_child.list_tight = False
    assert doc.first_child.to_dict()["spread"] is True

    doc = parse("- a\n\n  b\n\n- c\n")
    doc.first_child.list_tight = True
    tree = doc.first_child.to_dict()
    assert tree["spread"] is False
    assert [item["spread"] for item in tree["children"]] == [False, False]


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------


def _cell(*children):
    return {"type": "tableCell", "children": list(children)}


def test_table():
    text = "| a | b | c | d |\n|:--|:-:|--:|---|\n| 1 | *2* |\n"
    assert _blocks(text, extensions=["table"]) == [
        {
            "type": "table",
            "align": ["left", "center", "right", None],
            "children": [
                {
                    "type": "tableRow",
                    "children": [_cell(_text("a")), _cell(_text("b")), _cell(_text("c")), _cell(_text("d"))],
                },
                {
                    # (a short row is filled out with empty cells, as cmark has it)
                    "type": "tableRow",
                    "children": [
                        _cell(_text("1")),
                        _cell({"type": "emphasis", "children": [_text("2")]}),
                        _cell(),
                        _cell(),
                    ],
                },
            ],
        }
    ]


def test_table_needs_its_extension():
    (block,) = _blocks("| a |\n| - |\n")
    assert block["type"] == "paragraph"


def test_escaped_pipe_in_a_cell():
    (block,) = _blocks("| a |\n| - |\n| b \\| c |\n", extensions=["table"])
    assert block["children"][1]["children"] == [_cell(_text("b | c"))]


# ---------------------------------------------------------------------------
# Footnotes
# ---------------------------------------------------------------------------


def test_footnotes():
    assert _blocks("Hi[^Note].\n\n[^note]: A *note*.\n", footnotes=True) == [
        _paragraph(
            _text("Hi"),
            {"type": "footnoteReference", "identifier": "note", "label": "note"},
            _text("."),
        ),
        {
            "type": "footnoteDefinition",
            "identifier": "note",
            "label": "note",
            "children": [_paragraph(_text("A "), {"type": "emphasis", "children": [_text("note")]}, _text("."))],
        },
    ]


def test_footnote_identifiers_are_normalized():
    # (as micromark normalizes them, so ẞ becomes ss)
    definition, paragraph = _blocks("[^ẞ]: German.\n\nA[^ẞ]\n", footnotes=True)
    assert (definition["identifier"], definition["label"]) == ("ss", "ẞ")
    assert paragraph["children"][1] == {"type": "footnoteReference", "identifier": "ss", "label": "ẞ"}


def test_footnote_reference_labels_are_their_definitions():
    # (cmark replaces a reference's text with its number, so the reference takes the label
    # of its definition, where remark keeps the reference's own)
    paragraph, _ = _blocks("A[^NOTE] b[^Note]\n\n[^note]: x\n", footnotes=True)
    references = [node for node in paragraph["children"] if node["type"] == "footnoteReference"]
    assert references == [{"type": "footnoteReference", "identifier": "note", "label": "note"}] * 2


def test_footnote_definitions_stay_where_they_were_written():
    # (cmark moves them to the end of the document, in the order that they're referenced)
    blocks = _blocks("[^a]: A.\n\nText[^b][^a].\n\n[^b]: B.\n\nEnd.\n", footnotes=True)
    assert [(block["type"], block.get("label")) for block in blocks] == [
        ("footnoteDefinition", "a"),
        ("paragraph", None),
        ("footnoteDefinition", "b"),
        ("paragraph", None),
    ]


def test_footnote_definition_before_a_paragraph_that_a_table_interrupts():
    text = "[^1]: Note.\n\nText[^1]\n| a |\n| - |\n"
    blocks = _blocks(text, footnotes=True, extensions=["table"])
    assert [block["type"] for block in blocks] == ["footnoteDefinition", "paragraph", "table"]


def test_unreferenced_footnote_definitions_are_left_out():
    # (cmark removes them)
    blocks = _blocks("Text.\n\n[^unused]: Nope.\n", footnotes=True)
    assert blocks == [_paragraph(_text("Text."))]


def test_footnote_definition_in_a_blockquote():
    # (cmark moves it out of the blockquote, to the document)
    blocks = _blocks("> [^a]: A.\n\nX[^a]\n", footnotes=True)
    assert [block["type"] for block in blocks] == ["blockquote", "footnoteDefinition", "paragraph"]


def test_footnotes_need_footnotes():
    # (without them, a footnote definition is a link reference definition)
    assert _inlines("Hi[^a].\n\n[^a]: A.\n") == [
        _text("Hi"),
        {"type": "link", "url": "A.", "title": None, "children": [_text("^a")]},
        _text("."),
    ]


def test_link_references_are_resolved():
    assert _blocks('[a][ref] ![b][ref]\n\n[ref]: /url "Title"\n') == [
        _paragraph(
            {"type": "link", "url": "/url", "title": "Title", "children": [_text("a")]},
            _text(" "),
            {"type": "image", "url": "/url", "title": "Title", "alt": "b"},
        )
    ]


# ---------------------------------------------------------------------------
# Math
# ---------------------------------------------------------------------------


def test_display_math_on_its_own_is_a_block():
    assert _blocks("$$\nx^2\n$$\n", extensions=["math"]) == [
        {
            "type": "math",
            "meta": None,
            "value": "x^2",
            "data": {
                "hName": "pre",
                "hChildren": [
                    {
                        "type": "element",
                        "tagName": "code",
                        "properties": {"className": ["language-math", "math-display"]},
                        "children": [_text("x^2")],
                    }
                ],
            },
        }
    ]
    assert _blocks("$$x$$", extensions=["math"])[0]["type"] == "math"


def test_inline_math():
    assert _inlines("So $a$ and $$b$$ inline.", extensions=["math"]) == [
        _text("So "),
        _inline_math("a"),
        _text(" and "),
        _inline_math("b", display=True),
        _text(" inline."),
    ]


def test_math_needs_its_extension():
    assert _inlines("So $a$.") == [_text("So $a$.")]


# ---------------------------------------------------------------------------
# Code
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, lang, meta, value",
    [
        ("```python\nx = 1\n```\n", "python", None, "x = 1"),
        ("```{python} #| echo: false\nx = 1\n```\n", "{python}", "#| echo: false", "x = 1"),
        ("```py\tmeta  data\nx\n```\n", "py", "meta  data", "x"),
        ("```\n```\n", None, None, ""),
        ("```py\n\n\nx\n\n```\n", "py", None, "\n\nx\n"),
        ("```py\nx\n", "py", None, "x"),
        ("~~~ js\nx\n~~~\n", "js", None, "x"),
        ("    indented\n", None, None, "indented"),
        ("```py\r\nx\r\n```\r\n", "py", None, "x"),
    ],
)
def test_code(text, lang, meta, value):
    assert _blocks(text) == [{"type": "code", "lang": lang, "meta": meta, "value": value}]


def test_inline_code():
    assert _inlines("`` a ` b ``") == [{"type": "inlineCode", "value": "a ` b"}]


# ---------------------------------------------------------------------------
# HTML and URLs
# ---------------------------------------------------------------------------


def test_html_is_left_out_by_default():
    assert _blocks("<div>\nraw\n</div>\n\nHi <b>there</b>\n") == [_paragraph(_text("Hi there"))]


def test_unsafe_keeps_html():
    assert _blocks("<div>\nraw\n</div>\n\nHi <b>there</b>\n", unsafe=True) == [
        {"type": "html", "value": "<div>\nraw\n</div>"},
        _paragraph(_text("Hi "), {"type": "html", "value": "<b>"}, _text("there"), {"type": "html", "value": "</b>"}),
    ]


def test_tagfilter():
    blocks = _blocks(
        "<div>\n<script>x</script>\n</div>\n\nA <script>y</script> <b title='<style>'>\n",
        unsafe=True,
        extensions=["tagfilter"],
    )
    assert blocks[0] == {"type": "html", "value": "<div>\n&lt;script>x&lt;/script>\n</div>"}
    assert [node["value"] for node in blocks[1]["children"] if node["type"] == "html"] == [
        "&lt;script>",
        "&lt;/script>",
        # (cmark checks an inline tag only at its start)
        "<b title='<style>'>",
    ]


def test_tagfilter_follows_markdown_to_html():
    text = "<TEXTAREA>\n<xmp/>\n<titles>\n\nA <iframe src=x> <plaintext\n>"
    html = markdown_to_html(text, unsafe=True, extensions=["tagfilter"])
    for node in _nodes(_tree(text, unsafe=True, extensions=["tagfilter"])):
        if node["type"] == "html":
            assert node["value"] in html


def test_html_is_left_out_of_a_paragraph_of_its_own():
    # (the paragraph is kept, as markdown_to_html() keeps it)
    assert _blocks("<b></b>\n\nText\n") == [_paragraph(), _paragraph(_text("Text"))]


def test_links_and_images():
    assert _inlines('[x](http://a "t") ![y](i.png)') == [
        {"type": "link", "url": "http://a", "title": "t", "children": [_text("x")]},
        _text(" "),
        {"type": "image", "url": "i.png", "title": None, "alt": "y"},
    ]


def test_autolinks():
    assert _inlines("<http://a.example> and www.b.example", extensions=["autolink"]) == [
        {"type": "link", "url": "http://a.example", "title": None, "children": [_text("http://a.example")]},
        _text(" and "),
        {"type": "link", "url": "http://www.b.example", "title": None, "children": [_text("www.b.example")]},
    ]


def test_image_alt_is_its_text():
    (image,) = _inlines("![a *b* `c` $d$ ![e](f.png)](g.png)", extensions=["math"])
    assert image == {"type": "image", "url": "g.png", "title": None, "alt": "a b c d e"}


DANGEROUS = [
    "javascript:alert(1)",
    "JavaScript:alert(1)",
    "vbscript:x",
    "file:///etc/passwd",
    "data:text/html,x",
    "DATA:text/html,x",
    "data:image/svg+xml,x",
]
SAFE = [
    "http://a.example",
    "data:image/png;base64,AA",
    "data:image/gif;base64,AA",
    "data:image/jpeg;base64,AA",
    "DATA:IMAGE/WEBP;base64,AA",
    "/javascript:x",
    "mailto:a@b.example",
]


@pytest.mark.parametrize("url", DANGEROUS)
def test_dangerous_urls_are_left_out(url):
    link, _, image = _inlines(f"[a](<{url}>) ![b](<{url}>)")
    assert (link["url"], image["url"]) == ("", "")
    link, _, image = _inlines(f"[a](<{url}>) ![b](<{url}>)", unsafe=True)
    assert (link["url"], image["url"]) == (url, url)


@pytest.mark.parametrize("url", DANGEROUS + SAFE)
def test_dangerous_urls_follow_markdown_to_html(url):
    (link,) = _inlines(f"[a](<{url}>)")
    html = markdown_to_html(f"[a](<{url}>)")
    assert ('href=""' in html) == (link["url"] == "")


def test_url_filter():
    def https(url, image):
        return None if "drop" in url else url.replace("http://", "https://")

    assert _inlines("[a](http://a) ![b](http://b.png) [c *d*](http://drop)", url_filter=https) == [
        {"type": "link", "url": "https://a", "title": None, "children": [_text("a")]},
        _text(" "),
        {"type": "image", "url": "https://b.png", "title": None, "alt": "b"},
        _text(" c "),
        {"type": "emphasis", "children": [_text("d")]},
    ]


# ---------------------------------------------------------------------------
# Node.to_dict()
# ---------------------------------------------------------------------------


def test_to_dict_matches_markdown_to_json():
    for markdown in FIXTURES:
        doc = parse(markdown, extensions=EXTENSIONS, footnotes=True)
        assert doc.to_dict() == json.loads(markdown_to_json(markdown, extensions=EXTENSIONS, footnotes=True))


def test_to_dict_of_a_subtree():
    doc = parse("# Hello, *world*!\n\n- a\n")
    heading = doc.first_child
    assert heading.to_dict() == _tree("# Hello, *world*!")["children"][0]
    assert heading.first_child.to_dict() == _text("Hello, ")
    assert heading.last_child.to_dict() == _text("!")
    item = doc.last_child.first_child
    assert item.to_dict() == _item(_paragraph(_text("a")))


def test_to_dict_unsafe():
    doc = parse("<div>\nraw\n</div>\n\n[a](javascript:x)\n")
    assert doc.to_dict()["children"] == [
        _paragraph({"type": "link", "url": "", "title": None, "children": [_text("a")]})
    ]
    unsafe = [
        {"type": "html", "value": "<div>\nraw\n</div>"},
        _paragraph({"type": "link", "url": "javascript:x", "title": None, "children": [_text("a")]}),
    ]
    assert doc.to_dict(unsafe=True)["children"] == unsafe
    # (raw HTML that's left out leaves an empty root)
    assert doc.first_child.to_dict() == {"type": "root", "children": []}
    assert doc.first_child.to_dict(unsafe=True) == {"type": "html", "value": "<div>\nraw\n</div>"}
    # (a tree that's parsed with `unsafe=True` keeps it)
    doc = parse("<div>\nraw\n</div>\n\n[a](javascript:x)\n", unsafe=True)
    assert doc.to_dict()["children"] == unsafe


def test_to_dict_is_keyword_only():
    with pytest.raises(TypeError):
        parse("x").to_dict(True)


def test_custom_nodes_give_their_children():
    doc = parse("Before\n")
    custom = Node.new(NodeType.CUSTOM_BLOCK)
    paragraph = Node.new(NodeType.PARAGRAPH)
    text = Node.new(NodeType.TEXT)
    text.literal = "Inside"
    paragraph.append_child(text)
    custom.append_child(paragraph)
    doc.append_child(custom)
    assert doc.to_dict()["children"] == [_paragraph(_text("Before")), _paragraph(_text("Inside"))]
    assert custom.to_dict() == {"type": "root", "children": [_paragraph(_text("Inside"))]}


def test_custom_inline_nodes_give_their_children():
    doc = parse("a *b* c\n")
    paragraph = doc.first_child
    custom = Node.new(NodeType.CUSTOM_INLINE)
    emphasis = paragraph.first_child.next
    emphasis.insert_before(custom)
    emphasis.unlink()
    custom.append_child(emphasis.first_child)
    # (the text that the custom node held is merged with the text around it)
    assert paragraph.to_dict() == _paragraph(_text("a b c"))


@pytest.mark.parametrize("first", [True, False])
def test_new_nodes_of_extension_types(first, monkeypatch):
    """A node that `Node.new()` makes with the type of an extension's node isn't the extension's."""
    # (cmark renders it as an unknown node, with no extension's data, so it gives its children,
    # and it has none; it used to crash, or, if it came first, make the extension's own nodes
    # of its type give their children too)
    text = "| a |\n| - |\n| ~~b~~ |\n"
    doc = parse(text, extensions=["table", "strikethrough"])
    kinds = {node.type_string: node.type for event, node in doc.walk() if event == "enter"}
    if first:
        monkeypatch.setattr(_mdast, "_extension_types", {})
    else:
        doc.to_dict()
    for name in ["table", "table_row", "table_cell", "strikethrough"]:
        assert Node.new(kinds[name]).to_dict() == {"type": "root", "children": []}
    doc.append_child(Node.new(kinds["table"]))
    assert [node["type"] for node in _nodes(doc.to_dict())] == [
        "root", "table", "tableRow", "tableCell", "text", "tableRow", "tableCell", "delete", "text"
    ]


def test_detached_node():
    node = Node.new(NodeType.PARAGRAPH)
    assert node.to_dict() == _paragraph()


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------


def test_indent():
    assert markdown_to_json("x", indent=2) == json.dumps(_tree("x"), indent=2)
    assert markdown_to_json("x", indent=0) == json.dumps(_tree("x"), indent=0)
    assert "\n" not in markdown_to_json("a\n\nb")
    assert " " not in markdown_to_json("a\n\nb")


@pytest.mark.parametrize("indent", ["2", 2.0, True])
def test_indent_must_be_an_int(indent):
    with pytest.raises(TypeError, match="indent"):
        markdown_to_json("x", indent=indent)


def test_indent_cant_be_negative():
    with pytest.raises(ValueError, match="indent"):
        markdown_to_json("x", indent=-1)


def test_every_fixture_gives_valid_json():
    for markdown in FIXTURES:
        for kwargs in [{}, dict(extensions=EXTENSIONS, footnotes=True, unsafe=True)]:
            tree = json.loads(markdown_to_json(markdown, **kwargs))
            assert tree["type"] == "root"
            for node in _nodes(tree):
                assert set(node) == FIELDS[node["type"]] | {"type"}, node


@pytest.mark.parametrize("indent", [None, 0, 2, 4])
def test_writing_without_recursion_gives_the_same_json(indent):
    separators = (",", ":") if indent is None else (",", ": ")
    for markdown in [*FIXTURES, "café ☃ \"quoted\" \\ \x01"]:
        tree = parse(markdown, extensions=EXTENSIONS, footnotes=True).to_dict()
        expected = json.dumps(tree, ensure_ascii=False, indent=indent, separators=separators)
        assert _dumps_iteratively(tree, indent) == expected
    for value in [{}, [], {"a": []}, [{}], {"a": None, "b": True, "c": 1}]:
        expected = json.dumps(value, ensure_ascii=False, indent=indent, separators=separators)
        assert _dumps_iteratively(value, indent) == expected


def test_deep_nesting():
    depth = 5000
    for indent in [None, 1]:
        written = markdown_to_json("> " * depth + "x", indent=indent)
        assert len(re.findall('"blockquote"', written)) == depth
        assert written.startswith("{")
        assert written.rstrip("\n ").endswith("}")
    node = parse("> " * depth + "x").to_dict()
    for _ in range(depth):
        (node,) = node["children"]
        assert node["type"] == "blockquote"
    assert node["children"] == [_paragraph(_text("x"))]


@pytest.mark.parametrize("depth", [10, 2 * _mdast._RECURSIVE_LEVELS])
def test_deep_tree_is_written_and_freed_without_recursion(depth, monkeypatch):
    """A deep tree isn't given to `json.dumps()`, and it's freed a node at a time. Both would
    recurse in C, and under WebAssembly (in Pyodide) running out of stack is a fatal error
    rather than a RecursionError that could be caught."""
    written_whole = []
    taken_apart = []

    def dumps(value, **kwargs):
        if isinstance(value, dict):
            written_whole.append(value)
        return json.dumps(value, **kwargs)

    def take_apart(tree):
        nodes = list(_nodes(tree))
        _take_apart(tree)
        taken_apart.extend(nodes)

    monkeypatch.setattr(_mdast, "json", SimpleNamespace(dumps=dumps))
    monkeypatch.setattr(_mdast, "_take_apart", take_apart)
    for indent in [None, 1]:
        written = markdown_to_json("> " * depth + "x", indent=indent)
        assert len(re.findall('"blockquote"', written)) == depth
    if depth > _mdast._RECURSIVE_LEVELS:
        assert written_whole == []
        # (the root, the block quotes, the paragraph, and the text, twice)
        assert len(taken_apart) == 2 * (depth + 3)
        assert not any("children" in node for node in taken_apart)
    else:
        assert len(written_whole) == 2
        assert taken_apart == []


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", [None, b"x", 1])
def test_text_must_be_a_str(text):
    with pytest.raises(TypeError):
        markdown_to_json(text)


def test_unknown_extension():
    with pytest.raises(ValueError, match="Unknown extension"):
        markdown_to_json("x", extensions=["tables"])


def test_keyword_only():
    with pytest.raises(TypeError):
        markdown_to_json("x", True)


# ---------------------------------------------------------------------------
# The command line
# ---------------------------------------------------------------------------


def test_cli():
    # (the format itself is tested with the other formats, in test_cli.py)
    runner = CliRunner()
    result = runner.invoke(main, ["--to", "json"], input="# Title\n\n<b>x</b>\n")
    assert result.exit_code == 0
    assert result.output == markdown_to_json("# Title\n\n<b>x</b>\n") + "\n"


def test_cli_options():
    # (--sourcepos and --width don't apply to JSON, and are ignored, as for the other
    # formats that they don't apply to)
    runner = CliRunner()
    text = "- [x] <b>x</b>\n"
    args = ["-t", "json", "-e", "tasklist", "--unsafe", "--sourcepos", "--width", "20"]
    result = runner.invoke(main, args, input=text)
    assert result.exit_code == 0
    assert json.loads(result.output) == _tree(text, extensions=["tasklist"], unsafe=True)
