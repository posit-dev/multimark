import gc
import json

import pytest

import multimark
from multimark import parse, Node, NodeType, ListType, DelimType, Options
from multimark._binding import ffi
from multimark._node import _ParseResult

RENDERERS = [
    "render_html",
    "render_xml",
    "render_latex",
    "render_man",
    "render_commonmark",
    "render_plaintext",
    "to_dict",
]


def _reuse_freed_memory():
    """Free what's unreachable, and make new trees that would reuse its memory."""
    gc.collect()
    return [parse("x " * 50 + "\n") for _ in range(200)]


def _trees():
    """The number of parsed trees that haven't been freed."""
    gc.collect()
    return sum(isinstance(obj, _ParseResult) for obj in gc.get_objects())


def _address(node):
    return int(ffi.cast("uintptr_t", node._ptr))


class _Lib:
    """The C library, with a record of the nodes that are given to `cmark_node_free()`."""

    def __init__(self, lib):
        self._lib = lib
        self._freed = []

    def __getattr__(self, name):
        return getattr(self._lib, name)

    def cmark_node_free(self, node):
        self._freed.append(int(ffi.cast("uintptr_t", node)))
        self._lib.cmark_node_free(node)

    def freed(self, *addresses):
        """Those of the addresses of nodes that were freed (with the nodes under them).

        They're in the order that they were freed in, once for each time. (The nodes of other
        tests can be freed during a test, so they're left out.)
        """
        return [address for address in self._freed if address in addresses]


@pytest.fixture
def lib(monkeypatch):
    """The C library, as `multimark._node` uses it, with a record of the nodes it frees."""
    lib = _Lib(multimark._node.lib)
    monkeypatch.setattr("multimark._node.lib", lib)
    return lib


class TestParse:
    """Tests for the parse() function."""

    def test_basic_parse(self):
        doc = parse("hello")
        assert doc.type == NodeType.DOCUMENT

    def test_empty_string(self):
        doc = parse("")
        assert doc.type == NodeType.DOCUMENT
        assert doc.first_child is None

    def test_parse_type_error(self):
        with pytest.raises(TypeError, match="Expected str"):
            parse(123)

    def test_parse_bytes_type_error(self):
        with pytest.raises(TypeError, match="Expected str"):
            parse(b"hello")

    def test_parse_with_extensions(self):
        doc = parse("| A |\n|---|\n| 1 |\n", extensions=["table"])
        found_table = False
        for event, node in doc.walk():
            if event == "enter" and node.type_string == "table":
                found_table = True
        assert found_table

    def test_parse_invalid_extension(self):
        with pytest.raises(ValueError, match="Unknown extension"):
            parse("hello", extensions=["bogus"])

    def test_parse_smart(self):
        doc = parse('"Hello"', smart=True)
        for event, node in doc.walk():
            if node.type == NodeType.TEXT:
                assert "\u201c" in node.literal
                break

    def test_parse_with_options_bitmask(self):
        doc = parse("# Hello\n", options=int(Options.SMART))
        assert doc.type == NodeType.DOCUMENT


class TestNodeType:
    """Tests for NodeType enum."""

    def test_block_types(self):
        assert NodeType.DOCUMENT is not None
        assert NodeType.PARAGRAPH is not None
        assert NodeType.HEADING is not None
        assert NodeType.BLOCK_QUOTE is not None
        assert NodeType.LIST is not None
        assert NodeType.ITEM is not None
        assert NodeType.CODE_BLOCK is not None
        assert NodeType.THEMATIC_BREAK is not None

    def test_inline_types(self):
        assert NodeType.TEXT is not None
        assert NodeType.EMPH is not None
        assert NodeType.STRONG is not None
        assert NodeType.LINK is not None
        assert NodeType.IMAGE is not None
        assert NodeType.CODE is not None
        assert NodeType.SOFTBREAK is not None
        assert NodeType.LINEBREAK is not None

    def test_html_types(self):
        assert NodeType.HTML_BLOCK is not None
        assert NodeType.HTML_INLINE is not None

    def test_node_type_values_are_ints(self):
        assert isinstance(NodeType.DOCUMENT.value, int)
        assert isinstance(NodeType.TEXT.value, int)


