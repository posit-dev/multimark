from __future__ import annotations

import sys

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
    VALID_EXTENSIONS,
)

RENDERERS = {
    "html": markdown_to_html,
    "latex": markdown_to_latex,
    "man": markdown_to_man,
    "commonmark": markdown_to_commonmark,
    "xml": markdown_to_xml,
    "plaintext": markdown_to_plaintext,
    "json": markdown_to_json,
}


@click.command()
@click.argument("file", type=click.File("r"), default="-")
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
    type=click.File("w"),
    default="-",
    help="Output file (stdout if omitted).",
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
    file,
    format: str,
    output,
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

    Reads Markdown from FILE (or stdin if omitted) and writes the converted
    output to stdout or the file specified by --output. With --to json, it
    writes the syntax tree as JSON, in the mdast format of remark. With
    --extract-code, it writes the code from the Markdown's code blocks instead.
    """
    if langs and not extract:
        raise click.UsageError("--lang only works with --extract-code")

    text = file.read()

    if extract:
        blocks = extract_code(text, langs or None, extensions=list(extensions), footnotes=footnotes)
        output.write("\n".join(block.code for block in blocks if block.code))
        for block in blocks:
            if not block.closed:
                click.echo(
                    f"Warning: the code block on line {block.start_line} isn't closed "
                    "(the text may have been cut off)",
                    err=True,
                )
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

    result = renderer(text, **kwargs)
    # (JSON is written on one line, which is ended here, as the other formats end theirs)
    if format == "json":
        result += "\n"
    output.write(result)
