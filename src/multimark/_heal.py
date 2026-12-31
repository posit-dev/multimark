"""Healing Markdown that's still being written, such as an LLM's reply as it streams in.

A cut-off document renders badly: `**bold` shows its asterisks until the closing pair
arrives, a half-typed fence turns the rest of the reply into code, and `[link](http`
shows as text. `heal()` adds what's missing at the end (or holds back what can't be
shown yet) so that each partial render looks like the finished one will.

It parses the text with cmark-gfm to find the block being written (the last one),
then reruns the parts of cmark's inline parser that decide how that block ends: code
spans, TeX math, links and images, and the emphasis delimiter algorithm.
"""

from __future__ import annotations

import re
import string
import unicodedata
from typing import Sequence

from multimark._cmark import _check_extensions
from multimark._node import Node, NodeType, parse

# Blocks that hold other blocks: the block being written is found by going down
# through these to their last child.
_CONTAINERS = frozenset(
    [
        NodeType.DOCUMENT,
        NodeType.BLOCK_QUOTE,
        NodeType.LIST,
        NodeType.ITEM,
        NodeType.FOOTNOTE_DEFINITION,
    ]
)

# A last line with nothing on it yet but the markers that start a block (a quote, a
# list item, a heading, a setext underline). On its own, a line like that shows as an
# empty block, or turns the paragraph above it into a heading.
_BARE_LINE = re.compile(
    r"(?:[ \t]*(?:>|[-+*](?=[ \t]|$)|\d{1,9}[.)](?=[ \t]|$)|\d{1,9}$))*[ \t]*(?:#{1,6}|=+|-+)?[ \t]*"
)

# The container markers (quotes and indentation) at the start of a continuation line
_LINE_PREFIX = re.compile(r"[ \t>]*")

_FENCE = re.compile(r"`{3,}|~{3,}")

# A table's delimiter row, finished or as it's being written
_DELIMITER_ROW = re.compile(r"\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?")
_PARTIAL_DELIMITER_ROW = re.compile(r"[|:-][|: \t-]*")

# A task list item's checkbox, before its text
_CHECKBOX = re.compile(r"\[[ xX]?\]?[ \t]*")

# The characters that the inline scan stops at
_SPECIAL = re.compile(r"[\\`$<!\[\]*_~]")

_ASCII_PUNCTUATION = frozenset(string.punctuation)

# Autolinks and raw HTML, which are taken whole (CommonMark 0.29, sections 6.5 and 6.6)
_ATTRIBUTE = r"""(?:\s+[A-Za-z_:][A-Za-z0-9_.:-]*(?:\s*=\s*(?:[^\s"'=<>`]+|'[^']*'|"[^"]*"))?)"""
_ANGLE = re.compile(
    r"<(?:"
    r"[A-Za-z][A-Za-z0-9.+-]{1,31}:[^\x00-\x20<>]*"
    r"|[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*"
    rf"|[A-Za-z][A-Za-z0-9-]*{_ATTRIBUTE}*\s*/?"
    r"|/[A-Za-z][A-Za-z0-9-]*\s*"
    r"|!--(?!>|->)(?:[^-]|-(?!-))*--"
    r"|\?.*?\?"
    r"|![A-Z]+\s[^>]*"
    r"|!\[CDATA\[.*?\]\]"
    r")>",
    re.DOTALL,
)

# What `_link_tail()` returns for a link destination or title that runs to the end
_UNFINISHED = -2