class TestNodeTraversal:
    """Tests for tree traversal properties."""

    def test_first_child(self):
        doc = parse("# Hello\n\nWorld\n")
        heading = doc.first_child
        assert heading.type == NodeType.HEADING

    def test_last_child(self):
        doc = parse("# Hello\n\nWorld\n")
        para = doc.last_child
        assert para.type == NodeType.PARAGRAPH

    def test_next_sibling(self):
        doc = parse("# Hello\n\nWorld\n")
        heading = doc.first_child
        para = heading.next
        assert para.type == NodeType.PARAGRAPH

    def test_previous_sibling(self):
        doc = parse("# Hello\n\nWorld\n")
        para = doc.last_child
        heading = para.previous
        assert heading.type == NodeType.HEADING

    def test_parent(self):
        doc = parse("**bold**")
        para = doc.first_child
        assert para.parent is doc

    def test_parent_of_root_is_none(self):
        doc = parse("hello")
        assert doc.parent is None

    def test_next_of_last_is_none(self):
        doc = parse("hello")
        last = doc.last_child
        assert last.next is None

    def test_previous_of_first_is_none(self):
        doc = parse("hello")
        first = doc.first_child
        assert first.previous is None

    def test_children_iterator(self):
        doc = parse("# One\n\nTwo\n\nThree\n")
        children = list(doc.children)
        assert len(children) == 3
        assert children[0].type == NodeType.HEADING
        assert children[1].type == NodeType.PARAGRAPH
        assert children[2].type == NodeType.PARAGRAPH

    def test_children_of_leaf(self):
        doc = parse("hello")
        text_node = doc.first_child.first_child  # paragraph > text
        children = list(text_node.children)
        assert children == []

    def test_node_identity(self):
        doc = parse("hello")
        assert doc.first_child is doc.first_child


class TestNodeWalk:
    """Tests for the walk() iterator."""

    def test_walk_events(self):
        doc = parse("**bold**")
        events = list(doc.walk())
        # Should have enter/exit pairs for container nodes
        event_types = [e for e, _ in events]
        assert "enter" in event_types
        assert "exit" in event_types

    def test_walk_enter_exit_pairs(self):
        doc = parse("**bold**")
        enters = [(e, n.type_string) for e, n in doc.walk() if e == "enter"]
        exits = [(e, n.type_string) for e, n in doc.walk() if e == "exit"]
        # Container nodes should have matching enter/exit
        enter_types = [t for _, t in enters]
        exit_types = [t for _, t in exits]
        assert "document" in enter_types
        assert "document" in exit_types

    def test_walk_text_only_enter(self):
        doc = parse("hello")
        for event, node in doc.walk():
            if node.type == NodeType.TEXT:
                assert event == "enter"

    def test_walk_heading(self):
        doc = parse("# Hello\n")
        found = False
        for event, node in doc.walk():
            if event == "enter" and node.type == NodeType.HEADING:
                assert node.heading_level == 1
                found = True
        assert found

    def test_walk_link(self):
        doc = parse("[text](http://example.com)\n")
        found = False
        for event, node in doc.walk():
            if event == "enter" and node.type == NodeType.LINK:
                assert node.url == "http://example.com"
                found = True
        assert found

    def test_walk_collect_all_text(self):
        doc = parse("Hello **world** end")
        texts = []
        for event, node in doc.walk():
            if event == "enter" and node.type == NodeType.TEXT:
                texts.append(node.literal)
        assert texts == ["Hello ", "world", " end"]


class TestNodeProperties:
    """Tests for node property accessors."""

    def test_heading_level(self):
        for level in range(1, 7):
            doc = parse(f"{'#' * level} Heading\n")
            h = doc.first_child
            assert h.heading_level == level

    def test_literal_text(self):
        doc = parse("hello world")
        text_node = doc.first_child.first_child
        assert text_node.literal == "hello world"

    def test_literal_code(self):
        doc = parse("`code`")
        for event, node in doc.walk():
            if node.type == NodeType.CODE:
                assert node.literal == "code"

    def test_literal_none_for_containers(self):
        doc = parse("hello")
        assert doc.literal is None  # DOCUMENT has no literal

    def test_url_link(self):
        doc = parse("[text](http://example.com)\n")
        for event, node in doc.walk():
            if node.type == NodeType.LINK:
                assert node.url == "http://example.com"
                break

    def test_title_link(self):
        doc = parse('[text](http://x.com "My Title")\n')
        for event, node in doc.walk():
            if node.type == NodeType.LINK:
                assert node.title == "My Title"
                break

    def test_url_image(self):
        doc = parse("![alt](http://img.com/photo.png)\n")
        for event, node in doc.walk():
            if node.type == NodeType.IMAGE:
                assert node.url == "http://img.com/photo.png"
                break

    def test_list_type_bullet(self):
        doc = parse("- one\n- two\n")
        for event, node in doc.walk():
            if node.type == NodeType.LIST:
                assert node.list_type == ListType.BULLET
                break

    def test_list_type_ordered(self):
        doc = parse("1. one\n2. two\n")
        for event, node in doc.walk():
            if node.type == NodeType.LIST:
                assert node.list_type == ListType.ORDERED
                assert node.list_start == 1
                break

    def test_list_start_nonone(self):
        doc = parse("3. three\n4. four\n")
        for event, node in doc.walk():
            if node.type == NodeType.LIST:
                assert node.list_start == 3
                break

    def test_list_tight(self):
        doc = parse("- one\n- two\n")
        for event, node in doc.walk():
            if node.type == NodeType.LIST:
                assert node.list_tight is True
                break

    def test_list_loose(self):
        doc = parse("- one\n\n- two\n")
        for event, node in doc.walk():
            if node.type == NodeType.LIST:
                assert node.list_tight is False
                break

    def test_fence_info(self):
        doc = parse("```python\ncode\n```\n")
        for event, node in doc.walk():
            if node.type == NodeType.CODE_BLOCK:
                assert node.fence_info == "python"
                break

    def test_fence_info_empty(self):
        doc = parse("```\ncode\n```\n")
        for event, node in doc.walk():
            if node.type == NodeType.CODE_BLOCK:
                assert node.fence_info == ""
                break

    def test_type_string(self):
        doc = parse("hello")
        assert doc.type_string == "document"
        assert doc.first_child.type_string == "paragraph"

    def test_type_string_of_footnotes(self):
        """Footnote references and definitions have names."""
        # (they used to be "<unknown>")
        doc = parse("a[^1]\n\n[^1]: The note.\n", footnotes=True)
        reference, definition = doc.first_child.last_child, doc.last_child
        assert reference.type_string == "footnote_reference"
        assert definition.type_string == "footnote_definition"
        assert repr(reference) == "<Node footnote_reference>"
        assert Node.new(NodeType.FOOTNOTE_DEFINITION).type_string == "footnote_definition"


