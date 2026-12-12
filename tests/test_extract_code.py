import dataclasses
from pathlib import Path

import pytest

from multimark import CodeBlock, NodeType, extract_code, markdown_to_html, parse

EXTENSIONS = ["table", "strikethrough", "autolink", "tasklist", "math"]

ROOT = Path(__file__).resolve().parent.parent
CORPUS = [ROOT / "README.md", *sorted((ROOT / "user_guide").glob("*.qmd"))]

REPLY = """\
Install it:

```bash
pip install multimark
```

Then render some Markdown:

```python
from multimark import markdown_to_html

print(markdown_to_html("**Hello**"))
```

Or, from the shell:

    multimark README.md
"""


def _codes(text, *args, **kwargs):
    return [block.code for block in extract_code(text, *args, **kwargs)]


# ---------------------------------------------------------------------------
# What's found
# ---------------------------------------------------------------------------


def test_finds_every_block():
    assert extract_code(REPLY) == [
        CodeBlock("pip install multimark\n", "bash", "bash", 3, 5, True, True),
        CodeBlock(
            'from multimark import markdown_to_html\n\nprint(markdown_to_html("**Hello**"))\n',
            "python",
            "python",
            9,
            13,
            True,
            True,
        ),
        CodeBlock("multimark README.md\n", "", "", 17, 17, False, True),
    ]


def test_no_code_blocks():
    assert extract_code("Some `inline code` and *text*.\n") == []
    assert extract_code("") == []


def test_code_in_containers_loses_its_markers():
    text = "> ```sh\n> make\n>\n> make test\n> ```\n\n1. Step:\n\n   ```py\n   x = 1\n     y\n   ```\n"
    assert _codes(text) == ["make\n\nmake test\n", "x = 1\n  y\n"]


def test_nested_containers():
    text = "- a\n\n  > - b\n  >\n  >   ~~~\n  >   deep\n  >   ~~~\n"
    assert extract_code(text) == [CodeBlock("deep\n", "", "", 5, 7, True, True)]


def test_longer_fence_holds_a_shorter_one():
    text = "````markdown\n```python\nx = 1\n```\n````\n"
    assert extract_code(text) == [
        CodeBlock("```python\nx = 1\n```\n", "markdown", "markdown", 1, 5, True, True)
    ]


def test_tilde_fence_holds_backticks():
    assert _codes("~~~\n```\nx\n```\n~~~\n") == ["```\nx\n```\n"]


def test_indented_code():
    text = "Para\n\n    a\n\n    b\n\n\nnext\n"
    assert extract_code(text) == [CodeBlock("a\n\nb\n", "", "", 3, 5, False, True)]


def test_footnotes():
    text = "a[^1]\n\n[^1]: Note:\n\n    ```py\n    fn()\n    ```\n\n```py\nlast()\n```\n"
    # (in source order, though cmark moves footnote definitions to the end)
    assert extract_code(text, footnotes=True) == [
        CodeBlock("fn()\n", "py", "py", 5, 7, True, True),
        CodeBlock("last()\n", "py", "py", 9, 11, True, True),
    ]
    # Without footnotes, the definition is a paragraph and its code is indented code
    assert [block.fenced for block in extract_code(text)] == [False, True]


def test_extensions():
    text = "| a |\n|---|\n    code\n"
    assert extract_code(text) == []
    assert _codes(text, extensions=["table"]) == ["code\n"]


def test_not_found_in_html_blocks():
    assert _codes("<div>\n\n```\nx\n```\n\n</div>\n") == ["x\n"]
    assert extract_code("<pre>\n```\nx\n```\n</pre>\n") == []


def test_line_endings():
    for text in ["```py\r\na\r\nb\r\n```\r\nafter\r\n", "```py\ra\rb\r```\rafter\r"]:
        assert extract_code(text) == [CodeBlock("a\nb\n", "py", "py", 1, 4, True, True)]


def test_same_blocks_as_renderer():
    for path in CORPUS:
        text = path.read_text(encoding="utf-8")
        tree = parse(text, extensions=EXTENSIONS, footnotes=True)
        nodes = [node for event, node in tree.walk() if node.type == NodeType.CODE_BLOCK]
        blocks = extract_code(text, extensions=EXTENSIONS, footnotes=True)
        assert [block.code for block in blocks] == [node.literal for node in nodes]
        assert [block.info for block in blocks] == [node.fence_info for node in nodes]
        assert [block.start_line for block in blocks] == [node.start_line for node in nodes]
        for block, node in zip(blocks, nodes):
            if block.fenced:
                assert block.closed and block.end_line == node.end_line, (path.name, block)


# ---------------------------------------------------------------------------
# Info strings and languages
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "info, lang",
    [
        ("python", "python"),
        ("Python", "Python"),
        ('py title="main.py"', "py"),
        ("", ""),
        # Quarto and R Markdown chunks, and Pandoc attributes
        ("{python}", "python"),
        ("{r, echo=FALSE}", "r"),
        ("{r echo=FALSE}", "r"),
        ("{ python }", "python"),
        ("{.python .numberLines}", "python"),
        ("{#listing .python}", "python"),
        ("{#listing}", ""),
        ("{=html}", ""),
        ("{}", ""),
    ],
)
def test_lang(info, lang):
    (block,) = extract_code(f"```{info}\nx\n```\n")
    assert (block.info, block.lang) == (info, lang)