def heal(text: str, *, extensions: Sequence[str] = (), footnotes: bool = False) -> str:
    """Close the Markdown left open at the end of a partial document.

    When Markdown arrives a piece at a time (an LLM's reply streaming in, say), each
    render of the text so far shows its unfinished end as it stands: `**bold` keeps its
    asterisks until the closing pair arrives, an opening code fence turns everything
    after it into code, and `[a link](https://exa` is plain text. `heal()` returns the
    text with that end finished off, so that a render of it looks the way the complete
    document will.

    Only the block being written (the last one) is changed, and only at its end:

    - emphasis, strong emphasis, and `~~strikethrough~~` get their closing delimiters,
      as do inline code and `$$` display math;
    - a link whose destination is still arriving is closed with an empty one, the
      brackets of what may yet be a link are hidden, and an image or footnote
      reference is held back until it's complete;
    - a table's header row gets a delimiter row, so the table shows from its first line;
    - a last line holding only block markers (`-`, `>`, `#`, `1.`) is held back, so it
      doesn't flash up as an empty bullet or turn the line above into a heading;
    - a partly typed closing fence is dropped, so it doesn't show in the code block.

    Text that's already complete comes back unchanged, and so does any text that ends
    in a blank line. Healing is only for the renders made while the text is still
    arriving: render the finished document as it is, since anything left open at the
    end of it is meant to be shown as text.

    Parameters
    ----------
    text : str
        The Markdown received so far.

    extensions : Sequence[str]
        The extensions that the text will be rendered with (see `markdown_to_html()`).
        They decide what's healed: `"strikethrough"` for `~~`, `"math"` for `$$`, and
        `"table"` for tables, and the parse uses them all to find the block being
        written. By default, this is `()`.

    footnotes : bool
        Whether the text will be rendered with footnotes. By default, this is `False`.

    Returns
    -------
    str
        The text with its unfinished end closed.

    Raises
    ------
    TypeError
        If `text` isn't a `str`, or if `extensions=` isn't a sequence of extension names (a
        single string, say).
    ValueError
        If `extensions=` names an extension that multimark doesn't have.

    Examples
    --------
    Close the emphasis and inline code that a partial reply leaves open:

    ```{python}
    from multimark import heal

    heal("Here's **the plan: run `pip ins")
    ```

    A link that's still arriving gets an empty destination until it's complete:

    ```{python}
    heal("See [the docs](https://posit-dev.gith")
    ```

    A table shows from its header row:

    ```{python}
    heal("| Name | Score |\\n|--", extensions=["table"])
    ```

    The renderers heal the text first when given `partial=True`:

    ```{python}
    from multimark import markdown_to_html

    markdown_to_html("Streaming *works", partial=True)
    ```
    """
    if not isinstance(text, str):
        raise TypeError(f"Expected str, got {type(text).__name__}")
    extensions = _check_extensions(extensions)

    while True:
        healed = _heal(text, extensions, footnotes)
        # (dropping an unfinished end can leave a line that's now bare, as `- **` is)
        if healed == text or not _ends_bare(healed):
            return healed
        text = healed


def _ends_bare(text: str) -> bool:
    """Whether the text ends in a line with nothing on it but block markers."""
    line_start = text.rfind("\n") + 1
    return line_start < len(text) and _BARE_LINE.fullmatch(text, line_start) is not None


def _heal(text: str, extensions: Sequence[str], footnotes: bool) -> str:
    while True:
        if not text:
            return text
        block = _last_block(parse(text, extensions=extensions, footnotes=footnotes), footnotes)
        kind = block.type
        if kind == NodeType.CODE_BLOCK:
            return _close_fence(text, block)
        if kind == NodeType.HTML_BLOCK:
            return text
        if not _ends_bare(text):
            break
        text = text[: text.rfind("\n") + 1]

    lines = text.split("\n")
    complete = text.endswith("\n")
    n_lines = len(lines) - complete
    open_block = block.end_line == n_lines
    inlines = {
        "math": "math" in extensions,
        "strikethrough": "strikethrough" in extensions,
        "footnotes": footnotes,
    }

    if block.type_string == "table":
        if complete or not open_block:
            return text
        line_start = len(text) - len(lines[-1])
        healed = _close_inlines(text, _cell_start(text, line_start), **inlines)
        # (a row with nothing in it yet is held back)
        if not healed[_prefix_end(healed, line_start) :].strip("| \t"):
            return healed[:line_start]
        return healed

    if kind == NodeType.HEADING:
        if complete or not open_block:
            return text
        return _close_inlines(text, _offset(lines, block.start_line, block.start_column), **inlines)

    if kind != NodeType.PARAGRAPH or not open_block:
        return text

    start = _offset(lines, block.start_line, block.start_column)
    if "table" in extensions:
        table = _start_table(text, lines, block, start, inlines)
        if table is not None:
            return table

    parent = block.parent
    if (
        "tasklist" in extensions
        and parent is not None
        and parent.type == NodeType.ITEM
        and _CHECKBOX.fullmatch(text, start)
    ):
        return text[:start]
    return _close_inlines(text, start, **inlines)