class TestNodeSourcepos:
    """Tests for source position properties."""

    def test_heading_sourcepos(self):
        doc = parse("# Hello\n", options=int(Options.SOURCEPOS))
        h = doc.first_child
        assert h.start_line == 1
        assert h.start_column == 1
        assert h.end_line == 1

    def test_multiline_sourcepos(self):
        doc = parse("# H1\n\npara\n", options=int(Options.SOURCEPOS))
        para = doc.last_child
        assert para.start_line == 3

    def test_sourcepos_zero_without_flag(self):
        # Without SOURCEPOS option, positions should still be available
        # (cmark always tracks them; the option controls HTML output)
        doc = parse("# Hello\n")
        h = doc.first_child
        assert h.start_line == 1


class TestNodeRendering:
    """Tests for rendering from Node."""

    def test_render_html(self):
        doc = parse("**bold**")
        assert doc.render_html() == "<p><strong>bold</strong></p>\n"

    def test_render_html_unsafe(self):
        doc = parse("<div>raw</div>", unsafe=True)
        html = doc.render_html(unsafe=True)
        assert "<div>raw</div>" in html

    def test_render_html_sourcepos(self):
        doc = parse("hello")
        html = doc.render_html(sourcepos=True)
        assert "data-sourcepos" in html

    def test_render_xml(self):
        doc = parse("**bold**")
        xml = doc.render_xml()
        assert "<?xml" in xml
        assert "<strong>" in xml

    def test_render_latex(self):
        doc = parse("**bold**")
        latex = doc.render_latex()
        assert "\\textbf{bold}" in latex

    def test_render_man(self):
        doc = parse("**bold**")
        man = doc.render_man()
        assert "\\f[B]bold\\f[]" in man

    def test_render_commonmark(self):
        doc = parse("*italic*")
        cm = doc.render_commonmark()
        assert "*italic*" in cm

    def test_render_plaintext(self):
        doc = parse("# Heading\n\n**bold** and *italic*\n")
        assert doc.render_plaintext() == "Heading\n\nbold and italic\n"

    def test_render_plaintext_subtree(self):
        doc = parse("# Heading\n\n**bold** paragraph\n")
        assert doc.last_child.render_plaintext() == "bold paragraph\n"

    def test_render_plaintext_width(self):
        doc = parse("word " * 50)
        lines = doc.render_plaintext(width=40).splitlines()
        assert len(lines) > 1
        assert all(len(line) <= 40 for line in lines)

    def test_render_subtree(self):
        doc = parse("# Heading\n\nParagraph\n")
        para = doc.last_child
        html = para.render_html()
        assert "<p>Paragraph</p>" in html
        assert "<h1>" not in html

    @pytest.mark.parametrize("method", RENDERERS)
    @pytest.mark.parametrize(
        "text, kwargs",
        [
            ("a\nb\n", {"hardbreaks": True}),
            ("a\nb\n", {"options": Options.NOBREAKS}),
            ("<b>x</b> [y](javascript:z)\n", {"unsafe": True}),
            ("<b>x</b> <script>y</script>\n", {"unsafe": True, "extensions": ["tagfilter"]}),
            (
                "```py extra\nx\n```\n",
                {"options": Options.GITHUB_PRE_LANG | Options.FULL_INFO_STRING},
            ),
            (
                "| a |\n|:-:|\n| b |\n",
                {"extensions": ["table"], "options": Options.TABLE_PREFER_STYLE_ATTRIBUTES},
            ),
            ("# h\n", {"options": Options.SOURCEPOS}),
        ],
    )
    def test_parse_options(self, text, kwargs, method):
        """A tree is rendered with the options that it was parsed with, as by the renderers."""
        # (they used to be left out, so that `parse(text, unsafe=True)` and the like did nothing)
        output = getattr(parse(text, **kwargs), method)()
        if method == "to_dict":
            assert output == json.loads(multimark.markdown_to_json(text, **kwargs))
        else:
            assert output == getattr(multimark, method.replace("render_", "markdown_to_"))(
                text, **kwargs
            )

    def test_render_options(self):
        """The `options` of a render method are added to those that the tree was parsed with."""
        doc = parse("<i>a</i>\nb\n", unsafe=True)
        assert doc.render_html(options=Options.HARDBREAKS) == "<p><i>a</i><br />\nb</p>\n"
        assert doc.render_latex(options=Options.NOBREAKS) == "a b\n"
        assert doc.render_man(options=Options.HARDBREAKS) == ".PP\na.PD 0\n.P\n.PD\nb\n"
        assert doc.render_commonmark(options=Options.HARDBREAKS) == "<i>a</i>  \nb\n"
        assert doc.render_plaintext(options=Options.NOBREAKS) == "a b\n"
        assert doc.to_dict(options=Options.HARDBREAKS)["children"][0]["children"][3] == {
            "type": "break"
        }
        xml = parse("a\n").render_xml(options=Options.SOURCEPOS)
        assert '<document sourcepos="1:1-1:1"' in xml

    def test_tagfilter(self):
        """A tree that's parsed with the tagfilter extension is rendered with it."""
        doc = parse("<script>x</script>\n", extensions=["tagfilter"])
        assert doc.render_html(unsafe=True) == "&lt;script>x&lt;/script>\n"
        assert doc.to_dict(unsafe=True)["children"] == [
            {"type": "html", "value": "&lt;script>x&lt;/script>"}
        ]
        script = doc.first_child
        script.unlink()
        assert script.render_html(unsafe=True) == "&lt;script>x&lt;/script>\n"
        assert parse("<script>x</script>\n").render_html(unsafe=True) == "<script>x</script>\n"

    def test_options_of_moved_nodes(self):
        """A node keeps its tree's options when it's unlinked, and takes another's if moved."""
        para = parse("a\nb\n", hardbreaks=True).first_child
        para.unlink()
        assert para.render_html() == "<p>a<br />\nb</p>\n"
        other = parse("c\n", options=Options.NOBREAKS)
        other.append_child(para)
        assert para.render_html() == "<p>a b</p>\n"
        quote = Node.new(NodeType.BLOCK_QUOTE)
        quote.append_child(para)
        assert quote.render_html() == "<blockquote>\n<p>a\nb</p>\n</blockquote>\n"


