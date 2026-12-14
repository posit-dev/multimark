from xml.etree import ElementTree

from multimark import Node, NodeType, Options, markdown_to_xml, parse


# --- XML structure ---


def test_xml_declaration():
    """Output starts with XML declaration."""
    result = markdown_to_xml("Hello\n")
    assert result.startswith("<?xml version=\"1.0\"")


def test_doctype():
    result = markdown_to_xml("Hello\n")
    assert "<!DOCTYPE document SYSTEM \"CommonMark.dtd\">" in result


def test_document_root():
    result = markdown_to_xml("Hello\n")
    assert "<document" in result
    assert "xmlns=\"http://commonmark.org/xml/1.0\"" in result


def test_well_formed_tags():
    """All opened tags are closed."""
    result = markdown_to_xml("**bold** and *italic*\n")
    assert result.count("<paragraph") == result.count("</paragraph>")
    assert result.count("<strong") == result.count("</strong>")
    assert result.count("<emph") == result.count("</emph>")


# --- Options ---


def test_sourcepos():
    """SOURCEPOS adds sourcepos attributes."""
    result = markdown_to_xml("Hello\n", options=Options.SOURCEPOS)
    assert "sourcepos=\"" in result


def test_sourcepos_keyword():
    """sourcepos=True adds sourcepos attributes (keyword form)."""
    result = markdown_to_xml("Hello\n", sourcepos=True)
    assert 'sourcepos="1:1-1:5"' in result


def test_sourcepos_on_multiple_blocks():
    """sourcepos is present on each block-level element."""
    result = markdown_to_xml("# Title\n\nParagraph\n", sourcepos=True)
    assert result.count('sourcepos="') >= 3  # document, heading, paragraph


# --- Edge cases ---


def test_empty_input():
    result = markdown_to_xml("")
    assert "<?xml" in result
    assert "<document" in result


def test_unicode_in_xml():
    result = markdown_to_xml("你好\n")
    assert "你好" in result


def test_special_xml_chars_escaped():
    """Characters like & and < in text are escaped in XML output."""
    result = markdown_to_xml("a & b < c\n")
    assert "&amp;" in result
    assert "&lt;" in result


# --- Footnotes ---


def test_footnotes():
    """Footnote references and definitions are elements of their own, with their labels."""
    # (both used to be written as `<unknown>` elements, which isn't XML, with no labels)
    result = markdown_to_xml("a[^Note] b[^x]\n\n[^note]: The note.\n", footnotes=True)
    assert result.endswith(
        '<document xmlns="http://commonmark.org/xml/1.0">\n'
        "  <paragraph>\n"
        '    <text xml:space="preserve">a</text>\n'
        '    <footnote_reference label="note" />\n'
        '    <text xml:space="preserve"> b[^x]</text>\n'
        "  </paragraph>\n"
        '  <footnote_definition label="note">\n'
        "    <paragraph>\n"
        '      <text xml:space="preserve">The note.</text>\n'
        "    </paragraph>\n"
        "  </footnote_definition>\n"
        "</document>\n"
    )


def test_footnote_labels_escaped():
    result = markdown_to_xml('a[^<&">]\n\n[^<&">]: b\n', footnotes=True)
    assert result.count(' label="&lt;&amp;&quot;&gt;"') == 2


def test_new_footnote_reference():
    """A footnote reference with no definition is labeled with its own text."""
    para = parse("a\n").first_child
    reference = Node.new(NodeType.FOOTNOTE_REFERENCE)
    reference.literal = "note"
    para.append_child(reference)
    assert '<footnote_reference label="note" />' in para.render_xml()


def test_well_formed_with_every_node_type():
    """The output parses as XML, with an element named for each type of node."""
    text = (
        "# A *b* **c** `d` [e](f) ![g](h) <i>j</i> ~~k~~ $l$ https://m.org n[^1]\n"
        "o\\\n"
        "p\n"
        "pp\n"
        "\n"
        "> q\n"
        "\n"
        "- [ ] r\n"
        "\n"
        "```\ns\n```\n"
        "\n"
        "<div>t</div>\n"
        "\n"
        "---\n"
        "\n"
        "| u |\n|---|\n| v |\n"
        "\n"
        "[^1]: w\n"
    )
    extensions = ["table", "strikethrough", "autolink", "tasklist", "math"]
    result = markdown_to_xml(text, footnotes=True, extensions=extensions)
    names = {element.tag.split("}")[1] for element in ElementTree.fromstring(result).iter()}
    assert names == {
        "document", "heading", "paragraph", "text", "emph", "strong", "code", "link", "image",
        "html_inline", "strikethrough", "math", "footnote_reference", "linebreak", "softbreak",
        "block_quote", "list", "tasklist", "code_block", "html_block", "thematic_break", "table",
        "table_header", "table_row", "table_cell", "footnote_definition",
    }
