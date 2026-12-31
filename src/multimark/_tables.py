"""Getting the tables out of Markdown, such as the tables in an LLM's reply.

The tables are found by parsing the text with cmark-gfm's table extension, so they're the ones
that a renderer would show, tables in block quotes, list items, and footnotes among them. Each
one gives its cells as text, and can be turned into CSV, a polars or pandas DataFrame, or a
Great Tables table (polars, pandas, and great_tables are only needed for those).
"""

from __future__ import annotations

import csv
import io
import re
import warnings
from dataclasses import dataclass, field
from html import escape
from typing import TYPE_CHECKING, Any, Callable, Sequence

from multimark._binding import ffi, lib
from multimark._cmark import _MATH_NODE_TYPE, _check_extensions, _math_tex, _render_html
from multimark._heal import heal
from multimark._mdast import _ALIGN
from multimark._node import parse

if TYPE_CHECKING:
    import pandas
    import polars
    from great_tables import GT

# A `<br>` tag, which is how a line break is written in a table cell
_BR = re.compile(r"<br\s*/?>", re.I)

# The characters that HTML needs escaped in a cell's text
_HTML_SPECIAL = re.compile(r"[&<>]")

# A comment that's a table's directive, which can run over several lines
_DIRECTIVE = re.compile(r"\s*<!--[ \t]*gt:\s*((?:(?!-->).)*?)\s*-->\s*", re.DOTALL)

# The names of the node types (the extensions' types are only known at run time)
_type_names: dict[int, str] = {}