class TestNodeMutation:
    """Tests for AST mutation."""

    def test_set_literal(self):
        doc = parse("hello")
        text_node = doc.first_child.first_child
        text_node.literal = "goodbye"
        assert "goodbye" in doc.render_html()
        assert "hello" not in doc.render_html()

    def test_set_url(self):
        doc = parse("[text](http://old.com)\n")
        for _, node in doc.walk():
            if node.type == NodeType.LINK:
                node.url = "http://new.com"
                break
        assert "http://new.com" in doc.render_html()

    def test_set_title(self):
        doc = parse('[text](http://x.com "old")\n')
        for _, node in doc.walk():
            if node.type == NodeType.LINK:
                node.title = "new title"
                break
        # Title appears in rendered HTML
        assert "new title" in doc.render_html()

    def test_set_heading_level(self):
        doc = parse("# H1\n")
        h = doc.first_child
        h.heading_level = 3
        assert "<h3>" in doc.render_html()

    def test_set_list_type(self):
        doc = parse("- one\n- two\n")
        for _, node in doc.walk():
            if node.type == NodeType.LIST:
                node.list_type = ListType.ORDERED
                node.list_start = 1
                break
        html = doc.render_html()
        assert "<ol>" in html

    def test_set_list_start(self):
        doc = parse("1. one\n2. two\n")
        for _, node in doc.walk():
            if node.type == NodeType.LIST:
                node.list_start = 5
                break
        html = doc.render_html()
        assert 'start="5"' in html

    def test_set_list_tight(self):
        doc = parse("- one\n- two\n")
        for _, node in doc.walk():
            if node.type == NodeType.LIST:
                node.list_tight = False
                break
        # Loose lists have <p> inside items
        html = doc.render_html()
        assert "<p>" in html

    def test_set_fence_info(self):
        doc = parse("```\ncode\n```\n")
        for _, node in doc.walk():
            if node.type == NodeType.CODE_BLOCK:
                node.fence_info = "python"
                break
        html = doc.render_html()
        assert "python" in html

    def test_unlink(self):
        doc = parse("# Heading\n\nPara\n")
        heading = doc.first_child
        heading.unlink()
        html = doc.render_html()
        assert "<h1>" not in html
        assert "<p>Para</p>" in html

    def test_append_child(self):
        doc = parse("hello\n")
        new_para = Node.new(NodeType.PARAGRAPH)
        new_text = Node.new(NodeType.TEXT)
        new_text.literal = "appended"
        new_para.append_child(new_text)
        doc.append_child(new_para)
        html = doc.render_html()
        assert "appended" in html

    def test_prepend_child(self):
        doc = parse("hello\n")
        heading = Node.new(NodeType.HEADING)
        heading.heading_level = 1
        text = Node.new(NodeType.TEXT)
        text.literal = "Title"
        heading.append_child(text)
        doc.prepend_child(heading)
        html = doc.render_html()
        assert html.startswith("<h1>Title</h1>\n<p>hello</p>")

    def test_insert_before(self):
        doc = parse("# H1\n\nParagraph\n")
        para = doc.last_child
        new_para = Node.new(NodeType.PARAGRAPH)
        text = Node.new(NodeType.TEXT)
        text.literal = "inserted"
        new_para.append_child(text)
        para.insert_before(new_para)
        html = doc.render_html()
        # "inserted" should come before "Paragraph"
        assert html.index("inserted") < html.index("Paragraph")

    def test_insert_after(self):
        doc = parse("# H1\n\nParagraph\n")
        heading = doc.first_child
        new_para = Node.new(NodeType.PARAGRAPH)
        text = Node.new(NodeType.TEXT)
        text.literal = "after heading"
        new_para.append_child(text)
        heading.insert_after(new_para)
        html = doc.render_html()
        assert html.index("after heading") < html.index("Paragraph")

    def test_replace(self):
        doc = parse("# Old\n\nPara\n")
        heading = doc.first_child
        new_heading = Node.new(NodeType.HEADING)
        new_heading.heading_level = 2
        text = Node.new(NodeType.TEXT)
        text.literal = "New"
        new_heading.append_child(text)
        heading.replace(new_heading)
        html = doc.render_html()
        assert "<h2>New</h2>" in html
        assert "<h1>" not in html

    @pytest.mark.parametrize("unlink_first", [False, True])
    def test_moved_nodes_keep_their_tree(self, unlink_first):
        """The nodes in a subtree that's moved to another tree keep that tree alive."""
        # (they used to keep only the old tree alive, and read freed memory once the new one
        # was freed)
        a = parse("# A *few words*\n")
        b = parse("para\n")
        heading = a.first_child
        emph = heading.last_child
        if unlink_first:
            heading.unlink()
        b.append_child(heading)
        del a, b, heading
        junk = _reuse_freed_memory()
        assert emph.first_child.literal == "few words"
        assert emph.parent.parent.render_html() == "<p>para</p>\n<h1>A <em>few words</em></h1>\n"
        assert len(junk) == 200

    def test_replacing_node_keeps_its_tree(self):
        """A node that replaces another keeps the tree that it's in now alive."""
        doc = parse("# Old\n\nPara\n")
        heading = doc.first_child
        new_heading = Node.new(NodeType.HEADING)
        text = Node.new(NodeType.TEXT)
        text.literal = "New"
        new_heading.append_child(text)
        heading.replace(new_heading)
        del doc, heading, new_heading
        junk = _reuse_freed_memory()
        assert text.parent.parent.render_html() == "<h1>New</h1>\n<p>Para</p>\n"
        assert len(junk) == 200

    def test_replaced_node_is_usable(self):
        """A node that's replaced, and the nodes under it, can still be used."""
        doc = parse("# A *few words*\n\nPara\n")
        heading = doc.first_child
        emph = heading.last_child
        heading.replace(Node.new(NodeType.THEMATIC_BREAK))
        del doc
        junk = _reuse_freed_memory()
        assert heading.parent is None
        assert emph.parent == heading
        assert heading.render_html() == "<h1>A <em>few words</em></h1>\n"
        assert len(junk) == 200

    def test_unlink_root(self):
        """Unlinking a node with no parent leaves it as it is."""
        # (unlinking the root of a parsed tree used to let the tree be freed while in use)
        doc = parse("# A *few words*\n")
        doc.unlink()
        junk = _reuse_freed_memory()
        assert doc.render_html() == "<h1>A <em>few words</em></h1>\n"
        assert len(junk) == 200

    def test_unwrap(self):
        """A node can be replaced with one of its children."""
        doc = parse("a **b** c\n")
        strong = doc.first_child.first_child.next
        strong.replace(strong.first_child)
        assert doc.render_html() == "<p>a b c</p>\n"
        assert strong.parent is None

    def test_move_child_to_end(self):
        """A child can be appended to its own parent, which moves it to the end."""
        doc = parse("a *b* c\n")
        para = doc.first_child
        para.append_child(para.first_child)
        assert doc.render_html() == "<p><em>b</em> ca </p>\n"

    @pytest.mark.parametrize(
        "method, target, other",
        [
            ("append_child", "inner", "inner"),
            ("prepend_child", "inner", "inner"),
            ("insert_before", "inner", "inner"),
            ("insert_after", "inner", "inner"),
            ("replace", "inner", "inner"),
            ("append_child", "inner", "outer"),
            ("prepend_child", "text", "outer"),
            ("insert_before", "para", "inner"),
            ("insert_after", "text", "outer"),
            ("replace", "para", "outer"),
        ],
    )
    def test_move_into_itself(self, method, target, other):
        """A node can't be moved into or next to itself, or into a node that's inside it."""
        # (this used to make a cycle in the tree, which could hang or crash when used)
        doc = parse("> > text\n")
        outer = doc.first_child
        inner = outer.first_child
        para = inner.first_child
        nodes = {"outer": outer, "inner": inner, "para": para, "text": para.first_child}
        html = doc.render_html()
        with pytest.raises(ValueError, match="Can't insert a node"):
            getattr(nodes[target], method)(nodes[other])
        assert doc.render_html() == html


