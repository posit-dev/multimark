import dataclasses
import re
import sys
from pathlib import Path

import pytest
from spec_parser import load_fixtures

from multimark import Table, extract_tables, markdown_to_html, parse

EXTENSIONS = ["strikethrough", "autolink", "math"]

ROOT = Path(__file__).resolve().parent.parent
CORPUS = [ROOT / "README.md", *sorted((ROOT / "user_guide").glob("*.qmd"))]
FIXTURES = [
    *(e.markdown for e in load_fixtures("spec.txt", "regression.txt", "extensions.txt")),
    *(path.read_text(encoding="utf-8") for path in CORPUS),
]

REPLY = """\
Here's how the plans compare:

| Plan     | Price | Storage |
|:---------|------:|--------:|
| Free     |     0 |    5 GB |
| **Pro**  |    12 |  100 GB |
| *Team*   |    30 |    1 TB |

Pick the one that fits.
"""


def _table(text, **kwargs):
    tables = extract_tables(text, **kwargs)
    assert len(tables) == 1
    return tables[0]


def _cells(text, **kwargs):
    table = _table(text, **kwargs)
    return [table.header, *table.rows]


# ---------------------------------------------------------------------------
# What's found
# ---------------------------------------------------------------------------


def test_finds_the_table():
    table = _table(REPLY)
    assert table.header == ("Plan", "Price", "Storage")
    assert table.rows == (("Free", "0", "5 GB"), ("Pro", "12", "100 GB"), ("Team", "30", "1 TB"))
    assert table.align == ("left", "right", "right")
    assert (table.start_line, table.end_line) == (3, 7)
    assert table.markdown == (
        "| Plan | Price | Storage |\n"
        "| :-- | --: | --: |\n"
        "| Free | 0 | 5 GB |\n"
        "| **Pro** | 12 | 100 GB |\n"
        "| *Team* | 30 | 1 TB |\n"
    )


def test_no_tables():
    assert extract_tables("") == []
    assert extract_tables("Just *text*, and a | pipe.\n") == []
    # (a delimiter row has to match the header row)
    assert extract_tables("| a | b |\n|---|\n| 1 | 2 |\n") == []


def test_every_alignment():
    table = _table("| a | b | c | d |\n|---|:--|:-:|--:|\n")
    assert table.align == (None, "left", "center", "right")


def test_tables_in_order():
    text = "| a |\n|---|\n| 1 |\n\ntext\n\n| b | c |\n|---|---|\n| 2 | 3 |\n"
    tables = extract_tables(text)
    assert [table.header for table in tables] == [("a",), ("b", "c")]
    assert [(table.start_line, table.end_line) for table in tables] == [(1, 3), (7, 9)]


def test_tables_in_containers():
    text = "> | a |\n> |---|\n> | 1 |\n\n- item\n\n  | b |\n  |---|\n  | 2 |\n"
    tables = extract_tables(text)
    assert [(table.header, table.rows) for table in tables] == [
        (("a",), (("1",),)),
        (("b",), (("2",),)),
    ]
    assert [(table.start_line, table.end_line) for table in tables] == [(1, 3), (7, 9)]
    # (the markers and indentation aren't in the Markdown)
    assert [table.markdown for table in tables] == [
        "| a |\n| --- |\n| 1 |\n",
        "| b |\n| --- |\n| 2 |\n",
    ]


def test_tables_in_footnotes_in_order():
    text = "See[^n].\n\n[^n]: Note:\n\n    | a |\n    |---|\n    | 1 |\n\n| b |\n|---|\n| 2 |\n"
    tables = extract_tables(text, footnotes=True)
    assert [(table.header, table.start_line) for table in tables] == [(("a",), 5), (("b",), 9)]