@dataclass(frozen=True)
class Table:
    """A table in a Markdown document, as `extract_tables()` finds it.

    Attributes
    ----------
    header : tuple[str, ...]
        The text of the cells in the header row, which name the columns.

    rows : tuple[tuple[str, ...], ...]
        The text of the cells in the rows under the header row. Every row has a cell for
        each column, since cmark fills out a short row with empty cells (and leaves out the
        cells past the last column).

    align : tuple[str | None, ...]
        The alignment that the delimiter row gives each column: `"left"` for `:---`,
        `"center"` for `:---:`, `"right"` for `---:`, and `None` for `---`.

    markdown : str
        The table as Markdown, written out by cmark. It has the formatting of the cells, but
        not the `>` markers or indentation of a table in a block quote or list item, so it
        stands on its own.

    start_line : int
        The line (1-based) of the table's header row.

    end_line : int
        The line of its last row.

    directive : str | None
        The body of a `<!-- gt: ... -->` comment right before the table (or right after it),
        which tells Great Tables how to build the table (see `to_gt()`), or `None` if there
        isn't one. It's given as it's written, without the comment's `<!-- gt:` and `-->`.

    complete : bool
        Whether the table is finished. It's always `True`, unless the tables were found with
        `extract_tables(partial=True)`: then it's `False` for a table that's still being
        written, as no block after it has started yet.
    """

    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    align: tuple[str | None, ...]
    markdown: str = field(repr=False)
    start_line: int
    end_line: int
    directive: str | None = field(default=None, repr=False)
    complete: bool = True
    # (the extensions that the table was parsed with, for reading `markdown` again)
    _extensions: tuple[str, ...] = field(default=("table",), repr=False, compare=False)

    def to_csv(self) -> str:
        """The table as CSV, with the header row first.

        A cell with a comma, a quote, or a line break in it is quoted, and the lines end in
        `\\n`.

        Returns
        -------
        str
            The CSV, with a line for the header and one for each row.
        """
        return self._csv()

    def _csv(self, blank_rows: bool = False) -> str:
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(self.header)
        for row in self.rows:
            # (a row of one empty cell is written as `""`, or as an empty line)
            if blank_rows and row == ("",):
                out.write("\n")
            else:
                writer.writerow(row)
        return out.getvalue()

    def to_polars(self, **kwargs: Any) -> polars.DataFrame:
        """The table as a polars DataFrame.

        The table is read with `polars.read_csv()`, so the columns get the types that it
        finds for them: a column of numbers holds numbers, and an empty cell is null. The
        column names are the header's, with `read_csv()`'s changes to names that repeat.

        Parameters
        ----------
        **kwargs
            Arguments for `polars.read_csv()`, such as `schema_overrides=` to choose a
            column's type, or `try_parse_dates=True`.

        Returns
        -------
        polars.DataFrame
            The table's data.

        Raises
        ------
        ImportError
            If polars isn't installed.
        """
        try:
            import polars
        except ImportError:
            raise ImportError("`Table.to_polars()` needs polars (`pip install polars`)") from None
        # (polars reads `""` as an empty string, and an empty line as null)
        return polars.read_csv(io.StringIO(self._csv(blank_rows=True)), **kwargs)

    def to_pandas(self, **kwargs: Any) -> pandas.DataFrame:
        """The table as a pandas DataFrame.

        The table is read with `pandas.read_csv()`, so the columns get the types that it
        finds for them: a column of numbers holds numbers, and an empty cell (or one like
        `N/A`) is a missing value. The column names are the header's, with `read_csv()`'s
        changes to names that repeat or are empty.

        Parameters
        ----------
        **kwargs
            Arguments for `pandas.read_csv()`, such as `dtype=` to choose the columns'
            types, or `thousands=","`.

        Returns
        -------
        pandas.DataFrame
            The table's data.

        Raises
        ------
        ImportError
            If pandas isn't installed.
        """
        try:
            import pandas
        except ImportError:
            raise ImportError("`Table.to_pandas()` needs pandas (`pip install pandas`)") from None
        return pandas.read_csv(io.StringIO(self.to_csv()), **kwargs)

    def to_gt(self, *, unsafe: bool = False, directive: bool = True, **kwargs: Any) -> GT:
        """The table as a Great Tables table, keeping the look of the Markdown table.

        The table's data is its DataFrame, from `to_polars()` (or from `to_pandas()` if
        polars isn't installed), so the columns have the types that it finds. On top of that,
        the GT table keeps what the Markdown table shows: each column's alignment, the
        formatting of the cells and column labels (bold, code, links, and the rest), line
        breaks written as `<br>`, and empty cells, which are left empty. A cell keeps its
        value (a number in a column of numbers, say) while it shows its text as it's
        written (`12.50`, and not `12.5`), so GT's formatting methods can still be used on
        its column.

        A cell that's bold, italic, struck through, or code as a whole (`**12**`, say) is
        given that look with `tab_style()`, so it keeps it when one of GT's formatting
        methods is used on its column (`**12**` with `fmt_currency()` is a bold `$12.00`).
        The formatting of other cells (a link, or a cell that's only partly bold) is written
        as HTML by multimark, which a formatting method on the column replaces. Like
        `markdown_to_html()`, it leaves out raw HTML (except `<br>`) and dangerous URLs
        unless `unsafe=True`.

        A table with a `directive` (a `<!-- gt: ... -->` comment, as Great Tables'
        `as_markdown(directives=True)` writes) is made by Great Tables' `GT.from_markdown()`,
        which reads the directive and gives the table what it says: its title, spanners,
        row groups, footnotes, and the rest.

        Parameters
        ----------
        unsafe : bool
            Whether to let raw HTML and dangerous URLs in the cells through. By default,
            this is `False`.

        directive : bool
            Whether to follow the table's `directive`, if it has one. By default, this is
            `True`.

        **kwargs
            Arguments for `GT()`, such as `rowname_col=` or `id=`.

        Returns
        -------
        great_tables.GT
            The table, ready for more of GT's methods.

        Raises
        ------
        ImportError
            If great_tables isn't installed, or if neither polars nor pandas is.
        """
        try:
            from great_tables import GT, html, loc, style
        except ImportError:
            raise ImportError(
                "`Table.to_gt()` needs great_tables (`pip install great_tables`)"
            ) from None
        if directive and self.directive is not None:
            # (the directive is Great Tables' to read)
            if hasattr(GT, "from_markdown"):
                return GT.from_markdown(self, unsafe=unsafe, **kwargs)
            warnings.warn(
                "The table's `<!-- gt: ... -->` directive is left out, as reading it needs a "
                "newer great_tables (`pip install -U great_tables`)",
                stacklevel=2,
            )
        try:
            data = self.to_polars()
        except ImportError:
            try:
                # (only an empty cell is a missing value, as in the polars DataFrame)
                data = self.to_pandas(keep_default_na=False, na_values=[""])
            except ImportError:
                raise ImportError(
                    "`Table.to_gt()` needs polars or pandas (`pip install polars`)"
                ) from None
        names = list(data.columns)
        header_html, rows_html, rows_looks = self._cells_html(unsafe)

        gt = GT(data, **kwargs)
        labels: dict[str, Any] = {}
        for name, text, shown in zip(names, self.header, header_html):
            if shown is not None:
                labels[name] = html(shown)
            elif name != text:
                labels[name] = text
        if labels:
            gt = gt.cols_label(cases=labels)
        for align in ("left", "center", "right"):
            columns = [name for name, value in zip(names, self.align) if value == align]
            if columns:
                gt = gt.cols_align(align=align, columns=columns)

        # The cells with a look of their own (bold, say) are styled, the other cells with
        # formatting are shown as their HTML, and the text of the rest is escaped (GT 0.x
        # shows a cell's string as HTML, and GT 1.x escapes it, but neither escapes what
        # `fmt()` gives). A value that isn't a string is shown as its text when that's
        # written another way (`12.50` is the number 12.5)
        stub = kwargs.get("rowname_col")
        # (a list of columns is a hierarchical stub, whose columns are targeted one by one)
        stubs = stub if isinstance(stub, list) else [stub]
        # (the group labels are made from the column's values, so they can't be styled)
        groups = kwargs.get("groupname_col")
        for j, name in enumerate(names):
            values = data[name].to_list()
            shown_in: dict[str, list[int]] = {}
            styled: dict[tuple[str, ...], list[int]] = {}
            for i, (row, row_html, row_looks) in enumerate(zip(self.rows, rows_html, rows_looks)):
                shown = row_html[j]
                looks = row_looks[j]
                if looks is not None and name != groups:
                    styled.setdefault(looks, []).append(i)
                    shown = None
                text = row[j]
                if shown is None and (
                    _HTML_SPECIAL.search(text)
                    or (text and not isinstance(values[i], str) and str(values[i]) != text)
                ):
                    shown = escape(text, quote=False)
                if shown is not None:
                    shown_in.setdefault(shown, []).append(i)
            for shown, rows in shown_in.items():
                gt = gt.fmt(_showing(shown), columns=[name], rows=rows)
            for looks, rows in styled.items():
                where: Any
                if name not in stubs:
                    where = loc.body(columns=[name], rows=rows)
                elif len(stubs) == 1:
                    where = loc.stub(rows=rows)
                else:
                    where = loc.stub(rows=rows, columns=name)
                look = style.text(
                    weight="bold" if "bold" in looks else None,
                    style="italic" if "italic" in looks else None,
                    decorate="line-through" if "line-through" in looks else None,
                    font="monospace" if "monospace" in looks else None,
                )
                gt = gt.tab_style(look, where)
        # (by default, the stub's columns are left out)
        columns = [name for name in names if name != groups]
        return gt.sub_missing(columns=columns, missing_text="")

    def _cells_html(
        self, unsafe: bool
    ) -> tuple[list[str | None], list[list[str | None]], list[list[tuple[str, ...] | None]]]:
        """The HTML of the cells in the header and the rows (`None` for a cell of text), and
        the looks of the rows' cells (see `_cell_looks()`)."""
        n_columns = len(self.header)
        header_html: list[str | None] = [None] * n_columns
        rows_html: list[list[str | None]] = [[None] * n_columns for _ in self.rows]
        rows_looks: list[list[tuple[str, ...] | None]] = [[None] * n_columns for _ in self.rows]
        opts = lib.CMARK_OPT_UNSAFE if unsafe else 0

        # The cells are read again from the table's Markdown (as cells, and not as
        # paragraphs, which a cell's Markdown might not be)
        doc = parse(self.markdown, extensions=self._extensions)
        table = lib.cmark_node_first_child(doc._ptr)
        row = ffi.NULL if table == ffi.NULL else lib.cmark_node_first_child(table)
        for cells, looks in zip([header_html, *rows_html], [None, *rows_looks]):
            if row == ffi.NULL:
                break
            cell = lib.cmark_node_first_child(row)
            for j in range(n_columns):
                if cell == ffi.NULL:
                    break
                # (the looks are read first, as `_cell_html()` takes the cell's content)
                if looks is not None:
                    looks[j] = _cell_looks(cell)
                cells[j] = _cell_html(cell, opts)
                cell = lib.cmark_node_next(cell)
            row = lib.cmark_node_next(row)
        return header_html, rows_html, rows_looks


