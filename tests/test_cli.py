import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from multimark._cli import RENDERERS, SUFFIXES, main
from multimark import __version__, markdown_to_html


@pytest.fixture
def runner():
    return CliRunner()


class TestBasicConversion:
    def test_stdin_to_html(self, runner):
        result = runner.invoke(main, input="# Hello\n")
        assert result.exit_code == 0
        assert "<h1>Hello</h1>" in result.output

    def test_file_argument(self, runner, tmp_path):
        md_file = tmp_path / "test.md"
        md_file.write_text("**bold**\n")
        result = runner.invoke(main, [str(md_file)])
        assert result.exit_code == 0
        assert "<strong>bold</strong>" in result.output

    def test_output_to_file(self, runner, tmp_path):
        out_file = tmp_path / "out.html"
        result = runner.invoke(main, ["-o", str(out_file)], input="*italic*\n")
        assert result.exit_code == 0
        assert "<em>italic</em>" in out_file.read_text()


class TestOutputFormats:
    def test_html(self, runner):
        result = runner.invoke(main, ["--to", "html"], input="# Title\n")
        assert result.exit_code == 0
        assert "<h1>Title</h1>" in result.output

    def test_latex(self, runner):
        result = runner.invoke(main, ["--to", "latex"], input="# Title\n")
        assert result.exit_code == 0
        assert "\\section{Title}" in result.output

    def test_man(self, runner):
        result = runner.invoke(main, ["--to", "man"], input="# Title\n")
        assert result.exit_code == 0
        assert ".SH" in result.output

    def test_commonmark(self, runner):
        result = runner.invoke(main, ["--to", "commonmark"], input="*italic*\n")
        assert result.exit_code == 0
        assert "*italic*" in result.output

    def test_xml(self, runner):
        result = runner.invoke(main, ["--to", "xml"], input="hello\n")
        assert result.exit_code == 0
        assert "<?xml" in result.output
        assert "<text" in result.output

    def test_plaintext(self, runner):
        result = runner.invoke(main, ["--to", "plaintext"], input="# **Title**\n")
        assert result.exit_code == 0
        assert result.output == "Title\n"

    def test_json(self, runner):
        result = runner.invoke(main, ["--to", "json"], input="# Title\n")
        assert result.exit_code == 0
        assert result.output == (
            '{"type":"root","children":[{"type":"heading","depth":1,'
            '"children":[{"type":"text","value":"Title"}]}]}\n'
        )


class TestOptions:
    def test_smart(self, runner):
        result = runner.invoke(main, ["--smart"], input='"Hello" -- world\n')
        assert result.exit_code == 0
        assert "\u201c" in result.output  # curly open quote
        assert "\u2013" in result.output  # en-dash

    def test_unsafe(self, runner):
        result = runner.invoke(main, ["--unsafe"], input="<div>raw</div>\n")
        assert result.exit_code == 0
        assert "<div>raw</div>" in result.output

    def test_safe_by_default(self, runner):
        result = runner.invoke(main, input="<script>alert('x')</script>\n")
        assert result.exit_code == 0
        assert "<script>" not in result.output

    def test_hardbreaks(self, runner):
        result = runner.invoke(main, ["--hardbreaks"], input="line1\nline2\n")
        assert result.exit_code == 0
        assert "<br />" in result.output

    def test_sourcepos_html(self, runner):
        result = runner.invoke(main, ["--sourcepos"], input="hello\n")
        assert result.exit_code == 0
        assert "data-sourcepos" in result.output

    def test_sourcepos_xml(self, runner):
        result = runner.invoke(main, ["--to", "xml", "--sourcepos"], input="hello\n")
        assert result.exit_code == 0
        assert 'sourcepos="' in result.output

    def test_sourcepos_ignored_for_latex(self, runner):
        result = runner.invoke(main, ["--to", "latex", "--sourcepos"], input="# Hi\n")
        assert result.exit_code == 0
        assert "\\section{Hi}" in result.output

    def test_footnotes(self, runner):
        md = "Text[^1]\n\n[^1]: A footnote.\n"
        result = runner.invoke(main, ["--footnotes"], input=md)
        assert result.exit_code == 0
        assert "footnote" in result.output.lower()

    def test_partial(self, runner):
        result = runner.invoke(main, ["--partial"], input="Run **`pip install multi")
        assert result.exit_code == 0
        assert result.output == "<p>Run <strong><code>pip install multi</code></strong></p>\n"

    def test_partial_off_by_default(self, runner):
        result = runner.invoke(main, input="Run **`pip install multi")
        assert result.exit_code == 0
        assert result.output == "<p>Run **`pip install multi</p>\n"

    @pytest.mark.parametrize("format", list(RENDERERS))
    def test_partial_every_format(self, runner, format):
        md = "| Plan | Price |\n|---|---:|\n| Pro | **12"
        result = runner.invoke(main, ["--to", format, "-e", "table", "--partial"], input=md)
        assert result.exit_code == 0
        expected = RENDERERS[format](md, extensions=["table"], partial=True)
        assert expected != RENDERERS[format](md, extensions=["table"])
        assert result.output == (expected + "\n" if format == "json" else expected)


