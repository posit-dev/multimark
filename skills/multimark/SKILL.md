---
name: multimark
description: >
  Python bindings to cmark-gfm: CommonMark/GFM parsing and rendering
  (HTML, LaTeX, man, XML, CommonMark, plain text, mdast JSON), plus tools
  for LLM apps: rendering a streaming reply with partial=True or heal(),
  and getting the tables (extract_tables(), Table.to_gt()) and code blocks
  (extract_code()) out of a reply. Use when writing Python code that
  converts, parses, heals, chunks, or extracts from Markdown with the
  multimark package.
license: MIT
compatibility: Requires Python >=3.9.
---

# multimark

Fast Python bindings to the cmark-gfm C library for parsing CommonMark and
GitHub Flavored Markdown (GFM) into HTML, LaTeX, groff man pages, XML, plain
text, mdast JSON, or normalized CommonMark. It also has the pieces an LLM app
needs around them: healing a reply that's still streaming in, taking the
tables and code out of a reply, and chunking documents for retrieval.

## Installation

```bash
pip install multimark
```

## Decision Table

| Need | Use |
|------|-----|
| Convert Markdown to HTML | `markdown_to_html(text)` |
| Convert Markdown to LaTeX | `markdown_to_latex(text)` |
| Convert Markdown to groff man page | `markdown_to_man(text)` |
| Convert Markdown to XML AST | `markdown_to_xml(text)` |
| Convert Markdown to plain text (embeddings, token counts) | `markdown_to_plaintext(text)` |
| Convert Markdown to an mdast JSON tree (remark, a JS front end) | `markdown_to_json(text)` |
| Normalize/reformat Markdown | `markdown_to_commonmark(text)` |
| Render many documents in one call | `markdown_to_html_batch(texts, workers=4)` |
| Enable GFM tables | `markdown_to_html(text, extensions=["table"])` |
| Enable strikethrough | `markdown_to_html(text, extensions=["strikethrough"])` |
| Enable autolinks | `markdown_to_html(text, extensions=["autolink"])` |
| Enable task lists | `markdown_to_html(text, extensions=["tasklist"])` |
| Enable TeX math (`$...$`, `$$...$$`) | `markdown_to_html(text, extensions=["math"])` |
| Typeset TeX math yourself (e.g., as MathML) | `markdown_to_html(text, extensions=["math"], math_renderer=fn)`, where `fn(tex, display)` returns HTML |
| Render an LLM reply that's still streaming in | `markdown_to_html(text_so_far, partial=True)` |
| Heal a partial reply without rendering it | `heal(text_so_far, extensions=[...])` |
| Drop images or untrusted links from a reply | `markdown_to_html(text, url_filter=fn)`, where `fn(url, image)` returns a URL or `None` |
| Get the tables out of a reply | `extract_tables(text)` |
| Make a table a DataFrame or CSV | `table.to_polars()`, `table.to_pandas()`, `table.to_csv()` |
| Make a table a Great Tables table | `table.to_gt()` |
| Know which tables of a streaming reply are finished | `extract_tables(text_so_far, partial=True)`, then `table.complete` |
| Get the code blocks out of a reply | `extract_code(text, lang="python")` |
| Split a document into sections for retrieval (RAG) | `chunk_markdown(text, max_length=2000)` |
| Walk or edit the syntax tree | `parse(text)`, then `node.walk()` |
| Feed a document to the parser in pieces | `Parser()`, then `feed()` and `finish()` |
| Combine multiple options | `markdown_to_html(text, options=Options.SMART \| Options.UNSAFE)` |
| Check bundled cmark-gfm version | `cmark_version()` |

## API

All renderer functions share the same signature pattern:

```python
from multimark import markdown_to_html, markdown_to_latex, markdown_to_man, markdown_to_xml, markdown_to_commonmark

# Basic usage: all renderers accept the same keyword arguments
html = markdown_to_html(text, smart=True, unsafe=True, extensions=["table", "autolink"])
```