def _last_block(doc: Node, footnotes: bool) -> Node:
    """The block at the end of the document: its last leaf block, or an empty container."""
    node = doc
    while node.type in _CONTAINERS:
        if node is doc and footnotes:
            # (cmark moves footnote definitions to the end of the document)
            children = list(node.children)
            child = max(children, key=lambda c: c.start_line) if children else None
        else:
            child = node.last_child
        if child is None:
            break
        node = child
    return node


def _offset(lines: list[str], line: int, column: int) -> int:
    """The index in the text of a 1-based line and (byte) column from cmark."""
    offset = sum(len(text) + 1 for text in lines[: line - 1])
    return offset + _char_index(lines[line - 1], column)


def _char_index(line: str, column: int) -> int:
    """The index in `line` of a 1-based byte column."""
    if line.isascii():
        return column - 1
    return len(line.encode("utf-8")[: column - 1].decode("utf-8", "ignore"))


def _prefix_end(line: str, pos: int = 0) -> int:
    """The index in `line` where the container markers starting at `pos` end."""
    match = _LINE_PREFIX.match(line, pos)
    assert match is not None  # (it matches an empty prefix, too)
    return match.end()


def _close_fence(text: str, block: Node) -> str:
    """A fenced code block, with a partly typed closing fence dropped."""
    if text.endswith("\n"):
        return text
    lines = text.split("\n")
    opening = lines[block.start_line - 1]
    fence = _FENCE.match(opening, _char_index(opening, block.start_column))
    last = lines[-1]
    body = last[_prefix_end(last) :]
    if (
        fence is not None
        and block.start_line < len(lines)
        and body
        and body.strip(fence.group()[0]) == ""
        and len(body) < len(fence.group())
    ):
        return text[: len(text) - len(last)]
    return text


def _pipes(row: str) -> list[int]:
    """The indices of the unescaped pipes in a table row."""
    pipes = []
    i = 0
    while i < len(row):
        if row[i] == "\\":
            i += 2
            continue
        if row[i] == "|":
            pipes.append(i)
        i += 1
    return pipes


def _cell_count(row: str) -> int:
    """The number of cells in a table row (0 if it has no content yet)."""
    row = row.strip(" \t")
    if row.strip("| \t") == "":
        return 0
    pipes = _pipes(row)
    count = len(pipes) + 1
    if pipes and pipes[0] == 0:
        count -= 1
    if pipes and pipes[-1] == len(row) - 1:
        count -= 1
    return count


def _cell_start(text: str, line_start: int) -> int:
    """The start of the last cell on the last line of a table."""
    pipes = _pipes(text[line_start:])
    if pipes:
        return line_start + pipes[-1] + 1
    return _prefix_end(text, line_start)


def _start_table(text: str, lines: list[str], block: Node, start: int, inlines: dict) -> str | None:
    """A paragraph that's becoming a table, with the table's delimiter row filled in.

    That's a header row (a line starting with `|`) with no delimiter row after it yet,
    or with one that's still being written. Returns `None` for any other paragraph.
    """
    complete = text.endswith("\n")
    first = block.start_line - 1
    last = len(lines) - 1 - complete
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)

    def body_start(k: int) -> int:
        if k == first:
            return start
        return offsets[k] + _prefix_end(lines[k])

    def body(k: int) -> str:
        return text[body_start(k) : offsets[k] + len(lines[k])]

    # A delimiter row being written under the header row
    if not complete and last > first:
        header = body(last - 1)
        row = body(last)
        k = _cell_count(header)
        if (
            _PARTIAL_DELIMITER_ROW.fullmatch(row)
            and k > 0
            and _pipes(header)
            and not _DELIMITER_ROW.fullmatch(header.strip())
            and _cell_count(row) <= k
        ):
            return text[: body_start(last)] + "|" + "---|" * k

    # A header row with no delimiter row yet
    row = body(last)
    if not row.lstrip(" \t").startswith("|") or _DELIMITER_ROW.fullmatch(row.strip()):
        return None
    if last > first and body(last - 1).lstrip(" \t").startswith("|"):
        return None
    if last == first:
        prefix = "".join(c if c in ">\t" else " " for c in text[offsets[last] : start])
    else:
        prefix = lines[last][: _prefix_end(lines[last])]

    if complete:
        k = _cell_count(row)
        return text + prefix + "|" + "---|" * k if k else text

    healed = _close_inlines(text, _cell_start(text, offsets[last]), **inlines)
    k = _cell_count(healed[body_start(last) :])
    if not k:
        return text[: offsets[last]]
    return healed + "\n" + prefix + "|" + "---|" * k