class TestExtensions:
    def test_table(self, runner):
        md = "| A | B |\n|---|---|\n| 1 | 2 |\n"
        result = runner.invoke(main, ["-e", "table"], input=md)
        assert result.exit_code == 0
        assert "<table>" in result.output

    def test_strikethrough(self, runner):
        result = runner.invoke(main, ["-e", "strikethrough"], input="~~del~~\n")
        assert result.exit_code == 0
        assert "<del>del</del>" in result.output

    def test_autolink(self, runner):
        result = runner.invoke(main, ["-e", "autolink"], input="Visit https://example.com\n")
        assert result.exit_code == 0
        assert 'href="https://example.com"' in result.output

    def test_multiple_extensions(self, runner):
        md = "~~del~~\n\n| A |\n|---|\n| 1 |\n"
        result = runner.invoke(main, ["-e", "strikethrough", "-e", "table"], input=md)
        assert result.exit_code == 0
        assert "<del>" in result.output
        assert "<table>" in result.output


class TestMetadata:
    def test_version(self, runner):
        result = runner.invoke(main, ["--version"])
        assert result.exit_code == 0
        assert __version__ in result.output

    def test_help(self, runner):
        result = runner.invoke(main, ["--help"])
        assert result.exit_code == 0
        assert "Convert CommonMark/GFM" in result.output
        assert "--to" in result.output


class TestWidth:
    def test_width_plaintext(self, runner):
        result = runner.invoke(
            main, ["--to", "plaintext", "--width", "40"], input="word " * 50
        )
        assert result.exit_code == 0
        lines = result.output.splitlines()
        assert len(lines) > 1
        assert all(len(line) <= 40 for line in lines)

    def test_width_latex(self, runner):
        long_text = "word " * 50 + "\n"
        result = runner.invoke(main, ["--to", "latex", "--width", "40"], input=long_text)
        assert result.exit_code == 0
        content_lines = [l for l in result.output.split("\n") if "word" in l]
        assert all(len(l) <= 40 for l in content_lines)

    def test_width_man(self, runner):
        long_text = "word " * 50 + "\n"
        result = runner.invoke(main, ["--to", "man", "--width", "60"], input=long_text)
        assert result.exit_code == 0
        content_lines = [l for l in result.output.split("\n") if "word" in l]
        assert all(len(l) <= 60 for l in content_lines)

    def test_width_commonmark(self, runner):
        long_text = "word " * 50 + "\n"
        result = runner.invoke(main, ["--to", "commonmark", "--width", "72"], input=long_text)
        assert result.exit_code == 0
        content_lines = [l for l in result.output.split("\n") if "word" in l]
        assert all(len(l) <= 72 for l in content_lines)

    def test_width_ignored_for_html(self, runner):
        result = runner.invoke(main, ["--to", "html", "--width", "40"], input="hello\n")
        assert result.exit_code == 0
        assert "<p>hello</p>" in result.output

    def test_width_default_no_wrap(self, runner):
        long_text = "word " * 50 + "\n"
        result = runner.invoke(main, ["--to", "latex"], input=long_text)
        assert result.exit_code == 0
        content_lines = [l for l in result.output.split("\n") if "word" in l]
        assert any(len(l) > 80 for l in content_lines)


