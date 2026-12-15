<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/posit-dev/multimark/main/assets/readme/hero.dark.svg">
    <img src="https://raw.githubusercontent.com/posit-dev/multimark/main/assets/readme/hero.light.svg" width="100%" alt="The multimark wordmark drawing itself in, stroke by stroke, over the tagline 'Fast Markdown rendering for Python, powered by cmark-gfm' and its six output formats: HTML, LaTeX, man, CommonMark, XML, and plain text.">
  </picture>
</p>

<p align="center">
<a href="https://pypi.org/project/multimark/"><img src="https://img.shields.io/pypi/v/multimark?logo=python&logoColor=white&color=orange" alt="PyPI"></a>
<a href="https://pypi.org/project/multimark/"><img src="https://img.shields.io/pypi/pyversions/multimark.svg" alt="Python versions"></a>
<a href="https://pypistats.org/packages/multimark"><img src="https://img.shields.io/pypi/dm/multimark" alt="Downloads"></a>
<a href="https://choosealicense.com/licenses/mit/"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License"></a>
<a href="https://github.com/posit-dev/multimark/actions/workflows/ci.yml"><img src="https://github.com/posit-dev/multimark/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
</p>

<p align="center">
  <a href="https://posit-dev.github.io/multimark/"><strong>Documentation</strong></a> ·
  <a href="https://posit-dev.github.io/multimark/user-guide/introduction.html">User Guide</a> ·
  <a href="https://posit-dev.github.io/multimark/reference/">API Reference</a> ·
  <a href="https://posit-dev.github.io/multimark/#one-source-six-destinations">Try it in your browser</a>
</p>