# -- Inline content ---------------------------------------------------------------


def _is_punct(c: str) -> bool:
    return c in _ASCII_PUNCTUATION or (not c.isascii() and unicodedata.category(c)[0] == "P")


def _run_end(text: str, i: int, char: str) -> int:
    """The index just past the run of `char` that starts at `i`."""
    j = i + 1
    while j < len(text) and text[j] == char:
        j += 1
    return j


class _Delim:
    """A run of `*`, `_`, or `~` that can open or close emphasis (cmark's `delimiter`)."""

    __slots__ = ("char", "pos", "length", "count", "can_open", "can_close", "word_start", "matched")

    def __init__(self, char, pos, length, can_open, can_close, word_start):
        self.char = char
        self.pos = pos
        self.length = length
        # What's left of the run as it's used up closing emphasis
        self.count = length
        self.can_open = can_open
        self.can_close = can_close
        # Opens at the start of a word (so not like the `*` in `2*3`)
        self.word_start = word_start
        # The openers this run closed
        self.matched = []

    def copy(self) -> _Delim:
        delim = _Delim(self.char, self.pos, self.length, self.can_open, self.can_close, self.word_start)
        delim.count = self.count
        return delim


class _Bracket:
    """An opening `[` (a link), `![` (an image), or `[^` (a footnote reference)."""

    __slots__ = ("pos", "kind", "bottom", "active")

    def __init__(self, pos, kind, bottom):
        self.pos = pos
        self.kind = kind
        # The delimiters after it start here in the delimiter stack
        self.bottom = bottom
        # (a link can't contain another link, so a link closing deactivates the `[`s before it)
        self.active = True

    def copy(self) -> _Bracket:
        bracket = _Bracket(self.pos, self.kind, self.bottom)
        bracket.active = self.active
        return bracket


class _Verbatim:
    """A code span or display math opener with no closer, and the state before it."""

    __slots__ = ("pos", "size", "closing", "trim", "delims", "brackets")

    def __init__(self, pos, size, closing, trim, delims, brackets):
        self.pos = pos
        self.size = size
        # What closes it, and the number of characters to drop before that
        self.closing = closing
        self.trim = trim
        self.delims = delims
        self.brackets = brackets