def test_table_under_a_paragraph():
    # (cmark gives the table the paragraph's first line, so the lines are worked out)
    table = _table("Line one\nline two\n| a | b |\n|---|---|\n| 1 | 2 |\n\nafter\n")
    assert (table.header, table.rows) == (("a", "b"), (("1", "2"),))
    assert (table.start_line, table.end_line) == (3, 5)
    table = _table("> intro\n> | a |\n> |---|\n")
    assert (table.start_line, table.end_line) == (2, 3)


def test_header_only_table():
    table = _table("Text\n\n| a | b |\n|---|---|\n")
    assert (table.header, table.rows, table.start_line, table.end_line) == (("a", "b"), (), 3, 4)


def test_crlf_line_endings():
    table = _table("intro\r\n\r\n| a |\r\n|---|\r\n| 1 |\r\n")
    assert (table.header, table.rows, table.start_line, table.end_line) == (("a",), (("1",),), 3, 5)


def test_rows_are_filled_out_and_cut_off():
    cells = _cells("| a | b |\n|---|---|\n| 1 |\n| 2 | 3 | 4 |\n")
    assert cells == [("a", "b"), ("1", ""), ("2", "3")]


def test_rows_without_outer_pipes():
    assert _cells("a | b\n--|--\n1 | 2\n") == [("a", "b"), ("1", "2")]


# ---------------------------------------------------------------------------
# The text of the cells
# ---------------------------------------------------------------------------


def test_text_without_formatting():
    text = (
        "| a | b | c |\n|---|---|---|\n"
        "| **bold** _em_ | [the docs](https://a.example \"t\") | ![a chart](c.png) |\n"
        "| `x = 1` | &amp; &lt;b&gt; | \\*not em\\* |\n"
    )
    assert _cells(text)[1:] == [
        ("bold em", "the docs", "a chart"),
        ("x = 1", "& <b>", "*not em*"),
    ]


def test_escaped_pipes():
    assert _cells("| a\\|b | `c\\|d` |\n|---|---|\n")[0] == ("a|b", "c|d")


def test_extension_nodes():
    text = "| a | b | c |\n|---|---|---|\n| ~~old~~ new | $x^2$ | www.example.com |\n"
    assert _cells(text, extensions=EXTENSIONS)[1] == ("old new", "x^2", "www.example.com")
    assert _cells(text)[1] == ("~~old~~ new", "$x^2$", "www.example.com")


def test_line_breaks_and_html():
    text = "| a | b |\n|---|---|\n| one<br>two<BR/>three<br /> | <span>x</span> <b>y</b> |\n"
    assert _cells(text)[1] == ("one\ntwo\nthree", "x y")


def test_footnote_references_are_left_out():
    text = "| a[^1] | b |\n|---|---|\n| **c**[^1] d | e |\n\n[^1]: A note.\n"
    table = _table(text, footnotes=True)
    assert [table.header, *table.rows] == [("a", "b"), ("c d", "e")]
    assert "[^" not in table.markdown


def test_table_extension_isnt_doubled():
    assert extract_tables(REPLY, extensions=["table"]) == extract_tables(REPLY)


def test_errors():
    with pytest.raises(TypeError):
        extract_tables(b"| a |\n|---|\n")
    with pytest.raises(ValueError, match="Unknown extension"):
        extract_tables(REPLY, extensions=["tables"])


def test_table_is_frozen_and_repr():
    table = _table(REPLY)
    with pytest.raises(dataclasses.FrozenInstanceError):
        table.header = ()
    assert repr(table).startswith("Table(header=('Plan', 'Price', 'Storage'), rows=(")
    assert "markdown" not in repr(table) and "_extensions" not in repr(table)


# ---------------------------------------------------------------------------
# The Markdown of a table
# ---------------------------------------------------------------------------


def test_markdown_keeps_formatting():
    text = "> | a | `b\\|c` |\n> |:-:|--:|\n> | **x** \\| y | [l](http://u 't') |\n"
    table = _table(text)
    assert table.markdown == '| a | `b\\|c` |\n| :-: | --: |\n| **x** \\| y | [l](http://u "t") |\n'