def _on_its_own(kind):
    """A node with none of the nodes that the parser puts around it (or a new one)."""
    if kind == "paragraph":
        node = parse("A *word*.\n\nNext.\n").first_child
    elif kind == "item":
        node = parse("- A *word*.\n- Next.\n").first_child.first_child
    elif kind == "new item":
        node = Node.new(NodeType.ITEM)
        node.append_child(parse("A *word*.\n").first_child)
    else:
        table = parse("| a | b |\n|:-|-:|\n| A *word*. | 2 |\n", extensions=["table"]).first_child
        node = table.last_child if kind == "row" else table.last_child.first_child
    node.unlink()
    return node


class TestRenderingEditedTrees:
    """Rendering trees in which nodes were moved, unlinked, or made with `Node.new()`."""

    # (each of these used to crash a renderer, or read freed memory, since cmark's renderers
    # took the nodes to be as the parser left them)

    @pytest.mark.parametrize("method", RENDERERS)
    @pytest.mark.parametrize("kind", ["paragraph", "item", "new item", "cell", "row"])
    def test_node_on_its_own(self, kind, method):
        """A paragraph, list item, table cell or table row can be rendered on its own."""
        output = getattr(_on_its_own(kind), method)()
        assert "word" in str(output)

    def test_node_on_its_own_output(self):
        assert _on_its_own("paragraph").render_html() == "<p>A <em>word</em>.</p>\n"
        assert _on_its_own("item").render_html() == "<li>\n<p>A <em>word</em>.</p>\n</li>\n"
        assert _on_its_own("new item").render_commonmark() == "  - A *word*.\n"
        assert _on_its_own("cell").render_html() == "<td>A <em>word</em>.</td>"
        assert _on_its_own("row").render_commonmark() == "| A *word*. | 2 |\n"

    @pytest.mark.parametrize("text, marker", [("3. a\n4. b\n", "4.  "), ("- a\n- b\n", "  - ")])
    def test_item_out_of_its_list(self, text, marker):
        """An item that's taken out of its list is a bullet item, with no number."""
        # (it used to be numbered 0)
        item = parse(text).first_child.last_child
        assert item.render_commonmark() == f"{marker}b\n"
        item.unlink()
        assert item.render_commonmark() == "  - b\n"
        assert item.render_plaintext() == "  - b\n"
        assert item.render_man() == ".IP \\[bu] 2\nb\n"

    @pytest.mark.parametrize("method", RENDERERS)
    def test_moved_table_parts(self, method):
        """Table cells and rows can be moved out of their tables, or into other ones."""
        doc = parse(
            "| a | b |\n|:-|-:|\n| one | two |\n\n| x |\n|:-:|\n| y |\n\n- item\n\n> quote\n",
            extensions=["table"],
        )
        wide, narrow, items, quote = doc.children
        narrow.first_child.append_child(wide.first_child.last_child)
        items.first_child.append_child(wide.last_child.first_child)
        quote.append_child(wide.last_child)
        output = str(getattr(doc, method)())
        assert all(word in output for word in ["one", "two", "b", "x", "y", "item", "quote"])

    def test_moved_cell_past_the_columns_of_its_table(self):
        """A cell that's moved past the columns of a table has no alignment."""
        # (its alignment used to be read from past the end of the table's alignments,
        # where the memory happened to give none; the AddressSanitizer job in CI catches it)
        doc = parse("| a | b |\n|:-|-:|\n\n| x |\n|:-:|\n", extensions=["table"])
        wide, narrow = doc.children
        narrow.first_child.append_child(wide.first_child.last_child)
        assert '<th align="center">x</th>\n<th>b</th>\n' in doc.render_html()

    def test_new_footnote_reference(self):
        """A footnote reference with no definition is labeled with its own text."""
        para = parse("a\n").first_child
        reference = Node.new(NodeType.FOOTNOTE_REFERENCE)
        reference.literal = "note"
        para.append_child(reference)
        assert para.render_html() == (
            '<p>a<sup class="footnote-ref"><a href="#fn-note" id="fnref-note" '
            "data-footnote-ref>note</a></sup></p>\n"
        )
        assert para.render_commonmark() == "a[^note]\n"
        assert para.render_plaintext() == "a[^note]\n"
        for method in RENDERERS:
            getattr(para, method)()

    @pytest.mark.parametrize(
        "text, latex, commonmark",
        [
            ("<http://x.y>\n", "\\href{http://x.y}{http://x.yz}\n", "[http://x.yz](http://x.y)\n"),
            # (the link is an autolink if all of its text is its URL)
            ("[http://x.y](http://x.yz)\n", "\\url{http://x.yz}\n", "<http://x.yz>\n"),
        ],
    )
    def test_text_nodes_in_a_link(self, text, latex, commonmark):
        """The text nodes of a link are left as they are when it's rendered."""
        # (the LaTeX and CommonMark renderers merged them, to see whether the link is an
        # autolink, which freed all but the first)
        doc = parse(text)
        link = doc.first_child.first_child
        extra = Node.new(NodeType.TEXT)
        extra.literal = "z"
        link.append_child(extra)
        assert doc.render_latex() == latex
        assert [child.literal for child in link.children] == ["http://x.y", "z"]
        assert doc.render_commonmark() == commonmark
        assert [child.literal for child in link.children] == ["http://x.y", "z"]
        junk = _reuse_freed_memory()
        assert extra.literal == "z"
        assert extra.parent == link
        assert len(junk) == 200

    @pytest.mark.parametrize("edit", ["unlink", "move"])
    def test_inline_nodes_keep_their_text(self, edit):
        """Inline nodes moved out of a tree keep their text once the tree is freed."""
        # (the parser left their text pointing into that of their paragraph, which was freed
        # with the tree)
        para = parse("A text, <b>html</b> and *more text*.\n").first_child
        nodes = list(para.children)
        other = parse("b\n").first_child
        for node in nodes:
            if edit == "unlink":
                node.unlink()
            else:
                other.append_child(node)
        del para
        junk = _reuse_freed_memory()
        assert "".join(node.render_html(unsafe=True) for node in nodes) == (
            "A text, <b>html</b> and <em>more text</em>."
        )
        if edit == "move":
            assert other.render_commonmark() == "bA text, <b>html</b> and *more text*.\n"
        assert len(junk) == 200

    @pytest.mark.parametrize(
        "edit", ["unlink", "move", "unlink definition", "move definition", "replace"]
    )
    def test_footnote_reference_keeps_its_definition(self, edit):
        """A footnote reference keeps alive the tree that its definition is in."""
        # (the definition used to be freed with its tree, which the reference wasn't in)
        doc = parse("a[^1]\n\n[^1]: The note.\n", footnotes=True)
        other = parse("b\n")
        para, definition = doc.first_child, doc.last_child
        if edit == "unlink":
            para.unlink()
        elif edit == "move":
            other.append_child(para)
        elif edit == "unlink definition":
            definition.unlink()
        elif edit == "move definition":
            other.append_child(definition)
        else:
            other.first_child.replace(para)
        del doc, other, definition
        junk = _reuse_freed_memory()
        assert para.render_html() == (
            '<p>a<sup class="footnote-ref"><a href="#fn-1" id="fnref-1" '
            "data-footnote-ref>1</a></sup></p>\n"
        )
        assert para.render_commonmark() == "a[^1]\n"
        assert para.to_dict()["children"][1]["label"] == "1"
        assert len(junk) == 200

    def test_footnote_trees_are_freed(self):
        """Trees that keep each other alive, for their footnotes, are freed once unused."""
        before = _trees()
        doc = parse("a[^1]\n\n[^1]: The note.\n", footnotes=True)
        other = parse("b\n")
        other.append_child(doc.first_child)
        assert _trees() == before + 2
        del doc
        assert _trees() == before + 2
        del other
        assert _trees() == before

    def test_trees_without_footnotes_are_freed(self):
        """A tree that a node (with no footnotes) moved out of is freed once unused."""
        before = _trees()
        doc = parse("a\n\nb[^1]\n\n[^1]: The note.\n", footnotes=True)
        other = parse("b\n")
        other.append_child(doc.first_child)
        del doc
        assert _trees() == before + 1