class _Inlines:
    """The state that cmark's inline parser is left in at the end of `text[start:]`.

    It keeps only what decides how the text ends: the delimiter runs and brackets that
    haven't been matched, the first code span or display math with no closer (with the
    state just before it), a link destination that runs to the end of the text, and the
    bracket or delimiter run that ends the text.
    """

    def __init__(self, text: str, start: int, *, math: bool, strikethrough: bool, footnotes: bool):
        self.text = text
        self.start = start
        self.delims: list[_Delim] = []
        self.brackets: list[_Bracket] = []
        self.verbatim: _Verbatim | None = None
        # The link and the start of its destination, if that runs to the end
        self.dest: tuple[_Bracket, int] | None = None
        # The bracket closed by a `]` that ends the text (a destination may follow)
        self.ended: _Bracket | None = None
        self.tail: _Delim | None = None

        end = len(text)
        i = start
        while True:
            m = _SPECIAL.search(text, i)
            if m is None:
                break
            i = m.start()
            c = text[i]
            if c == "\\":
                i += 2
            elif c == "`":
                j = _run_end(text, i, "`")
                close = _code_span_end(text, j, j - i)
                if close < 0:
                    self._open_verbatim(i, j - i, "`" * (j - i), 0)
                    i = j
                else:
                    i = close
            elif c == "$" and math:
                display = text.startswith("$$", i)
                close, missing, trim = _math_end(text, i + 1 + display, not display)
                if close >= 0:
                    i = close
                else:
                    if display and missing is not None:
                        self._open_verbatim(i, 2, missing, trim)
                    i += 1
            elif c == "<":
                angle = _ANGLE.match(text, i)
                if angle:
                    i = angle.end()
                else:
                    i += 1
            elif c == "!" and text.startswith("[", i + 1):
                self.brackets.append(_Bracket(i, "image", len(self.delims)))
                i += 2
            elif c == "[":
                kind = "footnote" if footnotes and text.startswith("^", i + 1) else "link"
                self.brackets.append(_Bracket(i, kind, len(self.delims)))
                i += 1
            elif c == "]":
                i = self._close_bracket(i)
            elif c in "*_" or (c == "~" and strikethrough):
                i = self._delimiter_run(i)
            else:
                i += 1
            if i >= end:
                break

    def _open_verbatim(self, pos: int, size: int, closing: str, trim: int) -> None:
        # The first opener is the one to close: what comes after it, other openers and
        # complete markup alike, is its content (as the backtick in ``a`b`` is)
        if self.verbatim is not None:
            return
        self.verbatim = _Verbatim(
            pos,
            size,
            closing,
            trim,
            [delim.copy() for delim in self.delims],
            [bracket.copy() for bracket in self.brackets],
        )

    def _close_bracket(self, i: int) -> int:
        if not self.brackets:
            return i + 1
        bracket = self.brackets[-1]
        if bracket.active and self.text.startswith("(", i + 1):
            end = _link_tail(self.text, i + 2)
            if end == _UNFINISHED:
                self._link(bracket)
                self.dest = (bracket, i + 2)
                return len(self.text)
            if end >= 0:
                self._link(bracket)
                return end
        self.brackets.pop()
        if i + 1 == len(self.text):
            self.ended = bracket
        return i + 1

    def _link(self, bracket: _Bracket) -> None:
        """Close a link or image: the emphasis inside it is settled and can't reach out."""
        _process_emphasis(self.delims, bracket.bottom)
        del self.delims[bracket.bottom :]
        self.brackets.pop()
        if bracket.kind != "image":
            for other in self.brackets:
                if other.kind != "image":
                    other.active = False
        # (a code span opener in its text is a literal backtick, since the link closed)
        if self.verbatim is not None and self.verbatim.pos > bracket.pos:
            self.verbatim = None

    def _delimiter_run(self, i: int) -> int:
        text = self.text
        c = text[i]
        j = _run_end(text, i, c)
        if c == "~" and j - i > 2:
            return j
        before = text[i - 1] if i > self.start else "\n"
        after = text[j] if j < len(text) else "\n"
        left = not after.isspace() and (
            not _is_punct(after) or before.isspace() or _is_punct(before)
        )
        right = not before.isspace() and (
            not _is_punct(before) or after.isspace() or _is_punct(after)
        )
        if c == "_":
            can_open = left and (not right or _is_punct(before))
            can_close = right and (not left or _is_punct(after))
        else:
            can_open, can_close = left, right
        delim = _Delim(c, i, j - i, can_open, can_close, left and not right)
        if can_open or can_close:
            self.delims.append(delim)
        if j == len(text):
            self.tail = delim
        return j


def _code_span_end(text: str, i: int, size: int) -> int:
    """The index just past the backtick run of `size` that closes a code span, or -1."""
    while True:
        i = text.find("`", i)
        if i < 0:
            return -1
        j = _run_end(text, i, "`")
        if j - i == size:
            return j
        i = j