@pytest.mark.parametrize("footnotes", [False, True])
def test_markdown_reads_back_as_the_same_table(footnotes):
    n_tables = 0
    for text in FIXTURES:
        tables = extract_tables(text, extensions=EXTENSIONS, footnotes=footnotes)
        for table in tables:
            again = _table(table.markdown, extensions=EXTENSIONS)
            assert (again.header, again.rows) == (table.header, table.rows)
            assert again.align == table.align
            assert again.markdown == table.markdown
        if not footnotes:
            # (the table renders as the table in the document does)
            exts = ["table", *EXTENSIONS]
            html = [
                node.render_html(unsafe=True)
                for event, node in parse(text, extensions=exts).walk()
                if event == "enter" and node.type_string == "table"
            ]
            again = [markdown_to_html(t.markdown, extensions=exts, unsafe=True) for t in tables]
            assert again == html
        n_tables += len(tables)
    assert n_tables > 20


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def test_to_csv():
    csv = _table(REPLY).to_csv()
    assert csv == "Plan,Price,Storage\nFree,0,5 GB\nPro,12,100 GB\nTeam,30,1 TB\n"


def test_to_csv_quoting():
    text = '| a, b | "q" |\n|---|---|\n| one<br>two |  |\n'
    assert _table(text).to_csv() == '"a, b","""q"""\n"one\ntwo",\n'
    # (a row of one empty cell isn't an empty line)
    assert _table("| a |\n|---|\n|  |\n").to_csv() == 'a\n""\n'


# ---------------------------------------------------------------------------
# polars and pandas
# ---------------------------------------------------------------------------


def test_to_polars():
    pl = pytest.importorskip("polars")
    df = _table(REPLY).to_polars()
    assert df.columns == ["Plan", "Price", "Storage"]
    assert df.dtypes == [pl.String, pl.Int64, pl.String]
    assert df.rows() == [("Free", 0, "5 GB"), ("Pro", 12, "100 GB"), ("Team", 30, "1 TB")]


def test_to_polars_empty_cells_are_null():
    pl = pytest.importorskip("polars")
    df = _table("| a | b |\n|---|---|\n| 1 |  |\n|  | x |\n").to_polars()
    assert df.rows() == [(1, None), (None, "x")]
    df = _table("| a |\n|---|\n|  |\n| 1.5 |\n|  |\n").to_polars()
    assert df.dtypes == [pl.Float64]
    assert df.rows() == [(None,), (1.5,), (None,)]


def test_to_polars_arguments():
    pl = pytest.importorskip("polars")
    df = _table(REPLY).to_polars(schema_overrides={"Price": pl.String})
    assert df["Price"].to_list() == ["0", "12", "30"]
    df = _table("| a | a |  |\n|---|---|---|\n| 1 | 2 | 3 |\n").to_polars()
    assert df.columns == ["a", "a_duplicated_0", ""]


def test_to_polars_header_only():
    pytest.importorskip("polars")
    df = _table("| a | b |\n|---|---|\n").to_polars()
    assert (df.columns, df.height) == (["a", "b"], 0)


def test_to_pandas():
    pytest.importorskip("pandas")
    df = _table(REPLY).to_pandas()
    assert list(df.columns) == ["Plan", "Price", "Storage"]
    assert df["Price"].tolist() == [0, 12, 30]
    assert df["Price"].dtype.kind == "i"
    assert df["Plan"].tolist() == ["Free", "Pro", "Team"]


def test_to_pandas_missing_values_and_arguments():
    pytest.importorskip("pandas")
    table = _table("| a | b |\n|---|---|\n| 1 |  |\n| N/A | x |\n")
    df = table.to_pandas()
    assert df["a"].isna().tolist() == [False, True]
    assert df["b"].isna().tolist() == [True, False]
    df = table.to_pandas(dtype=str, keep_default_na=False)
    assert df.values.tolist() == [["1", ""], ["N/A", "x"]]