CODE_REPLY = """\
Install it:

```bash
pip install multimark
```

Then:

> ```Python
> print("hi")
> ```

```python
print("bye")
```
"""


@pytest.fixture
def split_runner():
    # A runner that keeps stderr apart (Click 8.2 always does, and dropped `mix_stderr`)
    try:
        return CliRunner(mix_stderr=False)
    except TypeError:
        return CliRunner()


class TestExtractCode:
    def test_all_blocks(self, runner):
        result = runner.invoke(main, ["--extract-code"], input=CODE_REPLY)
        assert result.exit_code == 0
        assert result.output == 'pip install multimark\n\nprint("hi")\n\nprint("bye")\n'

    def test_lang(self, runner):
        result = runner.invoke(main, ["--extract-code", "--lang", "python"], input=CODE_REPLY)
        assert result.exit_code == 0
        assert result.output == 'print("hi")\n\nprint("bye")\n'

    def test_lang_repeated(self, runner):
        args = ["--extract-code", "--lang", "sh", "--lang", "bash"]
        result = runner.invoke(main, args, input=CODE_REPLY)
        assert result.exit_code == 0
        assert result.output == "pip install multimark\n"

    def test_file_argument_and_output(self, runner, tmp_path):
        md_file = tmp_path / "reply.md"
        md_file.write_text(CODE_REPLY)
        out_file = tmp_path / "script.py"
        args = ["--extract-code", "--lang", "python", str(md_file), "-o", str(out_file)]
        result = runner.invoke(main, args)
        assert result.exit_code == 0
        assert out_file.read_text() == 'print("hi")\n\nprint("bye")\n'

    def test_no_blocks_exits_1(self, runner):
        result = runner.invoke(main, ["--extract-code", "--lang", "rust"], input=CODE_REPLY)
        assert result.exit_code == 1
        assert result.output == ""
        result = runner.invoke(main, ["--extract-code"], input="No code here.\n")
        assert result.exit_code == 1

    def test_empty_block_found(self, runner):
        result = runner.invoke(main, ["--extract-code"], input="```\n```\n")
        assert result.exit_code == 0
        assert result.output == ""

    def test_footnotes_and_extensions(self, runner):
        text = "a[^1]\n\n[^1]: Note:\n\n    ```py\n    fn()\n    ```\n"
        result = runner.invoke(main, ["--extract-code", "--lang", "py", "--footnotes"], input=text)
        assert result.output == "fn()\n"
        text = "| a |\n|---|\n    code\n"
        result = runner.invoke(main, ["--extract-code", "-e", "table"], input=text)
        assert result.output == "code\n"

    def test_lang_needs_extract_code(self, runner):
        result = runner.invoke(main, ["--lang", "python"], input=CODE_REPLY)
        assert result.exit_code == 2
        assert "--extract-code" in result.output

    def test_unclosed_block_warns(self, split_runner):
        text = "Script:\n\n```python\nimport sys\nprint(sys.ar"
        result = split_runner.invoke(main, ["--extract-code"], input=text)
        assert result.exit_code == 0
        assert result.stdout == "import sys\nprint(sys.ar\n"
        assert "line 3 isn't closed" in result.stderr

    def test_closed_blocks_dont_warn(self, split_runner):
        result = split_runner.invoke(main, ["--extract-code"], input=CODE_REPLY)
        assert result.stderr == ""


A_MD = '# A\n\n"Hi" -- there\n'
B_MD = "| x |\n|---|\n| 1 |\n"