def _math_end(text: str, i: int, dollar: bool) -> tuple[int, str | None, int]:
    """Scan TeX math from just after its opener, as `texmath.c` does.

    Returns the index just past the closer (or -1), and if the math runs to the end of
    the text, what would close it there and how many characters to drop before that (a
    trailing backslash, which would escape the closer).
    """
    end = len(text)

    def at_closer(p: int) -> bool:
        return text.startswith("$", p) and (dollar or text.startswith("$$", p))

    def blank_after(p: int) -> bool:
        while p < end and text[p] in " \t":
            p += 1
        return p < end and text[p] in "\r\n"

    def missing(depth: int = 0, comment: bool = False, trim: int = 0) -> tuple[int, str, int]:
        return -1, ("\n" if comment else "") + "}" * depth + ("$" if dollar else "$$"), trim

    if dollar and i < end and (text[i].isspace() or text[i] == "\v"):
        return -1, None, 0
    if at_closer(i):
        return -1, None, 0
    depth = 0
    p = i
    while True:
        if p >= end:
            return missing(depth)
        c = text[p]
        if c == "%":
            newline = text.find("\n", p)
            if newline < 0:
                return missing(depth, comment=True)
            if blank_after(newline + 1):
                return -1, None, 0
            p = newline + 1
        elif c == "{":
            depth += 1
            p += 1
        elif c == "}" and depth:
            depth -= 1
            p += 1
        elif c == "\\":
            if p + 1 >= end:
                return missing(depth, trim=1)
            if text[p + 1] == "\n" and blank_after(p + 2):
                return -1, None, 0
            p += 2
        elif c in " \t" and not depth:
            while p < end and text[p] in " \t":
                p += 1
            if dollar and text.startswith("$", p):
                return -1, None, 0
        elif c == "\n":
            if blank_after(p + 1):
                return -1, None, 0
            p += 1
            if dollar and not depth and text.startswith("$", p):
                return -1, None, 0
        else:
            p += 1
        if not depth and at_closer(p):
            p += 1 if dollar else 2
            if dollar and p < end and text[p].isdigit() and text[p].isascii():
                return -1, None, 0
            return p, None, 0


def _skip_space(text: str, i: int) -> int:
    """Skip spaces and tabs, with at most one line ending among them."""
    end = len(text)
    while i < end and text[i] in " \t":
        i += 1
    if i < end and text[i] == "\n":
        i += 1
        while i < end and text[i] in " \t":
            i += 1
    return i


def _link_tail(text: str, i: int) -> int:
    """Scan an inline link's destination and title, from just after its `(`.

    Returns the index just past the `)`, -1 if this isn't an inline link, or
    `_UNFINISHED` if the destination or title runs to the end of the text.
    """
    end = len(text)
    i = _skip_space(text, i)
    if i >= end:
        return _UNFINISHED
    if text[i] == "<":
        i += 1
        while i < end and text[i] not in "<>\n":
            i += 2 if text[i] == "\\" else 1
        if i >= end:
            return _UNFINISHED
        if text[i] != ">":
            return -1
        i += 1
    else:
        depth = 0
        while i < end:
            c = text[i]
            if c == "\\" and i + 1 < end and text[i + 1] in _ASCII_PUNCTUATION:
                i += 2
                continue
            if c == "(":
                depth += 1
            elif c == ")":
                if not depth:
                    break
                depth -= 1
            elif c.isspace() or ord(c) < 0x20:
                break
            i += 1
        if i >= end:
            return _UNFINISHED
        if depth:
            return -1
    j = _skip_space(text, i)
    if j >= end:
        return _UNFINISHED
    if text[j] == ")":
        return j + 1
    if j == i or text[j] not in "\"'(":
        return -1
    closer = ")" if text[j] == "(" else text[j]
    j += 1
    while j < end and text[j] != closer:
        j += 2 if text[j] == "\\" else 1
    if j >= end:
        return _UNFINISHED
    j = _skip_space(text, j + 1)
    if j >= end:
        return _UNFINISHED
    return j + 1 if text[j] == ")" else -1