### Common keyword arguments (all renderers)

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `hardbreaks` | `bool` | `False` | Render soft newlines as `<br />` |
| `smart` | `bool` | `False` | Typographic quotes, en/em-dashes, ellipses |
| `normalize` | `bool` | `False` | Consolidate adjacent text nodes |
| `sourcepos` | `bool` | `False` | Add source position attributes (HTML/XML only) |
| `unsafe` | `bool` | `False` | Allow raw HTML passthrough and dangerous URLs |
| `footnotes` | `bool` | `False` | Enable `[^label]` footnote syntax |
| `extensions` | `Sequence[str]` | `()` | Extensions to enable |
| `options` | `int` | `0` | Bitmask of `Options` flags |
| `url_filter` | `Callable[[str, bool], str \| None]` | `None` | Called as `url_filter(url, image)` for each link and image; return the URL to use, or `None` to drop it |
| `partial` | `bool` | `False` | Heal the text first, as `heal()` does (for a reply that's still arriving) |

### Additional parameters

| Parameter | Renderers | Default | Description |
|-----------|-----------|---------|-------------|
| `width` | LaTeX, man, CommonMark, plain text | `0` | Line wrap column (0 = no wrapping) |
| `math_renderer` | HTML | `None` | Called as `math_renderer(tex, display)`; returns the HTML for a math node (needs `extensions=["math"]`) |
| `indent` | JSON | `None` | Indentation of the JSON (`None` = one line) |
| `workers` | HTML batch | `None` | Threads to render across (the GIL is released) |

### Options bitmask

```python
from multimark import Options

# Combine flags with |
opts = Options.SMART | Options.UNSAFE | Options.FOOTNOTES

# GFM-specific flags (no keyword shortcut)
opts = Options.GITHUB_PRE_LANG | Options.STRIKETHROUGH_DOUBLE_TILDE | Options.LIBERAL_HTML_TAG
```

### Valid extensions

The only valid extension names are the GFM extensions `"table"`, `"strikethrough"`, `"autolink"`, `"tagfilter"`, `"tasklist"`, plus `"math"` (TeX math with Pandoc's `$` rules; not part of GFM).

## Streaming Replies

While an LLM's reply streams in, each render of the text so far shows its unfinished end as it stands: `**bold` keeps its asterisks, an opening code fence turns everything after it into code, and a table doesn't show until its delimiter row arrives. Render the text so far with `partial=True` after each chunk, and the finished reply once more without it:

```python
from multimark import markdown_to_html

EXTENSIONS = ["table", "strikethrough"]

reply = ""
for chunk in stream:
    reply += chunk
    show(markdown_to_html(reply, extensions=EXTENSIONS, partial=True))

show(markdown_to_html(reply, extensions=EXTENSIONS))
```

`heal()` does the healing on its own and returns Markdown, for when something other than a multimark renderer displays the text (a browser-side renderer, say, or `parse()`):

```python
from multimark import heal

heal("Here's **the plan: run `pip ins")
#> "Here's **the plan: run `pip ins`**"

heal("| Name | Score |", extensions=["table"])
#> '| Name | Score |\n|---|---|'
```

Only the last block is changed, and only at its end: emphasis, strikethrough, inline code, and `$$` math are closed; a link whose URL is still arriving gets an empty one; an image or footnote reference is held back until it's complete; a table's header row gets a delimiter row; a line of only block markers (`-`, `>`, `#`) is held back. Text that's complete, or that ends in a blank line, comes back unchanged.

## Extracting Tables

`extract_tables()` finds the GFM tables the way a renderer does, by parsing (so it finds tables in block quotes and list items, rows without outer pipes, and `\|` in a cell), and returns a `Table` for each one, in order. It always parses with the `"table"` extension; `extensions=` is for the others (with `"strikethrough"`, `~~old~~` in a cell is the text `old`).

```python
from multimark import extract_tables

reply = """\
Here's how the plans compare:

| Plan     | Price | Storage |
|:---------|------:|--------:|
| Free     |     0 |    5 GB |
| **Pro**  |    12 |  100 GB |
"""

table = extract_tables(reply)[0]
table.header  #> ('Plan', 'Price', 'Storage')
table.rows    #> (('Free', '0', '5 GB'), ('Pro', '12', '100 GB'))
table.align   #> ('left', 'right', 'right')
```

| `Table` attribute | What it holds |
|-------------------|---------------|
| `header` | The text of the header cells |
| `rows` | The text of the cells in each row (every row has a cell for each column) |
| `align` | Each column's alignment: `"left"`, `"center"`, `"right"`, or `None` |
| `markdown` | The table as Markdown, standing on its own (without `>` markers or list indentation) |
| `start_line`, `end_line` | The lines (1-based) of the header row and the last row |
| `directive` | The body of a `<!-- gt: ... -->` comment next to the table, or `None` |
| `complete` | Whether the table is finished (`False` only with `partial=True`) |

A cell's text has no formatting: `**Pro**` is `Pro`, a link is its text, an image is its alt text, inline code is its code, and `<br>` is `\n`.

| Method | Returns |
|--------|---------|
| `to_csv()` | The table as CSV, header first |
| `to_polars(**kwargs)` | A polars DataFrame, via `polars.read_csv(**kwargs)`, so columns get types |
| `to_pandas(**kwargs)` | A pandas DataFrame, via `pandas.read_csv(**kwargs)` |
| `to_gt(*, unsafe=False, directive=True, **kwargs)` | A Great Tables `GT`, keeping the columns' alignment and the cells' formatting; `**kwargs` go to `GT()` (e.g., `rowname_col=`) |

```python
(
    table.to_gt()
    .tab_header(title="Plans")
    .fmt_currency(columns="Price", decimals=0)
)
```

### Tables in a streaming reply

With `partial=True`, the text is healed first (so a table shows from its header row) and each table says whether it's `complete`. A table is finished once the block after it has started (a blank line, a heading, or a list ends it). Use this to show each finished table as a Great Tables table while the rest of the reply streams:

```python
for table in extract_tables(reply_so_far, partial=True):
    if table.complete:
        show(table.to_gt())
```

### Directives from Great Tables

Great Tables' `as_markdown(directives=True)` writes a `<!-- gt: {...} -->` comment right before a table, holding what a Markdown table can't show (title, spanners, row groups, footnotes, source notes) as JSON. The comment doesn't render. `extract_tables()` gives its body as `table.directive`, and `to_gt()` hands such a table to Great Tables' `GT.from_markdown()`, which rebuilds the table it describes. multimark doesn't read the directive itself. Pass `to_gt(directive=False)` to ignore it.

## Other Extractors and Tools

```python
from multimark import extract_code, chunk_markdown, parse, NodeType

# Code blocks, optionally only some languages (compared without regard to case)
blocks = extract_code(reply, lang=["python", "py"])
[(b.lang, b.code, b.closed) for b in blocks]

# Sections for retrieval, each with the headings it's under
for chunk in chunk_markdown(doc, max_length=2000):
    chunk.headings, chunk.text, chunk.start_line

# The tree: every link a reply cites
[node.url for event, node in parse(reply).walk()
 if event == "enter" and node.type == NodeType.LINK]
```

- `CodeBlock` has `code`, `lang`, `info`, `start_line`, `end_line`, `fenced`, and `closed` (`False` for a fence that never closes, as in a reply that was cut off).
- `Chunk` has `text`, `headings`, `start_line`, `end_line`, and the character offsets `start` and `end`. Pass `length=` to measure in tokens rather than characters (`lambda text: len(encoding.encode(text))`).

## Gotchas

1. The module name is `multimark`, not `multi-mark` or `multi_mark`.
2. Raw HTML is **stripped by default** (replaced with `<!-- raw HTML omitted -->`). You must pass `unsafe=True` to allow HTML passthrough.
3. The `extensions` parameter takes a **sequence of strings**, not a single string. Use `extensions=["table"]`, never `extensions="table"`.
4. The `sourcepos` parameter is silently ignored by `markdown_to_latex()` and `markdown_to_man()` (it only affects HTML and XML output).
5. `Options` flags and keyword arguments are merged via OR. `markdown_to_html(text, smart=True, options=Options.UNSAFE)` means `SMART | UNSAFE`.
6. Passing an invalid extension name raises `ValueError`, not `KeyError`.
7. All renderers return `str`, never `bytes`. Input must also be `str`.
8. The `width` parameter is not available on `markdown_to_html()` or `markdown_to_xml()`.
9. `partial=True` and `heal()` are only for renders made while the text is still arriving. Render the finished reply without them: healing holds back a trailing `*` or `[` that may be about to open something, so `"The answer is 2*"` would lose its asterisk.
10. `heal()` only heals what its `extensions=` enable: pass `"table"` for tables, `"strikethrough"` for `~~`, and `"math"` for `$$`, matching the extensions you'll render with. (`partial=True` uses the renderer's own extensions.)
11. `Table.to_polars()`, `to_pandas()`, and `to_gt()` need polars, pandas, and great_tables installed; none is a dependency of multimark. `to_gt()` uses polars, or pandas if polars is missing.
12. `to_gt()` leaves out raw HTML (except `<br>`) and dangerous URLs in cells unless `unsafe=True`. Keep the default for tables from an LLM or a user.
13. Following a directive needs a Great Tables new enough to have `GT.from_markdown()`; with an older one, `to_gt()` warns and builds the table without it.
14. `url_filter=` and `math_renderer=` aren't taken by `markdown_to_html_batch()`. `math_renderer=` needs `"math"` in `extensions=` or it raises `ValueError`.
15. A `url_filter` must return a `str` or `None`; anything else raises `TypeError`.

## CLI

The package provides a `multimark` command (built with Click):

```bash
# Markdown from stdin to HTML on stdout (default)
echo "# Hello" | multimark

# File to HTML
multimark README.md

# Choose output format
multimark --to latex README.md
multimark --to plaintext README.md
multimark --to json README.md
multimark --to commonmark README.md

# Write to a file, or each FILE to its own file in a directory
multimark -o output.html README.md
multimark -d site/ docs/*.md

# A complete HTML page, with a stylesheet
multimark --standalone --css style.css README.md

# Enable GFM extensions (repeatable -e flag)
multimark -e table -e strikethrough README.md

# Heal a reply that was cut off before rendering it
llm "Compare three plans" | multimark --partial -e table

# Write the code from a reply's code blocks instead of rendering
llm "Write a script that counts words" | multimark --extract-code --lang python > count.py

# Version
multimark --version
```

### CLI Options Reference

| Option | Short | Description |
|--------|-------|-------------|
| `--to FORMAT` | `-t` | Output format: `html` (default), `latex`, `man`, `commonmark`, `xml`, `plaintext`, `json` |
| `--output FILE` | `-o` | Write to FILE instead of stdout |
| `--output-dir DIR` | `-d` | Write each FILE's output to its own file in DIR (`a.md` to `a.html`) |
| `--standalone` | `-s` | Write a complete HTML page, titled with the first level-1 heading (html only) |
| `--css URL` | | With `--standalone`, link this stylesheet (repeatable) |
| `--extension EXT` | `-e` | Enable an extension (repeatable) |
| `--smart` | | Typographic quotes, dashes, ellipses |
| `--unsafe` | | Allow raw HTML and dangerous URLs |
| `--hardbreaks` | | Render soft newlines as hard line breaks |
| `--sourcepos` | | Add source position attributes (html/xml only) |
| `--footnotes` | | Enable footnote parsing |
| `--width N` | | Wrap at column N (latex/man/commonmark/plaintext only; 0 = no wrap) |
| `--partial` | | Heal the end of a partial document before rendering |
| `--extract-code` | | Write the code in the code blocks instead (exits 1 if there are none) |
| `--lang LANG` | | With `--extract-code`, only take blocks in this language (repeatable) |
| `--version` | | Show version and exit |
| `--help` | | Show help and exit |

## Best Practices

- Prefer keyword arguments (`smart=True`) over the `Options` bitmask for common flags.
- Use the `Options` bitmask only for GFM-specific flags that lack keyword shortcuts (`GITHUB_PRE_LANG`, `STRIKETHROUGH_DOUBLE_TILDE`, `LIBERAL_HTML_TAG`).
- Enable only the GFM extensions you need: each adds parsing overhead.
- For security-sensitive contexts, never set `unsafe=True`. The default safe mode strips all raw HTML.
- For LLM replies, also pass a `url_filter` that drops images (`lambda url, image: None if image else url`) or keeps only trusted hosts: an image loads as soon as the reply is shown, which is how a prompt injection gets data out of a chat.
- Use `extract_tables()` and `extract_code()` rather than regular expressions to take data out of a reply; they find what a renderer would show.
- Re-rendering the whole reply with `partial=True` after each chunk is fast enough (a fraction of a millisecond for a few kilobytes) and simpler than rendering incrementally.
- The library is thread-safe: you can call renderers from multiple threads concurrently.

## Resources

- [Full documentation](https://posit-dev.github.io/multimark/)
- [Streaming LLM Output](https://posit-dev.github.io/multimark/user-guide/streaming.html)
- [Extracting Tables](https://posit-dev.github.io/multimark/user-guide/extracting-tables.html)
- [llms.txt](https://posit-dev.github.io/multimark/llms.txt): Indexed API reference for LLMs
- [llms-full.txt](https://posit-dev.github.io/multimark/llms-full.txt): Comprehensive documentation for LLMs