def extract_tables(
    text: str,
    *,
    extensions: Sequence[str] = (),
    footnotes: bool = False,
    partial: bool = False,
) -> list[Table]:
    """Get the tables out of a Markdown document.

    Finds the GFM tables the way a renderer does, by parsing the text with the table
    extension, so it finds what a regular expression tends to miss: a table in a block quote
    or list item, a table right under a paragraph, rows without the outer pipes, and `\\|`
    in a cell. That makes it a dependable way to take the data out of an LLM's reply. Each
    table can then be made into CSV, a polars or pandas DataFrame, or a Great Tables table.

    The text of a cell is what it reads as, without its formatting: `**12**` is `12`,
    `[the docs](https://...)` is `the docs`, inline code and math are their code and TeX,
    and an image is its alt text. A `<br>` is a line break (`\\n`), other HTML tags are left
    out, and so are footnote references.

    A `<!-- gt: ... -->` comment right before a table (or right after it) is the table's
    `directive`, which says how Great Tables should build it. The comment doesn't show when
    the Markdown is rendered.

    With `partial=True`, the text is a reply that's still arriving, and each table says
    whether it's `complete`. A table is finished once what comes after it has started (a
    blank line ends a table, and so does a heading or a list), and the table being written
    isn't. The text is healed first, as `heal()` does, so a table is found from its header
    row on, and its last cell is finished off.

    Parameters
    ----------
    text : str
        The Markdown text.

    extensions : Sequence[str]
        The extensions to parse the text with besides `"table"`, which is always used (see
        `markdown_to_html()`). With `"strikethrough"`, say, `~~old~~` in a cell is
        struck-through text, whose text is `old`. By default, this is `()`.

    footnotes : bool
        Whether to parse footnotes, so that tables in footnote definitions are found and
        footnote references are left out of the cells. By default, this is `False`.

    partial : bool
        Whether the text is still arriving (an LLM's reply as it streams in, say), so that
        the last table may be unfinished. The lines of a table are then those of the healed
        text, which has a delimiter row under a header row that's on its own. By default,
        this is `False`.

    Returns
    -------
    list[Table]
        The tables, in the order they appear in the text.

    Raises
    ------
    TypeError
        If `text` isn't a `str`, or if `extensions=` isn't a sequence of extension names (a
        single string, say).
    ValueError
        If `extensions=` names an extension that multimark doesn't have.

    Examples
    --------
    Get the table out of an LLM's reply:

    ```{python}
    from multimark import extract_tables

    reply = '''\\
    Here's how the plans compare:

    | Plan     | Price | Storage |
    |:---------|------:|--------:|
    | Free     |     0 |    5 GB |
    | **Pro**  |    12 |  100 GB |
    | *Team*   |    30 |    1 TB |
    '''

    table = extract_tables(reply)[0]
    table.header
    ```

    The cells are text, without their formatting:

    ```{python}
    table.rows
    ```

    The table can be a DataFrame, whose columns have types:

    ```{python}
    table.to_polars()
    ```

    Or a Great Tables table that keeps its alignment and formatting:

    ```{python}
    table.to_gt()
    ```

    While a reply streams in, `partial=True` says which tables are finished, so that the
    finished ones can be shown as Great Tables tables:

    ```{python}
    so_far = reply[: reply.index("| *Team*")] + "| *Team* | 3"
    [extract_tables(text, partial=True)[0].complete for text in (so_far, reply)]
    ```
    """
    exts = ("table", *(name for name in _check_extensions(extensions) if name != "table"))
    if partial:
        text = heal(text, extensions=exts, footnotes=footnotes)
    doc = parse(text, extensions=exts, footnotes=footnotes)
    n_lines = len(text.splitlines())

    # The tables, and the footnote references in them
    nodes = []
    references = []
    table = ffi.NULL
    it = lib.cmark_iter_new(doc._ptr)
    if it == ffi.NULL:
        raise MemoryError("Failed to create iterator")
    try:
        while True:
            ev = lib.cmark_iter_next(it)
            if ev == lib.CMARK_EVENT_DONE:
                break
            cur = lib.cmark_iter_get_node(it)
            if _type_name(cur) == "table":
                if ev == lib.CMARK_EVENT_ENTER:
                    nodes.append(cur)
                    table = cur
                else:
                    table = ffi.NULL
            elif (
                table != ffi.NULL
                and ev == lib.CMARK_EVENT_ENTER
                and lib.cmark_node_get_type(cur) == lib.CMARK_NODE_FOOTNOTE_REFERENCE
            ):
                references.append(cur)
    finally:
        lib.cmark_iter_free(it)
    # (the notes aren't in the table, so a reference would be a dangling `[^1]`)
    for reference in references:
        lib.cmark_node_free(reference)

    tables = []
    for node in nodes:
        n_columns = lib.cmark_gfm_extensions_get_table_columns(node)
        alignments = lib.cmark_gfm_extensions_get_table_alignments(node)
        align = tuple(
            None if alignments == ffi.NULL else _ALIGN.get(alignments[j]) for j in range(n_columns)
        )
        rows = []
        row = lib.cmark_node_first_child(node)
        while row != ffi.NULL:
            cells = []
            cell = lib.cmark_node_first_child(row)
            while cell != ffi.NULL:
                cells.append(_cell_text(cell))
                cell = lib.cmark_node_next(cell)
            rows.append(tuple(cells))
            row = lib.cmark_node_next(row)

        end = lib.cmark_node_get_end_line(node)
        # (a table right under a paragraph starts on the paragraph's first line, as cmark
        # has it, so the header row's line is found from the rows under it)
        first_row = lib.cmark_node_next(lib.cmark_node_first_child(node))
        start = end - 1 if first_row == ffi.NULL else lib.cmark_node_get_start_line(first_row) - 2

        result = lib.cmark_render_commonmark(node, 0, 0)
        if result == ffi.NULL:
            raise MemoryError("Failed to render")
        try:
            markdown = ffi.string(result).decode("utf-8")
        finally:
            lib.free(result)

        # (a directive after the table may be the next table's, which comes first)
        directive = _directive(lib.cmark_node_previous(node))
        following = lib.cmark_node_next(node)
        if directive is None and following != ffi.NULL:
            after = lib.cmark_node_next(following)
            if after == ffi.NULL or _type_name(after) != "table":
                directive = _directive(following)

        tables.append(
            Table(
                rows[0],
                tuple(rows[1:]),
                align,
                markdown,
                start,
                end,
                directive=directive,
                # (a table is finished once a line after it has started)
                complete=not partial or end < n_lines,
                _extensions=exts,
            )
        )

    # (cmark moves footnote definitions to the end of the document)
    tables.sort(key=lambda table: table.start_line)
    return tables