def _process_emphasis(delims: list[_Delim], bottom: int) -> None:
    """Match emphasis delimiters from `delims[bottom]` on, as cmark's `process_emphasis()`.

    A match uses up characters from both runs (their `count`), and runs that are used
    up are dropped, as are closers with no opener that can't open either. What's left
    are the runs that haven't matched (yet).
    """
    floors: dict[tuple[str, int], int] = {}
    i = bottom
    while i < len(delims):
        closer = delims[i]
        if not closer.can_close:
            i += 1
            continue
        key = (closer.char, closer.length % 3)
        floor = floors.get(key, -1)
        j = i - 1
        while j >= bottom and delims[j].pos >= floor:
            opener = delims[j]
            if (
                opener.can_open
                and opener.char == closer.char
                and (
                    not (closer.can_open or opener.can_close)
                    or closer.length % 3 == 0
                    or (opener.length + closer.length) % 3 != 0
                )
            ):
                break
            j -= 1
        else:
            floors[key] = closer.pos
            if closer.can_open:
                i += 1
            else:
                del delims[i]
            continue

        opener = delims[j]
        closer.matched.append(opener)
        if closer.char == "~":
            # (strikethrough needs runs of the same length, but they're used up either way)
            if opener.count == closer.count:
                opener.count = closer.count = 0
            del delims[j : i + 1]
            i = j
            continue
        use = 2 if opener.count >= 2 and closer.count >= 2 else 1
        opener.count -= use
        closer.count -= use
        del delims[j + 1 : i]
        i = j + 1
        if not opener.count:
            del delims[j]
            i = j
        if not closer.count:
            del delims[i]


def _close_inlines(text: str, start: int, *, math: bool, strikethrough: bool, footnotes: bool) -> str:
    """Close what's left open at the end of the inline content `text[start:]`."""
    while True:
        scan = _Inlines(text, start, math=math, strikethrough=strikethrough, footnotes=footnotes)
        verbatim = scan.verbatim
        ended = None
        if verbatim is not None:
            # Inline code or display math with no closer: close it (unless it's empty)
            content = text[verbatim.pos + verbatim.size :]
            if not content.strip():
                text = text[: verbatim.pos]
                continue
            closing = verbatim.closing
            if closing[0] == "`" and content.endswith("`"):
                closing = " " + closing
            delims, brackets, limit = verbatim.delims, verbatim.brackets, verbatim.pos
            ending = text[verbatim.pos : len(text) - verbatim.trim] + closing
            tail = None
        else:
            delims, brackets, limit = scan.delims, scan.brackets, len(text)
            ending = ""
            tail = scan.tail
            ended = scan.ended
            if scan.dest is not None:
                # A link destination that's still arriving: close the link with an
                # empty one (an image or footnote waits until it's complete)
                bracket, paren = scan.dest
                if bracket.kind != "link":
                    text = text[: bracket.pos]
                    continue
                limit = paren
                ending = ")"
                tail = None

        # Hold back an image or footnote reference until its `]` arrives (and an image
        # until its destination does), and drop an unclosed `[` and a `]` that ends the
        # text, since they may yet make a link
        held = next((b for b in brackets if b.kind != "link"), None)
        if held is None and ended is not None and ended.kind == "image":
            held = ended
        if held is not None:
            text = text[: held.pos]
            continue
        removed = []
        if brackets and brackets[-1].active:
            removed.append(brackets[-1].pos)
            if not ending and not text[removed[0] + 1 : limit].strip():
                text = text[: removed[0]]
                continue
        if ended is not None and ended.kind == "link" and ended.active:
            removed += [ended.pos, len(text) - 1]
            removed.sort()

        _process_emphasis(delims, 0)

        # A delimiter run that ends the text and hasn't (exactly) closed anything is
        # dropped: it's an opener with nothing to emphasize yet, or a closer that may
        # not be finished
        if tail is not None and (tail.count or any(opener.count for opener in tail.matched)):
            text = text[: tail.pos]
            continue

        closers = "".join(
            delim.char * delim.count
            for delim in reversed(delims)
            if delim.count
            and delim.can_open
            and delim.word_start
            and (delim.char != "~" or delim.length == 2)
        )
        if not closers and not ending and not removed:
            return text

        body = text[:limit]
        for index in reversed(removed):
            body = body[:index] + body[index + 1 :]
        if closers and not ending:
            body = body.rstrip()
            if (len(body) - len(body.rstrip("\\"))) % 2:
                body = body[:-1]
        return body + ending + closers