class TestFreeingTrees:
    """The trees of nodes from `Node.new()`, `unlink()` and `replace()` are freed once unused."""

    # (they used to be left in memory)

    def test_new_node(self, lib):
        node = Node.new(NodeType.PARAGRAPH)
        node.append_child(Node.new(NodeType.TEXT))
        address = _address(node)
        del node
        gc.collect()
        assert lib.freed(address) == [address]

    @pytest.mark.parametrize("edit", ["unlink", "replace"])
    def test_unlinked_node(self, edit, lib):
        doc = parse("# A *few words*\n\nPara\n")
        heading = doc.first_child
        emph = heading.last_child
        if edit == "unlink":
            heading.unlink()
        else:
            heading.replace(Node.new(NodeType.THEMATIC_BREAK))
        address, document = _address(heading), _address(doc)
        del heading
        gc.collect()
        # (a node under the heading keeps its tree alive)
        assert lib.freed(address, document) == []
        assert emph.parent.render_html() == "<h1>A <em>few words</em></h1>\n"
        del emph
        gc.collect()
        assert lib.freed(address, document) == [address]
        assert doc.render_html() == (
            "<p>Para</p>\n" if edit == "unlink" else "<hr />\n<p>Para</p>\n"
        )
        del doc
        gc.collect()
        assert lib.freed(address, document) == [address, document]

    @pytest.mark.parametrize("kind", ["new", "unlinked", "new tree"])
    def test_moved_node(self, kind, lib):
        """A node that's moved into another tree is freed with that tree (and only then)."""
        # (it would be freed twice, if the tree that it was in freed it too)
        doc = parse("a\n")
        if kind == "new":
            node = Node.new(NodeType.THEMATIC_BREAK)
        elif kind == "unlinked":
            node = parse("---\n").first_child
            node.unlink()
        else:
            node = Node.new(NodeType.BLOCK_QUOTE)
            node.append_child(Node.new(NodeType.THEMATIC_BREAK))
        address, document = _address(node), _address(doc)
        doc.append_child(node)
        del node
        gc.collect()
        assert lib.freed(address, document) == []
        assert doc.render_html() == (
            "<p>a</p>\n<blockquote>\n<hr />\n</blockquote>\n"
            if kind == "new tree"
            else "<p>a</p>\n<hr />\n"
        )
        del doc
        gc.collect()
        assert lib.freed(address, document) == [document]

    def test_unlinked_footnote_definition(self, lib):
        """An unlinked footnote definition is freed with the references to it."""
        doc = parse("a[^1]\n\n[^1]: The note.\n", footnotes=True)
        definition = doc.last_child
        definition.unlink()
        address, document = _address(definition), _address(doc)
        del definition
        gc.collect()
        assert lib.freed(address, document) == []
        assert doc.render_commonmark() == "a[^1]\n"
        del doc
        gc.collect()
        # (the two trees keep each other alive, so they're freed together, in either order)
        assert sorted(lib.freed(address, document)) == sorted([address, document])