@pytest.fixture
def docs(tmp_path, monkeypatch):
    # (a docs folder with a subfolder, in the working directory)
    monkeypatch.chdir(tmp_path)
    Path("docs/guide").mkdir(parents=True)
    Path("docs/a.md").write_text(A_MD)
    Path("docs/b.md").write_text(B_MD)
    Path("docs/guide/a.md").write_text("# Guide\n")


def _tree(folder):
    return sorted(path.relative_to(folder).as_posix() for path in Path(folder).rglob("*.*"))


class TestManyFiles:
    def test_outputs_in_order(self, runner, docs):
        result = runner.invoke(main, ["docs/b.md", "docs/a.md", "--smart", "-e", "table"])
        assert result.exit_code == 0
        assert result.output == (
            markdown_to_html(B_MD, extensions=["table"], smart=True)
            + markdown_to_html(A_MD, extensions=["table"], smart=True)
        )
        assert "<table>" in result.output and "\u201cHi\u201d" in result.output

    def test_stdin_among_files(self, runner, docs):
        result = runner.invoke(main, ["docs/guide/a.md", "-", "docs/guide/a.md"], input="*x*\n")
        assert result.exit_code == 0
        assert result.output == "<h1>Guide</h1>\n<p><em>x</em></p>\n<h1>Guide</h1>\n"

    def test_json_lines(self, runner, docs):
        result = runner.invoke(main, ["--to", "json", "docs/a.md", "docs/guide/a.md"])
        assert result.exit_code == 0
        trees = [json.loads(line) for line in result.output.splitlines()]
        assert [tree["children"][0]["children"][0]["value"] for tree in trees] == ["A", "Guide"]

    def test_output_dir(self, runner, docs):
        result = runner.invoke(main, ["docs/a.md", "docs/b.md", "-e", "table", "-d", "site"])
        assert result.exit_code == 0
        assert result.output == ""
        assert _tree("site") == ["a.html", "b.html"]
        assert Path("site/b.html").read_text() == markdown_to_html(B_MD, extensions=["table"])

    def test_output_dir_keeps_subfolders(self, runner, docs):
        args = ["docs/a.md", "docs/b.md", "docs/guide/a.md", "-d", "out/site"]
        result = runner.invoke(main, args)
        assert result.exit_code == 0
        assert _tree("out/site") == ["a.html", "b.html", "guide/a.html"]
        assert Path("out/site/guide/a.html").read_text() == "<h1>Guide</h1>\n"
        # (the subfolders are the ones under the folder that the files share)
        result = runner.invoke(main, ["docs/guide/a.md", "-d", "site"])
        assert _tree("site") == ["a.html"]
        args = [str(Path("docs/guide/a.md").absolute()), "docs/b.md", "-d", "site2"]
        result = runner.invoke(main, args)
        assert _tree("site2") == ["b.html", "guide/a.html"]

    @pytest.mark.parametrize("format", list(RENDERERS))
    def test_output_dir_formats(self, runner, docs, format):
        result = runner.invoke(main, ["--to", format, "docs/a.md", "-d", "site"])
        assert result.exit_code == 0
        assert _tree("site") == ["a" + SUFFIXES[format]]
        expected = RENDERERS[format](A_MD)
        assert Path("site", "a" + SUFFIXES[format]).read_text() == (
            expected + "\n" if format == "json" else expected
        )

    def test_output_dir_errors(self, runner, docs):
        cases = [
            (["docs/a.md", "-d", "site", "-o", "out.html"], "--output and --output-dir"),
            (["-d", "site"], "can't take stdin"),
            (["docs/a.md", "-", "-d", "site"], "can't take stdin"),
            (["docs/a.md", "--extract-code", "-d", "site"], "doesn't work with --extract-code"),
        ]
        for args, message in cases:
            result = runner.invoke(main, args, input="# x\n")
            assert result.exit_code == 2
            assert message in result.output
        assert not Path("site").exists() and not Path("out.html").exists()

    def test_output_dir_same_path_twice(self, runner, docs):
        Path("docs/a.markdown").write_text("x\n")
        result = runner.invoke(main, ["docs/a.md", "docs/a.markdown", "-d", "site"])
        assert result.exit_code == 2
        target = Path("site", "a.html")
        assert f"docs/a.md and docs/a.markdown would both be written to {target}" in result.output
        assert not Path("site").exists()

    def test_missing_file_or_directory(self, runner, docs):
        result = runner.invoke(main, ["docs/a.md", "nope.md"])
        assert result.exit_code == 2
        assert "'nope.md' does not exist" in result.output
        result = runner.invoke(main, ["docs"])
        assert result.exit_code == 2
        assert "'docs' is a directory" in result.output

    def test_file_that_isnt_text(self, runner, docs):
        Path("logo.png").write_bytes(b"\x81\x8dPNG\xff")
        result = runner.invoke(main, ["docs/a.md", "logo.png", "-d", "site"])
        assert result.exit_code == 1
        assert "'logo.png'" in result.output
        assert not Path("site").exists()

    def test_extract_code(self, split_runner, docs):
        Path("r1.md").write_text("```sh\nls\n```\n")
        Path("r2.md").write_text("No code.\n")
        Path("r3.md").write_text("Then:\n\n```python\nprint(1")
        result = split_runner.invoke(main, ["--extract-code", "r1.md", "r2.md", "r3.md"])
        assert result.exit_code == 0
        assert result.stdout == "ls\n\nprint(1\n"
        assert "line 3 of r3.md isn't closed" in result.stderr
        # (the exit status is 1 if none of the files has a code block)
        result = split_runner.invoke(main, ["--extract-code", "r2.md", "docs/a.md"])
        assert result.exit_code == 1


