from __future__ import annotations

import html
import os
import sys
from pathlib import Path
from typing import Callable

import click

from multimark import (
    __version__,
    markdown_to_html,
    markdown_to_latex,
    markdown_to_man,
    markdown_to_commonmark,
    markdown_to_xml,
    markdown_to_plaintext,
    markdown_to_json,
    extract_code,
    heal,
    parse,
    NodeType,
    VALID_EXTENSIONS,
)

RENDERERS: dict[str, Callable[..., str]] = {
    "html": markdown_to_html,
    "latex": markdown_to_latex,
    "man": markdown_to_man,
    "commonmark": markdown_to_commonmark,
    "xml": markdown_to_xml,
    "plaintext": markdown_to_plaintext,
    "json": markdown_to_json,
}

# (the extension of the files that --output-dir writes, for each format)
SUFFIXES = {
    "html": ".html",
    "latex": ".tex",
    "man": ".man",
    "commonmark": ".md",
    "xml": ".xml",
    "plaintext": ".txt",
    "json": ".json",
}

# (the script that typesets the math on a --standalone page, which is added if there's math)
MATHJAX = '<script defer src="https://cdn.jsdelivr.net/npm/mathjax@4/tex-chtml.js"></script>\n'


@click.command()
@click.argument(
    "files", nargs=-1, type=click.Path(exists=True, dir_okay=False, allow_dash=True)
)
@click.option(
    "-t",
    "--to",
    "format",
    type=click.Choice(list(RENDERERS.keys()), case_sensitive=False),
    default="html",
    help="Output format.",
)
@click.option(
    "-o",
    "--output",
    type=click.File("w", encoding="utf-8"),
    help="Output file (stdout if omitted).",
)
@click.option(
    "-d",
    "--output-dir",
    type=click.Path(file_okay=False),
    help="Write each FILE's output to its own file in this directory, as a.md to a.html "
    "(keeping the subfolders that the FILEs are in).",
)
@click.option(
    "-s",
    "--standalone",
    is_flag=True,
    help="Write a complete HTML page, titled with the first level-1 heading (html only).",
)
@click.option(
    "--css",
    multiple=True,
    metavar="URL",
    help="With --standalone, link the page to this stylesheet (repeatable).",
)
@click.option(
    "-e",
    "--extension",
    "extensions",
    multiple=True,
    type=click.Choice(sorted(VALID_EXTENSIONS), case_sensitive=False),
    help="Enable an extension (repeatable).",
)
@click.option("--smart", is_flag=True, help="Use smart punctuation.")
@click.option("--unsafe", is_flag=True, help="Allow raw HTML and dangerous URLs.")
@click.option("--hardbreaks", is_flag=True, help="Render softbreaks as hard line breaks.")
@click.option("--sourcepos", is_flag=True, help="Include source position attributes (html/xml only).")
@click.option("--footnotes", is_flag=True, help="Enable footnote parsing.")
@click.option(
    "--width",
    type=int,
    default=0,
    help="Wrap output at this column width (latex/man/commonmark/plaintext only).",
)
@click.option(
    "--partial",
    is_flag=True,
    help="Close the Markdown left open at the end of a partial document (like an LLM's "
    "reply that was cut off) before rendering.",
)
@click.option(
    "--extract-code",
    "extract",
    is_flag=True,
    help="Write the code in the code blocks instead of rendering (blank lines between "
    "blocks). Exits with status 1 if there aren't any.",
)
@click.option(
    "--lang",
    "langs",
    multiple=True,
    metavar="LANG",
    help="With --extract-code, only take the blocks in this language (repeatable).",
)
@click.version_option(__version__, prog_name="multimark")
def main(
    files: tuple[str, ...],
    format: str,
    output,
    output_dir: str | None,
    standalone: bool,
    css: tuple[str, ...],
    extensions: tuple[str, ...],
    smart: bool,
    unsafe: bool,
    hardbreaks: bool,
    sourcepos: bool,
    footnotes: bool,
    width: int,
    partial: bool,
    extract: bool,
    langs: tuple[str, ...],
) -> None:
    """Convert CommonMark/GFM Markdown to various output formats.

    Reads Markdown from each FILE (or stdin if there are none) and writes the
    converted output to stdout or the file specified by --output, one FILE's
    after another. With --output-dir, it writes each FILE's output to a file of
    its own instead. With --to json, it writes the syntax tree as JSON, in the
    mdast format of remark. With --extract-code, it writes the code from the
    Markdown's code blocks instead.
    """
    if langs and not extract:
        raise click.UsageError("--lang only works with --extract-code")
    if standalone and format != "html":
        raise click.UsageError("--standalone only works with --to html")
    if css and not standalone:
        raise click.UsageError("--css only works with --standalone")

    files = files or ("-",)
    targets: list[Path] = []
    if output_dir is not None:
        if output is not None:
            raise click.UsageError("--output and --output-dir can't be used together")
        if extract:
            raise click.UsageError("--output-dir doesn't work with --extract-code")
        if "-" in files:
            raise click.UsageError(
                "--output-dir can't take stdin, since it names each output for its FILE"
            )
        targets = _output_paths(files, output_dir, SUFFIXES[format])

    # (all of the files are read before anything is written, so a bad one stops the run)
    texts = [_read(path) for path in files]
    if output is None:
        output = click.open_file("-", "w", encoding="utf-8")

    if extract:
        blocks = []
        for path, text in zip(files, texts):
            found = extract_code(
                text, langs or None, extensions=list(extensions), footnotes=footnotes
            )
            where = "" if path == "-" else f" of {path}"
            for block in found:
                if not block.closed:
                    click.echo(
                        f"Warning: the code block on line {block.start_line}{where} isn't "
                        "closed (the text may have been cut off)",
                        err=True,
                    )
            blocks += found
        output.write("\n".join(block.code for block in blocks if block.code))
        if not blocks:
            sys.exit(1)
        return

    renderer = RENDERERS[format]
    kwargs: dict = dict(
        extensions=list(extensions),
        smart=smart,
        unsafe=unsafe,
        hardbreaks=hardbreaks,
        footnotes=footnotes,
        partial=partial,
    )

    # sourcepos is only supported by html and xml renderers
    if format in ("html", "xml"):
        kwargs["sourcepos"] = sourcepos

    # HTML and XML have no width parameter.
    if format in ("latex", "man", "commonmark", "plaintext"):
        kwargs["width"] = width

    for i, (path, text) in enumerate(zip(files, texts)):
        result = renderer(text, **kwargs)
        if standalone:
            # (the title is taken from the text as it was rendered, healed with --partial)
            if partial:
                text = heal(text, extensions=list(extensions), footnotes=footnotes)
            result = _page(
                result, text, path, css, extensions=list(extensions), smart=smart,
                footnotes=footnotes,
            )
        # (JSON is written on one line, which is ended here, as the other formats end theirs)
        if format == "json":
            result += "\n"
        if output_dir is None:
            output.write(result)
        else:
            targets[i].parent.mkdir(parents=True, exist_ok=True)
            targets[i].write_text(result, encoding="utf-8")


