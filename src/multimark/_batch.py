from __future__ import annotations

from typing import List, Optional, Sequence

from multimark._binding import ffi, lib
from multimark._cmark import (
    _build_options,
    _check_extensions,
    _check_text,
    _get_extension,
    _heal_partial,
)


def _render_html_chunk(encoded: Sequence[bytes], opts: int, exts) -> List[str]:
    """Render a chunk of pre-encoded documents in a single C batch call.

    The whole parse+render+free loop runs in C, so the GIL is released once for
    the entire chunk rather than once per document. `exts` is a C array of the
    extensions to parse with.
    """
    n = len(encoded)
    if n == 0:
        return []

    # Zero-copy views into the Python bytes; keep them alive for the call.
    inputs = ffi.new("char*[]", n)
    lens = ffi.new("size_t[]", n)
    for i, buf in enumerate(encoded):
        inputs[i] = ffi.from_buffer(buf)
        lens[i] = len(buf)

    outputs = ffi.new("char*[]", n)
    rendered = lib.mm_render_html_batch(inputs, lens, n, opts, exts, len(exts), outputs)

    try:
        if rendered < 0:
            raise MemoryError("Failed to render document batch")
        return [ffi.string(outputs[i]).decode("utf-8") for i in range(n)]
    finally:
        for i in range(n):
            if outputs[i] != ffi.NULL:
                lib.free(outputs[i])


def markdown_to_html_batch(
    texts: Sequence[str],
    *,
    hardbreaks: bool = False,
    smart: bool = False,
    normalize: bool = False,
    sourcepos: bool = False,
    unsafe: bool = False,
    footnotes: bool = False,
    extensions: Sequence[str] = (),
    options: int = 0,
    partial: bool = False,
    workers: Optional[int] = None,
) -> List[str]:
    """Render many Markdown documents to HTML in one call.

    The result is the same as `[markdown_to_html(text, ...) for text in texts]`, but it
    takes less time. Each document is parsed, rendered, and freed in C, without a return
    to Python between one document and the next, and the GIL is released for the whole
    batch. With `workers=`, the batch is split across threads, which run on as many cores
    at once, since the C code doesn't hold the GIL.

    It takes the same options as `markdown_to_html()`, except for `math_renderer=` and
    `url_filter=`, which call back into Python.

    Parameters
    ----------
    texts : Sequence[str]
        The Markdown documents to render. Each must be a Python `str`.

    hardbreaks : bool
        Render soft line breaks (single newlines within a paragraph) as `<br />` tags. By
        default, this is `False`.

    smart : bool
        Convert straight quotes to curly quotes, `--` to en-dashes, `---` to em-dashes,
        and `...` to ellipses. By default, this is `False`.

    normalize : bool
        Has no effect, and is kept for compatibility: cmark-gfm always merges adjacent
        text nodes as it parses. By default, this is `False`.

    sourcepos : bool
        Include `data-sourcepos` attributes on block-level HTML elements, with their
        line/column positions in the Markdown. By default, this is `False`.

    unsafe : bool
        Allow raw HTML and dangerous URLs (like `javascript:`) through to the output. By
        default, this is `False`, which replaces raw HTML with `<!-- raw HTML omitted -->`
        and blanks the dangerous URLs.

    footnotes : bool
        Enable footnote syntax parsing. By default, this is `False`.

    extensions : Sequence[str]
        A sequence of extension names to enable. Valid names are `"table"`,
        `"strikethrough"`, `"autolink"`, `"tagfilter"`, `"tasklist"`, and `"math"`.

    options : int
        An integer bitmask of `Options` flags (e.g., `Options.SMART | Options.UNSAFE`).
        Merged via OR with any boolean keyword arguments set to `True`. Defaults to `0`.

    partial : bool
        Whether the texts are partial documents that are still arriving, such as LLM
        replies as they stream in. When `True`, each one is healed before it's rendered
        (see `heal()`). The healing is done in Python, one text after another on the
        calling thread, before the batch is rendered. By default, this is `False`.

    workers : int | None
        The number of threads to render the batch on. A number above `1` splits the batch
        into up to that many parts of about the same size, which are rendered at the same
        time. By default, this is `None`, which (like `1`) renders the whole batch on the
        calling thread, in one call into C.

    Returns
    -------
    list[str]
        The HTML of each document, in the same order as `texts`.

    Raises
    ------
    TypeError
        If a text isn't a `str`, or if `extensions=` isn't a sequence of extension names (a
        single string, say).
    ValueError
        If `extensions=` names an extension that multimark doesn't have.

    Examples
    --------
    Render a list of documents:

    ```{python}
    from multimark import markdown_to_html_batch

    markdown_to_html_batch(["# One", "Two *and* three", "- Four\\n- Five"])
    ```

    Render a larger batch on four threads, which gives the same HTML, in the same order:

    ```{python}
    notes = [f"## Note {n}\\n\\nThis is note **{n}**." for n in range(1000)]

    html = markdown_to_html_batch(notes, workers=4)
    html[:2]
    ```

    Render replies that are still streaming in, healing each one first:

    ```{python}
    markdown_to_html_batch(["Still **arriv", "Run `pip ins"], partial=True)
    ```
    """
    texts = list(texts)
    for text in texts:
        _check_text(text)
    extensions = _check_extensions(extensions)
    if partial:
        texts = [_heal_partial(t, extensions, footnotes, options) for t in texts]
    opts = _build_options(
        options, hardbreaks, smart, normalize, sourcepos, unsafe, footnotes
    )
    exts = ffi.new(
        "cmark_syntax_extension *[]", [_get_extension(name) for name in extensions]
    )
    encoded = [t.encode("utf-8") for t in texts]
    n = len(encoded)

    if n == 0:
        return []

    if workers is None or workers <= 1 or n == 1:
        return _render_html_chunk(encoded, opts, exts)

    import concurrent.futures as cf

    workers = min(workers, n)
    # Contiguous chunks preserve order when reassembled.
    chunk_size = (n + workers - 1) // workers
    chunks = [encoded[i : i + chunk_size] for i in range(0, n, chunk_size)]

    results: List[List[str]] = [[]] * len(chunks)
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {
            ex.submit(_render_html_chunk, chunk, opts, exts): idx
            for idx, chunk in enumerate(chunks)
        }
        for fut in cf.as_completed(futures):
            results[futures[fut]] = fut.result()

    out: List[str] = []
    for part in results:
        out.extend(part)
    return out
