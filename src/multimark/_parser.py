from __future__ import annotations

from typing import Sequence

from multimark._binding import ffi, lib
from multimark._cmark import (
    MathRenderer,
    _build_options,
    _check_extensions,
    _check_math_renderer,
    _get_extension,
    _render_html,
)
from multimark._node import Node, _ParseResult


class Parser:
    """A CommonMark/GFM parser that takes the text in pieces.

    When the text comes in pieces, such as lines read from a file, `feed()` takes them one
    at a time, so they don't have to be joined first. The pieces can split the text
    anywhere, even in the middle of a line. The parse is finished by `finish()`, which
    returns the root `Node` of the tree, or by the first render, and no more text can be
    fed after that. So a `Parser` can't show a document while it's still arriving, as an
    LLM's reply is shown while it streams: for that, render the text received so far each
    time with `partial=True` (see `markdown_to_html()`).

    A `Parser` is a context manager, which is closed at the end of its `with` block (see
    `close()`).

    Parameters
    ----------
    hardbreaks : bool
        Render soft line breaks (single newlines within a paragraph) as hard line breaks.
        By default, this is `False`.

    smart : bool
        Convert straight quotes to curly quotes, `--` to en-dashes, `---` to em-dashes,
        and `...` to ellipses. By default, this is `False`.

    normalize : bool
        Has no effect, and is kept for compatibility: cmark-gfm always merges adjacent
        text nodes as it parses. By default, this is `False`.

    unsafe : bool
        Allow raw HTML and dangerous URLs (like `javascript:`) through to the output. By
        default, this is `False`.

    footnotes : bool
        Enable footnote syntax parsing. By default, this is `False`.

    extensions : Sequence[str]
        A sequence of extension names to enable. Valid names are `"table"`,
        `"strikethrough"`, `"autolink"`, `"tagfilter"`, `"tasklist"`, and `"math"`.

    options : int
        An integer bitmask of `Options` flags (e.g., `Options.SMART | Options.UNSAFE`).
        Merged via OR with any boolean keyword arguments set to `True`. Defaults to `0`.

    Raises
    ------
    TypeError
        If `extensions=` isn't a sequence of extension names (a single string, say).
    ValueError
        If `extensions=` names an extension that multimark doesn't have.

    Examples
    --------
    Feed the text in pieces, and render it:

    ```{python}
    from multimark import Parser

    with Parser(smart=True) as parser:
        parser.feed("# Chapter 1\\n\\n")
        parser.feed('Some text with "quotes" and ')
        parser.feed("-- dashes.\\n")
        html = parser.render_html()

    html
    ```

    Finish the parse to get the tree, which can still be used once the parser is closed:

    ```{python}
    with Parser(extensions=["table"]) as parser:
        parser.feed("| A | B |\\n|---|---|\\n| 1 | 2 |\\n")
        doc = parser.finish()

    doc.render_html()
    ```
    """

    def __init__(
        self,
        *,
        hardbreaks: bool = False,
        smart: bool = False,
        normalize: bool = False,
        unsafe: bool = False,
        footnotes: bool = False,
        extensions: Sequence[str] = (),
        options: int = 0,
    ) -> None:
        # (set first, so that `__del__` has nothing to free if the arguments are bad)
        self._node = ffi.NULL
        self._parser = ffi.NULL
        self._tree: _ParseResult | None = None
        self._opts = _build_options(
            options, hardbreaks, smart, normalize, False, unsafe, footnotes
        )
        self._extensions = _check_extensions(extensions)
        self._finished = False
        self._parser = lib.cmark_parser_new(self._opts)
        if self._parser == ffi.NULL:
            raise MemoryError("Failed to create parser")

        for ext_name in self._extensions:
            lib.cmark_parser_attach_syntax_extension(
                self._parser, _get_extension(ext_name)
            )

    def feed(self, text: str) -> None:
        """Feed the parser a piece of the Markdown text.

        It can be called any number of times before the parse is finished, and the text is
        the pieces joined together, in the order they were fed.

        Parameters
        ----------
        text : str
            The next piece of the text.

        Raises
        ------
        TypeError
            If `text` isn't a `str`.
        ValueError
            If the parse has been finished (by `finish()` or a render), or the parser is
            closed.
        """
        if self._parser == ffi.NULL:
            raise ValueError("Parser is closed")
        if self._finished:
            raise ValueError("Parser has already been finished; create a new Parser")
        if not isinstance(text, str):
            raise TypeError(f"Expected str, got {type(text).__name__}")
        encoded = text.encode("utf-8")
        lib.cmark_parser_feed(self._parser, encoded, len(encoded))

    def _finish(self) -> None:
        """Finalize parsing and obtain the AST root node."""
        # (checked first, since closing a finished parser frees its tree)
        if self._parser == ffi.NULL:
            raise ValueError("Parser is closed")
        if self._finished:
            return
        self._node = lib.cmark_parser_finish(self._parser)
        if self._node == ffi.NULL:
            raise MemoryError("Failed to parse document")
        # (the tree is shared with the nodes from `finish()`, and freed with the parser once
        # it's closed and they're gone)
        self._tree = _ParseResult(
            self._node, self._parser, self._opts, "tagfilter" in self._extensions
        )
        self._finished = True

    def finish(self) -> Node:
        """Finish the parse, and return the root node of the tree.

        No more text can be fed after that. The tree can still be used once the parser is
        closed. Calling `finish()` again, or after a render, returns the same node.

        Returns
        -------
        Node
            The root node of the tree, whose `Node.type` is `NodeType.DOCUMENT`.

        Raises
        ------
        ValueError
            If the parser is closed.
        """
        self._finish()
        return Node._wrap(self._node, owner=self._tree)

    def render_html(
        self, *, sourcepos: bool = False, math_renderer: MathRenderer | None = None
    ) -> str:
        """Finish the parse (if needed), and render the document as HTML.

        Parameters
        ----------
        sourcepos : bool
            Include `data-sourcepos` attributes on block-level HTML elements, with their
            line/column positions in the Markdown. By default, this is `False`.

        math_renderer : Callable[[str, bool], str] | None
            A function that renders TeX math to HTML, called as
            `math_renderer(tex, display)` for each math span, as in `markdown_to_html()`.
            Needs the `"math"` extension. By default, this is `None`.

        Returns
        -------
        str
            The HTML.

        Raises
        ------
        TypeError
            If `math_renderer` returns something other than a `str`.
        ValueError
            If `math_renderer=` is given without the `"math"` extension, or if the parser
            is closed.
        """
        _check_math_renderer(math_renderer, self._extensions)
        self._finish()
        opts = self._opts
        if sourcepos:
            opts |= lib.CMARK_OPT_SOURCEPOS
        ext_list = lib.cmark_parser_get_syntax_extensions(self._parser)
        return _render_html(self._node, opts, ext_list, math_renderer)

    def render_xml(self, *, sourcepos: bool = False) -> str:
        """Finish the parse (if needed), and render the document as XML.

        Parameters
        ----------
        sourcepos : bool
            Include `sourcepos` attributes on the elements, with their line/column positions
            in the Markdown. By default, this is `False`.

        Returns
        -------
        str
            The XML, in the CommonMark DTD.

        Raises
        ------
        ValueError
            If the parser is closed.
        """
        self._finish()
        opts = self._opts
        if sourcepos:
            opts |= lib.CMARK_OPT_SOURCEPOS
        result_ptr = lib.cmark_render_xml(self._node, opts)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render document")
        result = ffi.string(result_ptr).decode("utf-8")
        lib.free(result_ptr)
        return result

    def render_latex(self, *, width: int = 0) -> str:
        """Finish the parse (if needed), and render the document as LaTeX.

        Parameters
        ----------
        width : int
            The column at which to wrap output lines. Set to `0` (the default) to disable
            line wrapping entirely.

        Returns
        -------
        str
            The LaTeX.

        Raises
        ------
        ValueError
            If the parser is closed.
        """
        self._finish()
        result_ptr = lib.cmark_render_latex(self._node, self._opts, width)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render document")
        result = ffi.string(result_ptr).decode("utf-8", errors="replace")
        lib.free(result_ptr)
        return result

    def render_man(self, *, width: int = 0) -> str:
        """Finish the parse (if needed), and render the document as a groff man page.

        Parameters
        ----------
        width : int
            The column at which to wrap output lines. Set to `0` (the default) to disable
            line wrapping entirely.

        Returns
        -------
        str
            The man page, in groff.

        Raises
        ------
        ValueError
            If the parser is closed.
        """
        self._finish()
        result_ptr = lib.cmark_render_man(self._node, self._opts, width)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render document")
        result = ffi.string(result_ptr).decode("utf-8", errors="replace")
        lib.free(result_ptr)
        return result

    def render_commonmark(self, *, width: int = 0) -> str:
        """Finish the parse (if needed), and render the document as normalized CommonMark.

        Parameters
        ----------
        width : int
            The column at which to wrap output lines. Set to `0` (the default) to disable
            line wrapping entirely.

        Returns
        -------
        str
            The CommonMark.

        Raises
        ------
        ValueError
            If the parser is closed.
        """
        self._finish()
        result_ptr = lib.cmark_render_commonmark(self._node, self._opts, width)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render document")
        result = ffi.string(result_ptr).decode("utf-8", errors="replace")
        lib.free(result_ptr)
        return result

    def render_plaintext(self, *, width: int = 0) -> str:
        """Finish the parse (if needed), and render the document as plain text.

        The text is written as `markdown_to_plaintext()` writes it, with the list markers
        kept and raw HTML left out.

        Parameters
        ----------
        width : int
            The column at which to wrap output lines, approximately. Set to `0` (the
            default) to disable line wrapping entirely. It's ignored when the parser was
            made with `hardbreaks=True`.

        Returns
        -------
        str
            The plain text, which ends with a newline.

        Raises
        ------
        ValueError
            If the parser is closed.
        """
        self._finish()
        result_ptr = lib.cmark_render_plaintext(self._node, self._opts, width)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render document")
        try:
            return ffi.string(result_ptr).decode("utf-8", errors="replace")
        finally:
            lib.free(result_ptr)

    def close(self) -> None:
        """Free the memory that the parser holds in C.

        After closing, the parser can't be used, and closing it again does nothing. It's
        closed at the end of its `with` block, when it's used as a context manager. The
        nodes from `finish()` can still be used, since the tree is only freed once they're
        gone too.
        """
        if self._tree is not None:
            self._tree = None
        elif self._parser != ffi.NULL:
            lib.cmark_parser_free(self._parser)
        self._node = ffi.NULL
        self._parser = ffi.NULL

    def __enter__(self) -> Parser:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __del__(self) -> None:
        self.close()
