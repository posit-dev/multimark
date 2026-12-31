"""Getting the code blocks out of Markdown, such as the code in an LLM's reply.

The code blocks are found by parsing the text with cmark-gfm, so they're the ones that a
renderer would show: blocks inside block quotes, list items, and footnotes count, a longer
fence can hold a shorter one, and `~~~` fences and indented code count like any other.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Sequence

from multimark._binding import ffi, lib
from multimark._node import parse

# Line endings, as cmark reads them
_LINE_END = re.compile(r"\r\n|\r|\n")


@dataclass(frozen=True)
class CodeBlock:
    """A code block in a Markdown document, as `extract_code()` finds it.

    Attributes
    ----------
    code : str
        The code, without its fences or the indentation and block quote markers around
        it. It ends in a newline (unless it's empty).

    lang : str
        The language that the info string names (its first word), or `""` if it doesn't
        name one. A first word in braces is read the way Quarto, R Markdown, and Pandoc
        read it, so the language of `{python}`, `{r, echo=FALSE}`, and
        `{.python .numberLines}` is the first name in them.

    info : str
        The whole info string after the opening fence, or `""` for an indented code
        block.

    start_line : int
        The line (1-based) that the block starts on: its opening fence, or the first
        line of an indented block.

    end_line : int
        The line that the block ends on: its closing fence, or its last line of code.

    fenced : bool
        Whether it's a fenced code block (rather than an indented one).

    closed : bool
        Whether the block's closing fence was found. A fenced block that isn't closed runs
        to the end of the document (or of the block quote or list item that holds it), as
        the last block of a reply that was cut off does. It's always `True` for an
        indented code block.
    """

    code: str
    lang: str
    info: str
    start_line: int
    end_line: int
    fenced: bool
    closed: bool


def extract_code(
    text: str,
    lang: str | Sequence[str] | None = None,
    *,
    extensions: Sequence[str] = (),
    footnotes: bool = False,
) -> list[CodeBlock]:
    """Get the code blocks out of a Markdown document.

    Finds the code blocks the way a renderer does, by parsing the text, so it gets right
    what a regular expression tends to get wrong: a code block in a block quote or list
    item (its code comes back without the `>` markers and indentation), a fence of four
    backticks holding one of three, `~~~` fences, and indented code blocks. That makes it
    a dependable way to take the code out of an LLM's reply.

    Parameters
    ----------
    text : str
        The Markdown text.

    lang : str | Sequence[str] | None
        Only get the blocks in this language, or in any of these languages. Languages
        are compared without regard to case, so `"python"` also gets the blocks marked
        `Python`. Pass more than one name to take in other names for a language, as in
        `["python", "py"]`. An empty string gets the blocks that don't name a language
        (indented blocks among them). By default, this is `None`, which gets every
        block.

    extensions : Sequence[str]
        The extensions to parse the text with (see `markdown_to_html()`). By default, this
        is `()`.

    footnotes : bool
        Whether to parse footnotes, so that code blocks in footnote definitions are found.
        By default, this is `False`.

    Returns
    -------
    list[CodeBlock]
        The code blocks, in the order they appear in the text.

    Raises
    ------
    TypeError
        If `text` isn't a `str`, if `lang` isn't a `str` or a sequence of them, or if
        `extensions=` isn't a sequence of extension names (a single string, say).
    ValueError
        If `extensions=` names an extension that multimark doesn't have.

    Examples
    --------
    Get the code out of an LLM's reply:

    ````{python}
    from multimark import extract_code

    reply = '''\\
    Install the package:

    ```bash
    pip install multimark
    ```

    Then render some Markdown:

    ```python
    from multimark import markdown_to_html

    print(markdown_to_html("**Hello**"))
    ```
    '''

    for block in extract_code(reply):
        print(block.lang, block.start_line, block.end_line)
    ````

    Get only the Python:

    ```{python}
    print(extract_code(reply, lang="python")[0].code)
    ```

    Code blocks in lists and block quotes come back without their indentation and `>`
    markers:

    ```{python}
    extract_code("1. Run this:\\n\\n   > ```sh\\n   > make test\\n   > ```\\n")
    ```

    A reply that was cut off ends in a block that isn't closed:

    ```{python}
    extract_code("Here's the script:\\n\\n```python\\nimport sys\\nprint(sys.ar")[0].closed
    ```
    """
    if not isinstance(text, str):
        raise TypeError(f"Expected str, got {type(text).__name__}")
    if lang is None:
        langs = None
    else:
        try:
            names: list[Any] = [lang] if isinstance(lang, str) else list(lang)
        except TypeError:
            names = [lang]
        if not all(isinstance(name, str) for name in names):
            raise TypeError("`lang` must be a str or a sequence of str")
        langs = {name.lower() for name in names}

    doc = parse(text, extensions=extensions, footnotes=footnotes)

    # The code blocks, and the lines that any node starts on
    nodes = []
    starts = set()
    it = lib.cmark_iter_new(doc._ptr)
    if it == ffi.NULL:
        raise MemoryError("Failed to create iterator")
    try:
        while True:
            ev = lib.cmark_iter_next(it)
            if ev == lib.CMARK_EVENT_DONE:
                break
            if ev == lib.CMARK_EVENT_ENTER:
                cur = lib.cmark_iter_get_node(it)
                starts.add(lib.cmark_node_get_start_line(cur))
                if lib.cmark_node_get_type(cur) == lib.CMARK_NODE_CODE_BLOCK:
                    nodes.append(cur)
    finally:
        lib.cmark_iter_free(it)

    lines = None
    blocks = []
    length = ffi.new("int *")
    offset = ffi.new("int *")
    char = ffi.new("char *")
    for node in nodes:
        info = _string(lib.cmark_node_get_fence_info(node))
        language = _language(info)
        if langs is not None and language.lower() not in langs:
            continue
        code = _string(lib.cmark_node_get_literal(node))
        start = lib.cmark_node_get_start_line(node)
        n_lines = code.count("\n")
        fenced = bool(lib.cmark_node_get_fenced(node, length, offset, char))
        if fenced:
            # (cmark's end line for a block that isn't closed can be the line after it,
            # so the closing fence is looked for on the line after the code)
            if lines is None:
                lines = _LINE_END.split(text)
            closing = start + n_lines + 1
            closed = (
                closing <= len(lines)
                and closing not in starts
                and _is_closing_fence(lines[closing - 1], char[0].decode("ascii"), length[0])
            )
            end = closing if closed else start + n_lines
        else:
            closed = True
            end = start + n_lines - 1
        blocks.append(CodeBlock(code, language, info, start, end, fenced, closed))

    # (cmark moves footnote definitions to the end of the document)
    blocks.sort(key=lambda block: block.start_line)
    return blocks


def _string(ptr) -> str:
    return "" if ptr == ffi.NULL else ffi.string(ptr).decode("utf-8")


def _language(info: str) -> str:
    """The language that a code block's info string names."""
    if not info.startswith("{"):
        words = info.split(None, 1)
        return words[0] if words else ""
    # Quarto and R Markdown chunks (`{python}`, `{r, echo=FALSE}`) and Pandoc
    # attributes (`{.python .numberLines}`, `{#id .python}`)
    words = [word for word in re.split(r"[\s,]+", info[1:].split("}", 1)[0]) if word]
    classes = [word[1:] for word in words if word.startswith(".") and len(word) > 1]
    if classes:
        return classes[0]
    if words and not words[0].startswith(("#", "=")) and "=" not in words[0]:
        return words[0]
    return ""


def _is_closing_fence(line: str, char: str, length: int) -> bool:
    """Whether a line (with its container markers) is a fence that closes a code block."""
    # (without the container markers, quotes and indentation, at its start)
    body = line.lstrip(" \t>").rstrip(" \t")
    return len(body) >= length and body == char * len(body)