def test_missing_libraries(monkeypatch):
    table = _table(REPLY)
    monkeypatch.setitem(sys.modules, "polars", None)
    monkeypatch.setitem(sys.modules, "pandas", None)
    with pytest.raises(ImportError, match="pip install polars"):
        table.to_polars()
    with pytest.raises(ImportError, match="pip install pandas"):
        table.to_pandas()


def test_to_gt_needs_a_data_frame_library(monkeypatch):
    pytest.importorskip("great_tables")
    monkeypatch.setattr(Table, "to_polars", _no_library)
    monkeypatch.setattr(Table, "to_pandas", _no_library)
    with pytest.raises(ImportError, match="polars or pandas"):
        _table(REPLY).to_gt()


def _no_library(*args, **kwargs):
    raise ImportError("not installed")


def test_missing_great_tables(monkeypatch):
    monkeypatch.setitem(sys.modules, "great_tables", None)
    with pytest.raises(ImportError, match="pip install great_tables"):
        _table(REPLY).to_gt()


# ---------------------------------------------------------------------------
# Great Tables
# ---------------------------------------------------------------------------


def _gt_html(table, **kwargs):
    pytest.importorskip("great_tables")
    pytest.importorskip("polars")
    return table.to_gt(**kwargs).as_raw_html()


# (GT 1.x puts other attributes before `class`)
def _labels(html):
    pattern = r'<th [^>]*?class="gt_col_heading[^"]*? (gt_\w+)"[^>]*>(.*?)</th>'
    return re.findall(pattern, html, re.S)


def _body(html):
    return re.findall(r'<td [^>]*?class="gt_row (gt_\w+)"[^>]*>(.*?)</td>', html, re.S)


# The style and content of the body's cells (`""` for a cell without a style)
def _styled(html, tag="td"):
    pattern = rf'<{tag} (?:style="([^"]*)")?[^>]*?class="gt_row[^"]*"[^>]*>(.*?)</{tag}>'
    return re.findall(pattern, html, re.S)


def test_to_gt():
    html = _gt_html(_table(REPLY))
    assert _labels(html) == [("gt_left", "Plan"), ("gt_right", "Price"), ("gt_right", "Storage")]
    assert [content for _, content in _body(html)] == [
        "Free", "0", "5 GB",
        "Pro", "12", "100 GB",
        "Team", "30", "1 TB",
    ]  # fmt: skip
    assert {align for align, _ in _body(html)[1::3]} == {"gt_right"}
    assert _styled(html)[::3] == [
        ("", "Free"),
        ("font-weight: bold;", "Pro"),
        ("font-style: italic;", "Team"),
    ]


def test_to_gt_keeps_the_values():
    pytest.importorskip("polars")
    pytest.importorskip("great_tables")
    gt = _table("| n |\n|---|\n| **12** |\n| 3 |\n").to_gt()
    assert _styled(gt.as_raw_html()) == [("font-weight: bold;", "12"), ("", "3")]
    # (the column holds numbers, so GT's formatting methods work on it, and the bold stays)
    html = gt.fmt_number(columns="n", decimals=1).as_raw_html()
    assert _styled(html) == [("font-weight: bold;", "12.0"), ("", "3.0")]


def test_to_gt_styles_whole_cells():
    text = (
        "| a | b |\n|---|---|\n"
        "| ***x*** | `code` |\n"
        "| ~~old~~ | **`1 < 2`** |\n"
        "| **a & b** | **part** of it |\n"
        "| [**x**](https://example.com) | **x** *y* |\n"
    )
    html = _gt_html(_table(text, extensions=EXTENSIONS))
    assert _styled(html) == [
        ("font-style: italic;font-weight: bold;", "x"),
        ("font-family: monospace;", "code"),
        ("text-decoration: line-through;", "old"),
        ("font-family: monospace;font-weight: bold;", "1 &lt; 2"),
        ("font-weight: bold;", "a &amp; b"),
        # (a cell that's only partly formatted, or a link, is its HTML)
        ("", "<strong>part</strong> of it"),
        ("", '<a href="https://example.com"><strong>x</strong></a>'),
        ("", "<strong>x</strong> <em>y</em>"),
    ]