def _directive(node) -> str | None:
    """The body of a `<!-- gt: ... -->` comment, if `node` is an HTML block of one."""
    if node == ffi.NULL or lib.cmark_node_get_type(node) != lib.CMARK_NODE_HTML_BLOCK:
        return None
    found = _DIRECTIVE.fullmatch(_string(lib.cmark_node_get_literal(node)))
    return None if found is None else found.group(1)


def _type_name(node) -> str:
    kind = lib.cmark_node_get_type(node)
    try:
        return _type_names[kind]
    except KeyError:
        name = _type_names[kind] = _string(lib.cmark_node_get_type_string(node))
        return name


def _cell_text(cell) -> str:
    """The text of a table cell (see `extract_tables()`)."""
    parts = []
    math = ffi.NULL  # (a math node, whose TeX is taken instead of its text node)
    it = lib.cmark_iter_new(cell)
    if it == ffi.NULL:
        raise MemoryError("Failed to create iterator")
    try:
        while True:
            ev = lib.cmark_iter_next(it)
            if ev == lib.CMARK_EVENT_DONE:
                break
            node = lib.cmark_iter_get_node(it)
            if math != ffi.NULL:
                if ev == lib.CMARK_EVENT_EXIT and node == math:
                    math = ffi.NULL
                continue
            if ev != lib.CMARK_EVENT_ENTER:
                continue
            kind = lib.cmark_node_get_type(node)
            if kind == lib.CMARK_NODE_TEXT or kind == lib.CMARK_NODE_CODE:
                parts.append(_string(lib.cmark_node_get_literal(node)))
            elif kind == _MATH_NODE_TYPE:
                parts.append(_math_tex(node))
                math = node
            elif kind == lib.CMARK_NODE_HTML_INLINE:
                if _BR.fullmatch(_string(lib.cmark_node_get_literal(node))):
                    parts.append("\n")
    finally:
        lib.cmark_iter_free(it)
    return "".join(parts).strip()


