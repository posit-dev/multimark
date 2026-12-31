"""Splitting Markdown into chunks along its structure, as for retrieval-augmented generation (RAG).

The text is parsed with cmark-gfm, and each heading starts a new section. A section that's
too long is cut between its blocks, and a list or block quote that's too long is cut between
the blocks inside it, so a paragraph, code block, or table is never cut in two. Each chunk is
a slice of the text that knows the headings it's under and where it came from.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Sequence

from multimark._binding import ffi, lib
from multimark._node import parse

# Line endings, as cmark reads them
_LINE_END = re.compile(r"\r\n|\r|\n")

# A line that's blank once its container markers (quotes and indentation) are gone
_BLANK_LINE = re.compile(r"[ \t>]*")

# The lines that open and close YAML front matter
_FRONT_MATTER_OPEN = re.compile(r"\ufeff?---[ \t]*")
_FRONT_MATTER_CLOSE = re.compile(r"(?:---|\.\.\.)[ \t]*")

# Pandoc attributes at the end of a heading, as in `## Setup {#setup .unnumbered}`
_ATTRIBUTE = r"""(?:[#.][^\s{}]+|-|[^\s{}=#.]+=(?:"[^"]*"|[^\s{}"]*))"""
_ATTRIBUTES = re.compile(rf"[ \t]*\{{[ \t]*{_ATTRIBUTE}(?:[ \t]+{_ATTRIBUTE})*[ \t]*\}}$")

# The blocks that hold other blocks, which a chunk can start or end inside of
_CONTAINERS = frozenset(
    [
        lib.CMARK_NODE_BLOCK_QUOTE,
        lib.CMARK_NODE_LIST,
        lib.CMARK_NODE_ITEM,
        lib.CMARK_NODE_FOOTNOTE_DEFINITION,
    ]
)


@dataclass(frozen=True)
class Chunk:
    """A piece of a Markdown document, as `chunk_markdown()` cuts it.

    Attributes
    ----------
    text : str
        The Markdown source of the chunk, as it is in the document: its lines, from the
        start of the first to the end of the last (without its line ending). A chunk that
        starts partway into a list item or block quote keeps the indentation and `>`
        markers of its lines.

    headings : tuple[str, ...]
        The text of the headings that the chunk is under, from the outermost one in. It's
        `()` for a chunk that comes before the first heading.

    start_line : int
        The line (1-based) that the chunk starts on.

    end_line : int
        The line that the chunk ends on.

    start : int
        The index in the document that `text` starts at, so that `document[start:end]` is
        `text`.

    end : int
        The index in the document that `text` ends at.
    """

    text: str
    headings: tuple[str, ...]
    start_line: int
    end_line: int
    start: int
    end: int


def chunk_markdown(
    text: str,
    max_length: int | None = None,
    *,
    length: Callable[[str], int] = len,
    extensions: Sequence[str] = (),
    footnotes: bool = False,
) -> list[Chunk]:
    """Split a Markdown document into chunks along its headings and blocks.

    A document split up for retrieval-augmented generation (RAG) works best when each chunk
    is about one thing and holds whole paragraphs, lists, and code blocks. Splitting it
    every so many characters doesn't do that, and neither does splitting it line by line,
    which can't tell a `#` comment in a code block from a heading. `chunk_markdown()`
    parses the document and cuts it at its headings, so that each chunk is under one
    heading, and it records the headings that each chunk is under.

    With `max_length=`, a section that's longer is cut between its blocks, with as many in
    each chunk as will fit. A list or block quote that's too long on its own is cut between
    the blocks inside it (its items, say). A paragraph, code block, table, or HTML block is
    never cut, so one that's longer than `max_length` gets a chunk to itself.

    The headings themselves aren't in the chunks' text, since each chunk's `headings` has
    them. YAML front matter at the top of the document (the `---` block that Quarto, Jekyll,
    and Hugo read) is left out, and so are thematic breaks at the start or end of a chunk.

    Parameters
    ----------
    text : str
        The Markdown text.

    max_length : int | None
        The longest that a chunk can be, as measured by `length`. A chunk is longer only
        when it's a block that can't be cut and is longer on its own. By default, this is
        `None`, which makes each section one chunk, however long.

    length : Callable[[str], int]
        The function that measures a chunk's text. By default, this is `len`, which counts
        characters. To count tokens, pass a function that counts them with your model's
        tokenizer, as in `lambda text: len(encoding.encode(text))` with tiktoken.

    extensions : Sequence[str]
        The extensions to parse the text with (see `markdown_to_html()`). By default, this
        is `()`.

    footnotes : bool
        Whether to parse footnotes. By default, this is `False`.

    Returns
    -------
    list[Chunk]
        The chunks, in the order they appear in the text.

    Raises
    ------
    TypeError
        If `text` isn't a `str`, if `max_length` isn't an `int` or `None`, if `length`
        isn't callable, or if `extensions=` isn't a sequence of extension names (a single
        string, say).
    ValueError
        If `max_length` is less than 1, or if `extensions=` names an extension that
        multimark doesn't have.

    Examples
    --------
    Each heading starts a chunk, and the chunk records the headings it's under:

    ```{python}
    from multimark import chunk_markdown

    doc = '''\\
    # Widgets

    Widgets come in two sizes.

    ## Installing

    Install them with pip.

    ## Using

    Make a widget, then turn it on.

    It stays on until you turn it off.
    '''

    for chunk in chunk_markdown(doc):
        print(chunk.headings, repr(chunk.text))
    ```

    With `max_length=`, a section that's too long is cut between its blocks:

    ```{python}
    for chunk in chunk_markdown(doc, max_length=40):
        print(chunk.headings, repr(chunk.text))
    ```

    Each chunk also knows where it came from, by line and by index:

    ```{python}
    chunk = chunk_markdown(doc)[1]
    chunk.start_line, chunk.end_line, doc[chunk.start : chunk.end] == chunk.text
    ```
    """
    if not isinstance(text, str):
        raise TypeError(f"Expected str, got {type(text).__name__}")
    if max_length is not None:
        if isinstance(max_length, bool) or not isinstance(max_length, int):
            raise TypeError(f"`max_length` must be an int or None, got {type(max_length).__name__}")
        if max_length < 1:
            raise ValueError(f"`max_length` must be at least 1, got {max_length}")
    if not callable(length):
        raise TypeError("`length` must be callable")

    # Line n (1-based) is `text[starts[n - 1] : ends[n - 1]]`, without its line ending
    starts = [0]
    ends = []
    for match in _LINE_END.finditer(text):
        ends.append(match.start())
        starts.append(match.end())
    ends.append(len(text))
    lines = [text[start:end] for start, end in zip(starts, ends)]
    if text.startswith("\ufeff"):
        # (cmark skips a byte order mark)
        starts[0] = 1

    # Front matter is parsed as blank lines, so that the lines after it keep their numbers
    source = text
    n_front = _front_matter(lines)
    if n_front:
        source = "\n" * n_front + (text[starts[n_front] :] if n_front < len(lines) else "")

    doc = parse(source, extensions=extensions, footnotes=footnotes)

    def too_long(start_line: int, end_line: int) -> bool:
        size = length(text[starts[start_line - 1] : ends[end_line - 1]])
        return max_length is not None and size > max_length

    chunks: list[Chunk] = []
    headings: list[tuple[int, str]] = []
    section: list[tuple] = []

    def add_section() -> None:
        if max_length is None:
            units = [(start, end, _is_empty(node)) for node, start, end in section]
        else:
            units = _units(section, lines, too_long)
        names = tuple(name for _, name in headings)
        group: list[tuple[int, int, bool]] = []
        for unit in units:
            if group and max_length is not None and too_long(group[0][0], unit[1]):
                add_chunk(group, names)
                group = []
            group.append(unit)
        add_chunk(group, names)

    def add_chunk(group: list[tuple[int, int, bool]], names: tuple[str, ...]) -> None:
        # (a thematic break or empty block at either end of a chunk is left out)
        first = 0
        last = len(group) - 1
        while first <= last and group[first][2]:
            first += 1
        while last >= first and group[last][2]:
            last -= 1
        if first > last:
            return
        start_line = group[first][0]
        end_line = group[last][1]
        start = starts[start_line - 1]
        end = ends[end_line - 1]
        chunks.append(Chunk(text[start:end], names, start_line, end_line, start, end))

    for block in _blocks(doc._ptr, len(lines), lines):
        node = block[0]
        if lib.cmark_node_get_type(node) != lib.CMARK_NODE_HEADING:
            section.append(block)
            continue
        add_section()
        section = []
        level = lib.cmark_node_get_heading_level(node)
        while headings and headings[-1][0] >= level:
            headings.pop()
        headings.append((level, _heading_text(node)))
    add_section()

    return chunks


def _front_matter(lines: list[str]) -> int:
    """The number of lines of YAML front matter at the top of a document (0 if none).

    As in Pandoc, the opening `---` can't be followed by a blank line (so that a thematic
    break at the top isn't taken for it), and the front matter ends at a `---` or `...` line.
    """
    if len(lines) < 2 or not _FRONT_MATTER_OPEN.fullmatch(lines[0]) or not lines[1].strip():
        return 0
    for i in range(1, len(lines)):
        if _FRONT_MATTER_CLOSE.fullmatch(lines[i]):
            return i + 1
    return 0


def _blocks(parent, parent_end: int, lines: list[str]) -> list[tuple]:
    """The blocks in a container, in order, as `(node, start line, end line)`."""
    nodes = []
    child = lib.cmark_node_first_child(parent)
    while child != ffi.NULL:
        # (when a table interrupts a paragraph, the paragraph's lines before it have no
        # position, and the table's lines take them in, so they go with the table)
        if lib.cmark_node_get_start_line(child):
            nodes.append(child)
        child = lib.cmark_node_next(child)
    # (cmark moves footnote definitions to the end of the document)
    nodes.sort(key=lib.cmark_node_get_start_line)

    blocks = []
    for i, node in enumerate(nodes):
        start = lib.cmark_node_get_start_line(node)
        if lib.cmark_node_get_type(node) == lib.CMARK_NODE_HTML_BLOCK:
            # (cmark's end line for an HTML block that an end condition closed, like `-->`,
            # is the line before it, so its lines are counted instead)
            end = start + _line_count(node) - 1
        else:
            # cmark's end line can take in the blank lines after a block, the line after
            # a setext heading's underline, and the line after a code block that its
            # container ended
            end = lib.cmark_node_get_end_line(node)
        end = min(end, parent_end)
        if i + 1 < len(nodes):
            end = min(end, lib.cmark_node_get_start_line(nodes[i + 1]) - 1)
        while end > start and _BLANK_LINE.fullmatch(lines[end - 1]):
            end -= 1
        blocks.append((node, start, max(end, start)))
    return blocks


def _line_count(node) -> int:
    """The number of lines in an HTML block."""
    ptr = lib.cmark_node_get_literal(node)
    literal = b"" if ptr == ffi.NULL else ffi.string(ptr)
    return max(literal.count(b"\n") + (not literal.endswith(b"\n")), 1)


def _is_empty(node) -> bool:
    """Whether a block has no content: a thematic break, or a container with no blocks."""
    kind = lib.cmark_node_get_type(node)
    return kind == lib.CMARK_NODE_THEMATIC_BREAK or (
        kind in _CONTAINERS and lib.cmark_node_first_child(node) == ffi.NULL
    )


def _units(blocks: list[tuple], lines: list[str], too_long: Callable[[int, int], bool]):
    """The blocks to put in chunks, as `(start line, end line, has no content)`.

    Each container that's too long is opened up into the blocks in it.
    """
    for node, start, end in blocks:
        if (
            lib.cmark_node_get_type(node) in _CONTAINERS
            and lib.cmark_node_first_child(node) != ffi.NULL
            and too_long(start, end)
        ):
            children = _blocks(node, end, lines)
            # (its first block takes in any lines before it, like a list item's marker)
            children[0] = (children[0][0], start, children[0][2])
            yield from _units(children, lines, too_long)
        else:
            yield start, end, _is_empty(node)


def _heading_text(node) -> str:
    """A heading's text, as plain text on one line."""
    ptr = lib.cmark_render_plaintext(node, 0, 0)
    if ptr == ffi.NULL:
        raise MemoryError("Failed to render")
    try:
        rendered = ffi.string(ptr).decode("utf-8", errors="replace")
    finally:
        lib.free(ptr)
    name = " ".join(rendered.split())
    last = lib.cmark_node_last_child(node)
    if last != ffi.NULL and lib.cmark_node_get_type(last) == lib.CMARK_NODE_TEXT:
        literal = lib.cmark_node_get_literal(last)
        if literal != ffi.NULL and _ATTRIBUTES.search(ffi.string(literal).decode("utf-8")):
            name = _ATTRIBUTES.sub("", name)
    return name