def test_to_gt_styles_survive_formatting():
    pytest.importorskip("polars")
    pytest.importorskip("great_tables")
    text = "| Plan | Price |\n|:--|--:|\n| **Pro** | **12** |\n| Team | *30* |\n| Max | [99](x) |\n"
    gt = _table(text).to_gt(rowname_col="Plan").fmt_currency(columns="Price")
    html = gt.as_raw_html()
    assert _styled(html, "th") == [("font-weight: bold;", "Pro"), ("", "Team"), ("", "Max")]
    # (the link is HTML, which the formatting method replaces)
    assert _styled(html) == [
        ("font-weight: bold;", "$12.00"),
        ("font-style: italic;", "$30.00"),
        ("", "$99.00"),
    ]


def test_to_gt_group_labels_keep_their_html():
    text = "| g | n |\n|---|---|\n| **Free** | 1 |\n| Paid | 2 |\n"
    html = _gt_html(_table(text), groupname_col="g")
    assert "<strong>Free</strong>" in html
    assert _styled(html) == [("", "1"), ("", "2")]


def test_to_gt_formatted_labels_and_names():
    text = "| `id` | a | a | | b<br>c |\n|---|---|---|---|---|\n| 1 | 2 | 3 | 4 | 5 |\n"
    labels = [label for _, label in _labels(_gt_html(_table(text)))]
    assert labels == ["<code>id</code>", "a", "a", "", "b<br />\nc"]


def test_to_gt_escapes_text_and_blanks_empty_cells():
    text = "| a | b |\n|---|---|\n| 1 &lt; 2 &amp; &lt;b&gt; |  |\n| one<br>two | ~~x~~ |\n"
    body = [content for _, content in _body(_gt_html(_table(text)))]
    assert body == ["1 &lt; 2 &amp; &lt;b&gt;", "", "one<br />\ntwo", "~~x~~"]
    body = _styled(_gt_html(_table(text, extensions=EXTENSIONS)))
    assert body[3] == ("text-decoration: line-through;", "x")


def test_to_gt_is_safe_by_default():
    text = "| a | b |\n|---|---|\n| <img src=x onerror=alert(1)> hi | [x](javascript:alert(1)) |\n"
    table = _table(text)
    body = [content for _, content in _body(_gt_html(table))]
    assert body == ["<!-- raw HTML omitted --> hi", '<a href="">x</a>']
    body = [content for _, content in _body(_gt_html(table, unsafe=True))]
    assert body == ["<img src=x onerror=alert(1)> hi", '<a href="javascript:alert(1)">x</a>']


def test_to_gt_reads_cells_as_cells():
    # (a cell's Markdown that would start an HTML block or a heading on its own line)
    text = "| a | b |\n|---|---|\n| <div>x | # y |\n"
    body = [content for _, content in _body(_gt_html(_table(text), unsafe=True))]
    assert body == ["<div>x", "# y"]


def test_to_gt_arguments():
    html = _gt_html(_table(REPLY), rowname_col="Plan", id="plans")
    assert 'id="plans"' in html
    assert _styled(html, "th") == [
        ("", "Free"),
        ("font-weight: bold;", "Pro"),
        ("font-style: italic;", "Team"),
    ]


def test_to_gt_with_pandas(monkeypatch):
    pytest.importorskip("pandas")
    pytest.importorskip("great_tables")
    monkeypatch.setattr(Table, "to_polars", _no_library)
    text = "| a | b |\n|:-:|---|\n| N/A | 1 |\n| **x** |  |\n"
    html = _table(text).to_gt().as_raw_html()
    # (`N/A` isn't missing, as in the polars DataFrame, and pandas makes `b` a float column)
    assert _body(html) == [
        ("gt_center", "N/A"),
        ("gt_right", "1.0"),
        ("gt_center", "x"),
        ("gt_right", ""),
    ]