class TestNodeNew:
    """Tests for Node.new() factory."""

    def test_new_text(self):
        n = Node.new(NodeType.TEXT)
        assert n.type == NodeType.TEXT
        n.literal = "hello"
        assert n.literal == "hello"

    def test_new_heading(self):
        n = Node.new(NodeType.HEADING)
        n.heading_level = 3
        assert n.heading_level == 3

    def test_new_paragraph(self):
        n = Node.new(NodeType.PARAGRAPH)
        assert n.type == NodeType.PARAGRAPH

    def test_new_link(self):
        n = Node.new(NodeType.LINK)
        n.url = "http://example.com"
        n.title = "Example"
        assert n.url == "http://example.com"
        assert n.title == "Example"

    def test_new_code_block(self):
        n = Node.new(NodeType.CODE_BLOCK)
        n.literal = "print('hello')"
        n.fence_info = "python"
        assert n.literal == "print('hello')"
        assert n.fence_info == "python"

    def test_new_list(self):
        n = Node.new(NodeType.LIST)
        n.list_type = ListType.ORDERED
        n.list_start = 1
        assert n.list_type == ListType.ORDERED


class TestNodeRepr:
    """Tests for Node.__repr__."""

    def test_document_repr(self):
        doc = parse("hello")
        assert "document" in repr(doc)

    def test_heading_repr(self):
        doc = parse("# Hello\n")
        h = doc.first_child
        assert "heading" in repr(h)
        assert "level=1" in repr(h)

    def test_text_repr(self):
        doc = parse("hello world")
        text = doc.first_child.first_child
        r = repr(text)
        assert "text" in r
        assert "hello" in r

    def test_link_repr(self):
        doc = parse("[t](http://x.com)\n")
        for _, node in doc.walk():
            if node.type == NodeType.LINK:
                assert "http://x.com" in repr(node)
                break

    def test_long_text_truncated(self):
        doc = parse("a" * 100)
        text = doc.first_child.first_child
        r = repr(text)
        assert "..." in r
        assert len(r) < 100


