import pytest
from click.testing import CliRunner

from multimark._cli import RENDERERS, main
from multimark import __version__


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