def test_info_is_decoded():
    (block,) = extract_code("``` c&#43;&#43; \\{x}\nx\n```\n")
    assert (block.info, block.lang) == ("c++ {x}", "c++")


def test_lang_filter():
    text = "```python\na\n```\n\n```Python\nb\n```\n\n```py\nc\n```\n\n```\nd\n```\n\n    e\n"
    assert _codes(text) == ["a\n", "b\n", "c\n", "d\n", "e\n"]
    assert _codes(text, "python") == ["a\n", "b\n"]
    assert _codes(text, "PYTHON") == ["a\n", "b\n"]
    assert _codes(text, ["python", "py"]) == ["a\n", "b\n", "c\n"]
    assert _codes(text, ("py",)) == ["c\n"]
    assert _codes(text, "") == ["d\n", "e\n"]
    assert _codes(text, "rust") == []
    assert _codes(text, []) == []


def test_lang_filter_with_quarto_chunks():
    text = "```{python}\na\n```\n\n```{r}\nb\n```\n\n```python\nc\n```\n"
    assert _codes(text, "python") == ["a\n", "c\n"]


# ---------------------------------------------------------------------------
# Closed and unclosed blocks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("```py\nx = 1\n```\n", [(1, 3, True)]),
        ("```py\nx = 1\n```", [(1, 3, True)]),
        ("```\nx\n``````  \n", [(1, 3, True)]),
        ("```\n```\n", [(1, 2, True)]),
        ("> ```\n> x\n> ```\n", [(1, 3, True)]),
        ("- ```\n  x\n  ```\n", [(1, 3, True)]),
        # Cut off
        ("```py\nx = 1\n", [(1, 2, False)]),
        ("```py\nx = 1", [(1, 2, False)]),
        ("```py\nx = 1\n``", [(1, 3, False)]),
        ("````\nx\n```\n", [(1, 3, False)]),
        ("```\nx\n~~~\n", [(1, 3, False)]),
        ("```", [(1, 1, False)]),
        ("```py\nx = 1\n\n\n", [(1, 4, False)]),
        # (a closing fence can't be indented four spaces)
        ("```\n    ```\n", [(1, 2, False)]),
        # Ended by the block quote or list item that holds it
        ("> ```\n> x\nafter\n", [(1, 2, False)]),
        ("> ```\n> x\n\nafter\n", [(1, 2, False)]),
        ("> ```\n> x\n```\n", [(1, 2, False), (3, 3, False)]),
        ("- ```\n  x\n```\n", [(1, 2, False), (3, 3, False)]),
        ("- ```\n  x\n- ```\n", [(1, 2, False), (3, 3, False)]),
        # An indented block has no fence to close
        ("    x\n", [(1, 1, True)]),
    ],
)
def test_closed(text, expected):
    assert [(b.start_line, b.end_line, b.closed) for b in extract_code(text)] == expected


def test_unclosed_block_has_the_code_so_far():
    (block,) = extract_code("Here's the script:\n\n```python\nimport sys\nprint(sys.ar")
    assert block == CodeBlock("import sys\nprint(sys.ar\n", "python", "python", 3, 5, True, False)


def _line_prefixes(path, step):
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    for k in range(0, len(lines) + 1, step):
        yield k, "".join(lines[:k])


@pytest.mark.parametrize("path", CORPUS, ids=lambda p: p.name)
def test_blocks_of_partial_documents(path):
    # Cut off after any line, a fenced block is closed once its closing fence has
    # arrived, and its code is the code so far until then
    full = {
        block.start_line: block
        for block in extract_code(path.read_text(encoding="utf-8"), extensions=EXTENSIONS)
        if block.fenced
    }
    for k, text in _line_prefixes(path, 3):
        for block in extract_code(text, extensions=EXTENSIONS):
            if not block.fenced:
                continue
            final = full[block.start_line]
            if block.closed:
                assert block == final, (k, block)
            else:
                assert final.end_line > k or not final.closed, (k, block)
                assert final.code.startswith(block.code), (k, block)
                assert block.end_line <= k


# ---------------------------------------------------------------------------
# CodeBlock
# ---------------------------------------------------------------------------


def test_code_block_is_frozen():
    (block,) = extract_code("```\nx\n```\n")
    with pytest.raises(dataclasses.FrozenInstanceError):
        block.code = "y"


def test_matches_rendered_code():
    html = markdown_to_html(REPLY)
    for block in extract_code(REPLY):
        assert block.code.replace('"', "&quot;") in html


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, b"```\nx\n```\n", 42])
def test_non_str_raises(value):
    with pytest.raises(TypeError):
        extract_code(value)


@pytest.mark.parametrize("lang", [1, [b"py"], ["py", None]])
def test_non_str_lang_raises(lang):
    with pytest.raises(TypeError, match="lang"):
        extract_code("```py\nx\n```\n", lang)


def test_unknown_extension_raises():
    with pytest.raises(ValueError):
        extract_code("x", extensions=["nope"])