class TestNodeEquality:
    """Tests for Node equality and hashing."""

    def test_same_node_equal(self):
        doc = parse("hello")
        assert doc.first_child == doc.first_child

    def test_different_nodes_not_equal(self):
        doc = parse("# A\n\nB\n")
        assert doc.first_child != doc.last_child

    def test_node_hashable(self):
        doc = parse("hello")
        s = {doc, doc.first_child}
        assert len(s) == 2

    def test_identity_preserved(self):
        doc = parse("hello")
        a = doc.first_child
        b = doc.first_child
        assert a is b


class TestNodeErrors:
    """Tests for error handling in Node operations."""

    def test_set_literal_type_error(self):
        doc = parse("hello")
        text = doc.first_child.first_child
        with pytest.raises(TypeError):
            text.literal = 123

    def test_set_url_type_error(self):
        doc = parse("[t](http://x.com)\n")
        for _, node in doc.walk():
            if node.type == NodeType.LINK:
                with pytest.raises(TypeError):
                    node.url = 123
                break

    def test_set_heading_level_on_non_heading(self):
        doc = parse("hello")
        para = doc.first_child
        with pytest.raises(ValueError):
            para.heading_level = 1

    def test_set_literal_on_container(self):
        doc = parse("hello")
        with pytest.raises(ValueError):
            doc.literal = "text"