def _head(page):
    return page[page.index("<head>") : page.index("</head>")]


class TestStandalone:
    def test_page(self, runner):
        result = runner.invoke(main, ["-s"], input="# Hello *world*\n\nText.\n")
        assert result.exit_code == 0
        assert result.output == (
            "<!DOCTYPE html>\n"
            "<html>\n"
            "<head>\n"
            '<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            "<title>Hello world</title>\n"
            "</head>\n"
            "<body>\n"
            "<h1>Hello <em>world</em></h1>\n"
            "<p>Text.</p>\n"
            "</body>\n"
            "</html>\n"
        )

    def test_title_is_the_first_level_1_heading(self, runner):
        md = "Intro\n\n## Overview\n\n#\n\nThe *main*\ntitle\n=====\n\n# Second\n"
        result = runner.invoke(main, ["--standalone"], input=md)
        assert result.exit_code == 0
        assert "<title>The main title</title>" in result.output

    def test_title_from_file_name(self, runner, tmp_path):
        notes = tmp_path / "release-notes.md"
        notes.write_text("## Changes\n")
        result = runner.invoke(main, ["-s", str(notes)])
        assert "<title>release-notes</title>" in result.output
        result = runner.invoke(main, ["-s"], input="## Changes\n")
        assert "<title>Untitled</title>" in result.output

    def test_title_is_escaped(self, runner):
        result = runner.invoke(main, ["-s"], input="# Fish &amp; *Chips* `<b>`\n")
        assert "<title>Fish &amp; Chips &lt;b&gt;</title>" in result.output

    def test_title_with_smart_and_partial(self, runner):
        result = runner.invoke(main, ["-s", "--smart"], input='# "Hi" -- there\n')
        assert "<title>\u201cHi\u201d \u2013 there</title>" in result.output
        result = runner.invoke(main, ["-s", "--partial"], input="# Plan **in prog")
        assert "<title>Plan in prog</title>" in result.output
        assert "<h1>Plan <strong>in prog</strong></h1>" in result.output

    def test_css(self, runner):
        args = ["-s", "--css", "style.css", "--css", "https://x.org/a.css?v=1&min"]
        result = runner.invoke(main, args, input="Hi\n")
        assert result.exit_code == 0
        assert _head(result.output).endswith(
            "<title>Untitled</title>\n"
            '<link rel="stylesheet" href="style.css">\n'
            '<link rel="stylesheet" href="https://x.org/a.css?v=1&amp;min">\n'
        )

    def test_mathjax_only_for_math(self, runner):
        script = '<script defer src="https://cdn.jsdelivr.net/npm/mathjax@4/tex-chtml.js">'
        for md in ("Euler: $e^{i\\pi} + 1 = 0$\n", "> - $$\\sum_i x_i$$\n"):
            result = runner.invoke(main, ["-s", "-e", "math"], input=md)
            assert result.exit_code == 0
            assert script in _head(result.output)
        # (not for a page without math, or when math isn't on)
        result = runner.invoke(main, ["-s", "-e", "math"], input="It costs $5.\n")
        assert "<script" not in result.output
        result = runner.invoke(main, ["-s"], input="$x$\n")
        assert "<script" not in result.output

    def test_errors(self, runner):
        result = runner.invoke(main, ["-s", "--to", "latex"], input="# x\n")
        assert result.exit_code == 2
        assert "--standalone only works with --to html" in result.output
        result = runner.invoke(main, ["--css", "style.css"], input="# x\n")
        assert result.exit_code == 2
        assert "--css only works with --standalone" in result.output

    def test_many_files(self, runner, docs):
        result = runner.invoke(main, ["-s", "docs/a.md", "docs/b.md", "-e", "table", "-d", "site"])
        assert result.exit_code == 0
        assert _tree("site") == ["a.html", "b.html"]
        assert "<title>A</title>" in Path("site/a.html").read_text()
        page = Path("site/b.html").read_text()
        assert "<title>b</title>" in page
        assert f"<body>\n{markdown_to_html(B_MD, extensions=['table'])}</body>" in page
        # (to stdout, the pages are written one after another)
        result = runner.invoke(main, ["-s", "docs/a.md", "docs/b.md"])
        assert result.output.count("<!DOCTYPE html>") == 2