def _read(path: str) -> str:
    # (the Markdown is read as UTF-8 whatever the locale's encoding, and the output is
    # written as UTF-8, so that Windows reads and writes the same text as other systems)
    with click.open_file(path, encoding="utf-8") as file:
        try:
            return file.read()
        except UnicodeDecodeError as error:
            name = "stdin" if path == "-" else path
            raise click.FileError(name, hint=str(error)) from None


def _page(body: str, text: str, path: str, css: tuple[str, ...], **parse_options) -> str:
    """The complete HTML page that --standalone writes, around the HTML of a document."""
    title = ""
    has_math = False
    for event, node in parse(text, **parse_options).walk():
        if event != "enter":
            continue
        if not title and node.type == NodeType.HEADING and node.heading_level == 1:
            title = " ".join(node.render_plaintext().split())
        has_math = has_math or node.type == NodeType.MATH
    # (a document without a level-1 heading is titled with the name of its file)
    if not title:
        title = "Untitled" if path == "-" else Path(path).stem

    head = f"<title>{html.escape(title)}</title>\n"
    head += "".join(f'<link rel="stylesheet" href="{html.escape(url)}">\n' for url in css)
    if has_math:
        head += MATHJAX
    return (
        '<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"{head}</head>\n<body>\n{body}</body>\n</html>\n"
    )


def _output_paths(files: tuple[str, ...], output_dir: str, suffix: str) -> list[Path]:
    """The paths that --output-dir writes the files' output to, in the same order."""
    folders = [os.path.dirname(os.path.abspath(path)) for path in files]
    try:
        common = os.path.commonpath(folders)
    except ValueError:  # (on Windows, the files are on different drives)
        raise click.UsageError("--output-dir needs FILEs that are on one drive") from None

    targets: dict[Path, str] = {}
    for path, folder in zip(files, folders):
        target = Path(output_dir, os.path.relpath(folder, common), Path(path).stem + suffix)
        # (as with `a.md` and `a.markdown`, or a file that's given twice)
        if target in targets:
            raise click.UsageError(
                f"{targets[target]} and {path} would both be written to {target}"
            )
        targets[target] = path
    return list(targets)