def _cell_looks(cell) -> tuple[str, ...] | None:
    """The looks of a cell that's bold, italic, struck through, or code as a whole, as the CSS
    values for them (`("bold",)` for `**12**`), or `None` for any other cell."""
    looks = set()
    node = lib.cmark_node_first_child(cell)
    while True:
        # (a cell that's one node, all the way down)
        if node == ffi.NULL or lib.cmark_node_next(node) != ffi.NULL:
            return None
        kind = lib.cmark_node_get_type(node)
        if kind == lib.CMARK_NODE_TEXT:
            break
        if kind == lib.CMARK_NODE_CODE:
            looks.add("monospace")
            break
        if kind == lib.CMARK_NODE_STRONG:
            looks.add("bold")
        elif kind == lib.CMARK_NODE_EMPH:
            looks.add("italic")
        elif _type_name(node) == "strikethrough":
            looks.add("line-through")
        else:
            return None
        node = lib.cmark_node_first_child(node)
    return tuple(sorted(looks)) or None


def _cell_html(cell, opts: int) -> str | None:
    """The HTML of a table cell's content, or `None` if it's only text."""
    formatted = False
    breaks = []
    it = lib.cmark_iter_new(cell)
    if it == ffi.NULL:
        raise MemoryError("Failed to create iterator")
    try:
        while True:
            ev = lib.cmark_iter_next(it)
            if ev == lib.CMARK_EVENT_DONE:
                break
            node = lib.cmark_iter_get_node(it)
            if ev != lib.CMARK_EVENT_ENTER or node == cell:
                continue
            kind = lib.cmark_node_get_type(node)
            if kind != lib.CMARK_NODE_TEXT:
                formatted = True
            if kind == lib.CMARK_NODE_HTML_INLINE and _BR.fullmatch(
                _string(lib.cmark_node_get_literal(node))
            ):
                breaks.append(node)
    finally:
        lib.cmark_iter_free(it)
    if not formatted:
        return None

    # A `<br>` is made a hard line break, which is written as `<br />` whatever `unsafe` is
    # (in a paragraph, as a table cell can't hold one)
    paragraph = lib.cmark_node_new(lib.CMARK_NODE_PARAGRAPH)
    if paragraph == ffi.NULL:
        raise MemoryError("Failed to create node")
    try:
        children = []
        child = lib.cmark_node_first_child(cell)
        while child != ffi.NULL:
            children.append(child)
            child = lib.cmark_node_next(child)
        for child in children:
            lib.cmark_node_append_child(paragraph, child)
        for node in breaks:
            lib.cmark_node_replace(node, lib.cmark_node_new(lib.CMARK_NODE_LINEBREAK))
            lib.cmark_node_free(node)
        parts = []
        child = lib.cmark_node_first_child(paragraph)
        while child != ffi.NULL:
            parts.append(_render_html(child, opts, ffi.NULL))
            child = lib.cmark_node_next(child)
    finally:
        lib.cmark_node_free(paragraph)
    return "".join(parts).strip()


def _string(ptr) -> str:
    return "" if ptr == ffi.NULL else ffi.string(ptr).decode("utf-8")


def _showing(shown: str) -> Callable[[Any], str]:
    """A formatter for `GT.fmt()` that shows each of its cells as `shown`."""
    return lambda _: shown