UNICODE_MD = '# "Hi" \u2192 \u00e9 \U0001f600\n'
UNICODE_HTML = "<h1>\u201cHi\u201d \u2192 \u00e9 \U0001f600</h1>\n"


class TestEncoding:
    # (the CLI reads and writes UTF-8 whatever the locale's encoding, which is often cp1252
    # on Windows, so these test something there)
    def test_files(self, runner, tmp_path):
        md = tmp_path / "in.md"
        md.write_bytes(UNICODE_MD.encode("utf-8"))
        out = tmp_path / "out.html"
        result = runner.invoke(main, ["--smart", str(md), "-o", str(out)])
        assert result.exit_code == 0
        assert out.read_text(encoding="utf-8") == UNICODE_HTML
        result = runner.invoke(main, ["--smart", str(md), "-d", str(tmp_path / "site")])
        assert result.exit_code == 0
        assert (tmp_path / "site" / "in.html").read_text(encoding="utf-8") == UNICODE_HTML

    def test_stdin_and_stdout(self):
        # (in a process whose stdin and stdout are set to an encoding other than UTF-8)
        result = subprocess.run(
            [sys.executable, "-c", "from multimark._cli import main; main()", "--smart"],
            input=UNICODE_MD.encode("utf-8"),
            capture_output=True,
            env=dict(os.environ, PYTHONIOENCODING="latin-1"),
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.replace(b"\r\n", b"\n") == UNICODE_HTML.encode("utf-8")

    def test_file_that_isnt_utf8(self, runner, tmp_path):
        old = tmp_path / "old.md"
        old.write_bytes("# Caf\u00e9\n".encode("latin-1"))
        result = runner.invoke(main, [str(old)])
        assert result.exit_code == 1
        assert "'utf-8' codec can't decode" in result.output