The **multimark** package has Python bindings to [cmark-gfm](https://github.com/github/cmark-gfm), the C reference implementation of [CommonMark](https://commonmark.org/) with GitHub Flavored Markdown extensions.

Renders Markdown to **HTML**, **LaTeX**, **groff man**, **XML**, **normalized CommonMark**, and **plain text**: all from a single, lightweight package.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/posit-dev/multimark/main/assets/readme/formats.dark.svg">
    <img src="https://raw.githubusercontent.com/posit-dev/multimark/main/assets/readme/formats.light.svg" width="100%" alt="One Markdown document, with a heading, bold and italic text, a task list, and TeX math, passing through a prism and fanning out to six cards: the same document as HTML, LaTeX, groff man, normalized CommonMark, XML, and plain text, each from its own markdown_to_ function.">
  </picture>
</p>

## Installation

```bash
pip install multimark
```

Wheels are available for Linux, macOS, and Windows (Python 3.9+). No system dependencies required.

## Quick Start

```python
from multimark import markdown_to_html, markdown_to_latex

html = markdown_to_html("**Hello**, *world*!")
# '<p><strong>Hello</strong>, <em>world</em>!</p>\n'

latex = markdown_to_latex("**Hello**, *world*!")
# '\\textbf{Hello}, \\emph{world}!\n'
```

## Renderers

| Function | Output Format |
|----------|---------------|
| `markdown_to_html()` | HTML |
| `markdown_to_latex()` | LaTeX |
| `markdown_to_man()` | groff man page |
| `markdown_to_commonmark()` | Normalized CommonMark |
| `markdown_to_plaintext()` | Readable plain text |
| `markdown_to_xml()` | XML (AST representation) |

```python
from multimark import markdown_to_plaintext

markdown_to_plaintext("**Hello**, *world*!")
# 'Hello, world!\n'
```

Plaintext output preserves list markers, code contents, and image descriptions,
but drops link destinations. GFM tables keep pipe syntax, task lists keep checkbox
markers, and strikethrough uses single tildes. Raw HTML blocks (including their
text) are omitted even with `unsafe=True`. Empty input returns `"\n"`.

## Options

Use named boolean keyword arguments for common settings:

```python
from multimark import markdown_to_html, markdown_to_latex

# Smart punctuation (curly quotes, em-dashes)
markdown_to_html('"Hello" -- world...', smart=True)
# '<p>\u201cHello\u201d \u2013 world\u2026</p>\n'

# Allow raw HTML passthrough (safe mode is the default)
markdown_to_html('<div>hi</div>', unsafe=True)
# '<div>hi</div>\n'

# Source position attributes
markdown_to_html('**Hello**', sourcepos=True)
# '<p data-sourcepos="1:1-1:9"><strong>Hello</strong></p>\n'

# Line wrapping (LaTeX, man, CommonMark, and plaintext renderers)
markdown_to_latex('**Hello**, *world*!', width=80)
# '\\textbf{Hello}, \\emph{world}!\n'

# Footnotes
markdown_to_html('Text[^1]\n\n[^1]: A footnote\n', footnotes=True)
# '<p>Text<sup class="footnote-ref">...</sup></p>\n<section class="footnotes">...\n'
```

Or compose flags with the `Options` bitmask:

```python
from multimark import markdown_to_html, Options

html = markdown_to_html(text, options=Options.SMART | Options.UNSAFE)
```

## GFM Extensions

Enable GitHub Flavored Markdown extensions by name:

```python
from multimark import markdown_to_html

# Tables
markdown_to_html('| A | B |\n|---|---|\n| 1 | 2 |\n', extensions=["table"])
# '<table>\n<thead>\n<tr>\n<th>A</th>\n<th>B</th>\n</tr>...\n'

# Strikethrough
markdown_to_html('~~deleted~~', extensions=["strikethrough"])
# '<p><del>deleted</del></p>\n'

# Multiple extensions
html = markdown_to_html(text, extensions=["table", "strikethrough", "autolink", "tasklist", "tagfilter"])
```

Available extensions: `table`, `strikethrough`, `autolink`, `tagfilter`, `tasklist`.

## TeX Math

The `math` extension (not part of GFM) recognizes `$...$` and `$$...$$` math with
Pandoc's delimiter rules, so dollar amounts like `$5` stay text. HTML output uses the
markup that MathJax and KaTeX look for:

```python
markdown_to_html("Euler: $e^{i\\pi} + 1 = 0$, costing $5", extensions=["math"])
# '<p>Euler: <span class="math inline">\\(e^{i\\pi} + 1 = 0\\)</span>, costing $5</p>\n'
```

To typeset the math when the HTML is made (as MathML, say), pass a function that turns
TeX into HTML:

```python
markdown_to_html("$x^2$", extensions=["math"], math_renderer=lambda tex, display: f"<code>{tex}</code>")
# '<p><code>x^2</code></p>\n'
```

LaTeX output uses `\(...\)` and `\[...\]`; the CommonMark, man, and plaintext renderers
keep the dollar delimiters.

## Markdown in LLM Apps

An LLM app handles Markdown at both ends: the documents it gives a model are often written in it,
and the model's replies nearly always are. multimark has tools for both, from chunking documents
for retrieval to showing a reply as it streams, keeping it safe, and taking its code and tables
out of it. The next four sections show a few, and the
[Markdown in LLM Apps](https://posit-dev.github.io/multimark/user-guide/llm-apps.html) guide goes
through them all.

## Streaming LLM Output

An LLM's reply arrives a piece at a time, and rendering the text so far shows its unfinished end
as raw markup. With `partial=True`, any renderer first closes what's left open, so a bold phrase,
a code span, a link, or a table shows properly while it's still being written:

```python
markdown_to_html("**Step 1:** run `pip install multi", partial=True)
# '<p><strong>Step 1:</strong> run <code>pip install multi</code></p>\n'
```

`heal()` does the same for the Markdown itself. Render the finished reply without `partial=True`.
The [Streaming LLM Output](https://posit-dev.github.io/multimark/user-guide/streaming.html) guide
has the details.

A reply can't always be trusted, either. A prompt injection can get a model to write an image
whose URL carries data from the conversation, and the browser sends it to that URL's server as
soon as the reply is shown. `url_filter=` decides where each link and image may point:

```python
# Keep links, but drop images (keeping their descriptions as text)
markdown_to_html(reply, url_filter=lambda url, image: None if image else url)
```

The [Security Considerations](https://posit-dev.github.io/multimark/user-guide/security.html)
guide shows how to allow only trusted hosts.

## Extracting Code

`extract_code()` takes the code blocks out of a reply by parsing it, so it gets right what a
regular expression tends to get wrong: code blocks in lists and block quotes, a four-backtick
fence holding a three-backtick one, `~~~` fences, and indented code.

````python
from multimark import extract_code

reply = """\
1. Install it:

   ```bash
   pip install multimark
   ```

2. Then render something:

   ```python
   from multimark import markdown_to_html
   ```
"""

[(block.lang, block.code) for block in extract_code(reply)]
# [('bash', 'pip install multimark\n'), ('python', 'from multimark import markdown_to_html\n')]
````

`lang="python"` gets only the Python, and each block's `closed` says whether its closing fence
was found (a reply that was cut off ends in a block that isn't). The command does the same with
`--extract-code`:

```bash
llm "Write a Python script that counts the words in a file" \
  | multimark --extract-code --lang python > count_words.py
```

The [Extracting Code Blocks](https://posit-dev.github.io/multimark/user-guide/extracting-code.html)
guide has the details.

## Chunking for RAG

`chunk_markdown()` splits a document into chunks for retrieval-augmented generation (RAG). Each
heading starts a chunk, and each chunk records the headings it's under. Since the headings are
found by parsing, a `#` comment in a code block isn't mistaken for one:

````python
from multimark import chunk_markdown

doc = """\
# Deploying

## Installing

Install the app and a server for it:

```bash
# in a fresh virtual environment
pip install myapp gunicorn
```

## Configuring

Settings are read from `config.toml`.
"""

[(chunk.headings, chunk.start_line) for chunk in chunk_markdown(doc)]
# [(('Deploying', 'Installing'), 5), (('Deploying', 'Configuring'), 14)]
````

With `max_length=`, a section that's longer is cut between its blocks (and between the items of a
list that's too long), so a paragraph, code block, or table is never cut in two. `length=` takes
the function that measures a chunk, like a token count from your model's tokenizer. Each chunk's
`text` is a slice of the document, and its line numbers and indices lead back to where it came
from. The [Chunking for RAG](https://posit-dev.github.io/multimark/user-guide/chunking.html)
guide has the details.

## Extracting Tables

`extract_tables()` gets the GFM tables out of a document, such as an LLM's reply, with each
cell's text, without its formatting. Since the tables are found by parsing, so are the ones in
block quotes and list items, and a `\|` in a cell stays in the cell:

```python
from multimark import extract_tables

reply = """\
The two plans compare like this:

| Plan    | Price | Storage |
|:--------|------:|--------:|
| Free    |     0 |    5 GB |
| **Pro** |    12 |  100 GB |
"""

table = extract_tables(reply)[0]
table.header, table.rows
# (('Plan', 'Price', 'Storage'), (('Free', '0', '5 GB'), ('Pro', '12', '100 GB')))
```

`table.to_polars()` and `table.to_pandas()` make it a DataFrame, whose `Price` column holds
numbers, and `table.to_gt()` makes it a [Great Tables](https://posit-dev.github.io/great-tables/)
table that keeps the columns' alignment and the cells' formatting, ready for GT's methods, like
`.fmt_currency(columns="Price")`. While a reply streams in, `extract_tables(text, partial=True)`
says which tables are `complete`, and a `<!-- gt: ... -->` comment next to a table is its
`directive`, which Great Tables reads to give the table its title, spanners, groups and notes.
The [Extracting Tables](https://posit-dev.github.io/multimark/user-guide/extracting-tables.html)
guide has the details.

## All Renderer Parameters

Every renderer accepts:

- **`text`**: Markdown string
- **`options`**: raw bitmask (default `0`)
- **`extensions`**: list of extension names (default `()`)
- **`smart`**: smart punctuation
- **`hardbreaks`**: render soft breaks as `<br>`
- **`unsafe`**: allow raw HTML (no effect on plaintext output)
- **`normalize`**: no effect, kept for compatibility (cmark-gfm always merges adjacent text nodes)
- **`footnotes`**: enable footnote syntax
- **`url_filter`**: a function that keeps, rewrites, or drops each link and image URL
- **`partial`**: close what a partial document leaves open, for streaming

Additional parameters:

- **`sourcepos`**: Source position attributes (HTML and XML only)
- **`width`**: Line wrap column (LaTeX, man, CommonMark, and plaintext only; `0` = no wrap)

For plaintext, `hardbreaks=True` disables width-based wrapping. With `width=0`,
soft line breaks are preserved; a positive width reflows them as spaces before
wrapping. Output whitespace and trailing newlines are retained.

## Parsing and the AST

`parse()` hands you the tree that cmark-gfm builds, and `walk()` visits every node in it,
entering each one in turn (and exiting each container node once it's been through its children).

```python
from multimark import parse, NodeType

doc = parse("# Hello, *world*\n\nA [link](https://x.org) and `code`.")

for event, node in doc.walk():
    if event == "enter" and node.type == NodeType.LINK:
        node.url = "https://example.org"

doc.render_html()
# '<h1>Hello, <em>world</em></h1>\n<p>A <a href="https://example.org">link</a> and <code>code</code>.</p>\n'
```

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/posit-dev/multimark/main/assets/readme/tree.dark.svg">
    <img src="https://raw.githubusercontent.com/posit-dev/multimark/main/assets/readme/tree.light.svg" width="100%" alt="The tree parse() builds for a short document, a heading and a paragraph with text, emphasis, a link, and inline code, with each node's source position. A marker walks it node by node while a console prints walk()'s events: enter document, enter heading, and so on, through exit paragraph and exit document.">
  </picture>
</p>

Every node knows where it came from in the source, can be changed in place (as the link's
`url` is above) or moved, and can be rendered on its own: `doc.first_child.render_latex()`
gives `'\\section{Hello, \\emph{world}}\n'`. The
[Parsing and AST](https://posit-dev.github.io/multimark/user-guide/parsing-and-ast.html)
guide has the rest.

The tree also comes as JSON, in the [mdast](https://github.com/syntax-tree/mdast) format that
remark and the rest of the unified ecosystem use, so a JavaScript front end or a tool-calling
pipeline can take it as it is:

```python
from multimark import markdown_to_json

markdown_to_json("# Hello, *world*")
# '{"type":"root","children":[{"type":"heading","depth":1,"children":[{"type":"text","value":"Hello, "},{"type":"emphasis","children":[{"type":"text","value":"world"}]}]}]}'
```

`doc.to_dict()` gives a tree as Python dicts and lists, and `multimark --to json` writes the JSON
on the command line. As with the renderers, raw HTML and dangerous URLs are left out unless
`unsafe=True`. The [JSON and mdast](https://posit-dev.github.io/multimark/user-guide/json-ast.html)
guide shows how to render the tree in the browser with remark's plugins.

## Why multimark?

Several Python packages wrap cmark or provide CommonMark parsing. Here's how they compare:

| | **multimark** | **[cmarkgfm](https://github.com/theacodes/cmarkgfm)** | **[commonmark.py](https://github.com/readthedocs/commonmark.py)** |
|---|---|---|---|
| Engine | cmark-gfm (C, vendored) | cmark-gfm (C, vendored) | Pure Python |
| Output formats | HTML, LaTeX, man, XML, CommonMark, plaintext | HTML only | HTML only |
| GFM extensions | ✓ | ✓ | ✗ |
| Safe by default | ✓ | ✓ | ✗ |
| Convenience kwargs | `smart=True`, `unsafe=True`, etc. | Raw bitmask only | N/A |
| Performance | **Fastest** (14% faster than cmarkgfm) | Fast | ~31× slower |
| Maintained | Active (2026) | Active (2025) | Unmaintained (2019) |

multimark uses the same battle-tested C library as `cmarkgfm` but exposes all six of cmark's output formats (not just HTML). The API is designed around keyword arguments rather than opaque bitmasks, and unsafe content is blocked by default so the safe choice requires no extra configuration.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/posit-dev/multimark/main/assets/readme/race.dark.svg">
    <img src="https://raw.githubusercontent.com/posit-dev/multimark/main/assets/readme/race.light.svg" width="100%" alt="A race to render a 4,450-byte Markdown document to HTML, slowed down 2,000 times. Mean times over 1,000 runs: multimark 98.6 µs (fastest), cmarkgfm 114.3 µs (1.2×), mistune 1.77 ms (18×), commonmark.py 3.02 ms (31×), and markdown-it-py 3.03 ms (31×).">
  </picture>
</p>

Thanks to extension pointer caching and reduced Python-side overhead, multimark is the **fastest Python Markdown-to-HTML library**. Take a look at the [benchmarks](https://posit-dev.github.io/multimark/user-guide/performance.html) for more detail on this.

## License

MIT and BSD-2-Clause (`cmark-gfm`).
