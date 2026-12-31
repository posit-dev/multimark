"""Converting cmark's tree to mdast, the Markdown syntax tree of remark and unified.

mdast (https://github.com/syntax-tree/mdast) is a JSON tree, so a document parsed here can
be handed to JavaScript (a front end, or a remark plugin) or to anything else that reads
JSON. The nodes have the shapes that mdast-util-from-markdown gives them, with the GFM,
footnote, and math nodes of mdast-util-gfm and mdast-util-math. cmark has already resolved
link references, so there are no `definition` or `linkReference` nodes, and the nodes have
no `position`, as cmark's columns are in bytes and its inline positions are incomplete.
"""

from __future__ import annotations

import json
import re
from typing import Any, Sequence

from multimark._binding import ffi, lib
from multimark._cmark import (
    _MATH_NODE_TYPE,
    UrlFilter,
    _build_options,
    _check_extensions,
    _filter_urls,
    _heal_partial,
    _math_tex,
    _parse_with_extensions,
)

# The URLs that cmark's HTML renderer leaves out without `unsafe` (its `_scan_dangerous_url`)
_DANGEROUS_URL = re.compile(
    r"(?!data:image/(?:png|gif|jpeg|webp))(?:javascript|vbscript|file|data):", re.I | re.A
)

# The tags that the tagfilter extension disables, by escaping their `<`
_FILTERED_TAG = re.compile(
    r"<(?=/?(?:title|textarea|style|xmp|iframe|noembed|noframes|script|plaintext)"
    r"(?:[ \t\n\r>]|/>))",
    re.I | re.A,
)

# Table column alignments, as cmark stores them
_ALIGN = {ord("l"): "left", ord("c"): "center", ord("r"): "right"}

# The nodes that hold no other nodes in mdast (a math node's TeX is its text child)
_LEAVES = frozenset(
    [
        lib.CMARK_NODE_TEXT,
        lib.CMARK_NODE_SOFTBREAK,
        lib.CMARK_NODE_LINEBREAK,
        lib.CMARK_NODE_CODE,
        lib.CMARK_NODE_HTML_INLINE,
        lib.CMARK_NODE_CODE_BLOCK,
        lib.CMARK_NODE_HTML_BLOCK,
        lib.CMARK_NODE_THEMATIC_BREAK,
        lib.CMARK_NODE_FOOTNOTE_REFERENCE,
        _MATH_NODE_TYPE,
    ]
)

# The nodes with children that have an mdast equivalent (besides the extensions' nodes)
_CONTAINERS = frozenset(
    [
        lib.CMARK_NODE_DOCUMENT,
        lib.CMARK_NODE_BLOCK_QUOTE,
        lib.CMARK_NODE_LIST,
        lib.CMARK_NODE_ITEM,
        lib.CMARK_NODE_PARAGRAPH,
        lib.CMARK_NODE_HEADING,
        lib.CMARK_NODE_FOOTNOTE_DEFINITION,
        lib.CMARK_NODE_EMPH,
        lib.CMARK_NODE_STRONG,
        lib.CMARK_NODE_LINK,
        lib.CMARK_NODE_IMAGE,
    ]
)

# The mdast types of the extensions' nodes (whose node types are only known at run time)
_EXTENSION_TYPES = {
    "table": "table",
    "table_header": "tableRow",
    "table_row": "tableRow",
    "table_cell": "tableCell",
    "strikethrough": "delete",
}
_extension_types: dict[int, str | None] = {}

# The most levels of nodes in a tree that's written by `json.dumps()` and freed as a whole.
# Both recurse in C for each level, and under WebAssembly (in Pyodide) running out of stack
# is a fatal error rather than a RecursionError. (Pyodide on Node.js runs out at about 1300
# levels, and a browser's stack can be smaller.)
_RECURSIVE_LEVELS = 100


def markdown_to_json(
    text: str,
    *,
    hardbreaks: bool = False,
    smart: bool = False,
    normalize: bool = False,
    unsafe: bool = False,
    footnotes: bool = False,
    extensions: Sequence[str] = (),
    options: int = 0,
    url_filter: UrlFilter | None = None,
    partial: bool = False,
    indent: int | None = None,
) -> str:
    """Parse CommonMark/GFM and write its syntax tree as JSON, in the mdast format.

    mdast is the Markdown syntax tree of the unified ecosystem (remark and its plugins), and
    it's what a JavaScript front end is likely to know, so the JSON can be sent to a browser
    and rendered there, handed to remark-rehype, or read by a tool that works through a
    document's structure. Each node is an object with a `type` (like `"heading"`), the fields
    of that type (like `depth`), and its `children`:

    ```json
    {"type": "heading", "depth": 1, "children": [{"type": "text", "value": "Hello"}]}
    ```

    The nodes have the shapes that remark gives them, GFM tables, task list items,
    strikethrough, and footnotes among them. Math nodes have the `data` that remark-math
    gives them, so that rehype-katex and rehype-mathjax find them. There are no `position`
    fields, and since cmark resolves link references, a link written by reference is a
    `link` (and there are no `definition` nodes). `Node.to_dict()` gives the same tree, as
    Python dicts and lists, for a tree from `parse()`.

    As in the other renderers, raw HTML and dangerous URLs are left out by default: `html`
    nodes are dropped, and a link or image whose URL starts with `javascript:`, `vbscript:`,
    `file:`, or `data:` (except for `data:image/png`, `gif`, `jpeg`, and `webp`) gets a URL
    of `""`. Pass `unsafe=True` to keep them. With the `tagfilter` extension, the `html`
    nodes that `unsafe=True` keeps have the tags that GitHub disallows escaped, as in
    `markdown_to_html()`.

    Parameters
    ----------
    text : str
        The Markdown string to parse. Must be a Python `str`.

    hardbreaks : bool
        Write soft line breaks as `break` nodes, rather than as line endings in the text.
        By default, this is `False`.

    smart : bool
        Convert straight quotes to curly quotes, `--` to en-dashes, `---` to em-dashes,
        and `...` to ellipses. By default, this is `False`.

    normalize : bool
        Accepted for consistency with the other renderers. Adjacent text is always merged
        into one `text` node, as in mdast. By default, this is `False`.

    unsafe : bool
        Keep raw HTML (as `html` nodes) and dangerous URLs. By default, this is `False`.

    footnotes : bool
        Enable footnote syntax parsing. By default, this is `False`.

    extensions : Sequence[str]
        A sequence of extension names to enable. Valid names are `"table"`,
        `"strikethrough"`, `"autolink"`, `"tagfilter"`, `"tasklist"`, and `"math"`.

    options : int
        An integer bitmask of `Options` flags (e.g., `Options.SMART | Options.UNSAFE`).
        Merged via OR with any boolean keyword arguments set to `True`.
        Defaults to `0`.

    url_filter : Callable[[str, bool], str | None] | None
        A function that decides where links and images can point. It's called as
        `url_filter(url, image)` for each link and image, and returns the URL to use or
        `None` to drop the link or image and keep only its text (see
        `markdown_to_html()`). By default, this is `None`.

    partial : bool
        Whether the text is a partial document that's still arriving, such as an LLM's
        reply as it streams in. When `True`, the Markdown left open at its end is closed
        before parsing (see `heal()`), so that each tree looks the way the finished
        document's will. Convert the finished document without it. By default, this is
        `False`.

    indent : int | None
        The number of spaces to indent each level of the JSON by, for reading it. By
        default, this is `None`, which writes the JSON on one line, with no spaces.

    Keyword Arguments and Options Flags
    -----------------------------------
    The boolean keyword arguments (`smart`, `unsafe`, `hardbreaks`, etc.) are convenience
    shortcuts for the most common `Options` flags. When both styles are provided, they
    are merged via OR. See `markdown_to_html()` for a detailed explanation.

    Returns
    -------
    str
        The JSON for the document's `root` node.

    Raises
    ------
    TypeError
        If `text` isn't a `str`, if `extensions=` isn't a sequence of extension names (a
        single string, say), or if `url_filter` returns something other than a `str` or
        `None`.
    ValueError
        If `extensions=` names an extension that multimark doesn't have.

    Examples
    --------
    Each node has a `type`, the fields of that type, and its children:

    ```{python}
    from multimark import markdown_to_json

    print(markdown_to_json("# Hello, *world*!", indent=2))
    ```

    Lists know whether they're ordered and loose (`spread`), and task list items whether
    they're checked:

    ```{python}
    print(markdown_to_json("- [x] Write it\\n- [ ] Ship it", extensions=["tasklist"]))
    ```

    Raw HTML is left out unless `unsafe=True`:

    ```{python}
    print(markdown_to_json("Hi <b>there</b>"))
    print(markdown_to_json("Hi <b>there</b>", unsafe=True))
    ```
    """
    if not isinstance(text, str):
        raise TypeError(f"Expected str, got {type(text).__name__}")
    if indent is not None and (isinstance(indent, bool) or not isinstance(indent, int)):
        raise TypeError(f"`indent` must be an int or None, got {type(indent).__name__}")
    if indent is not None and indent < 0:
        raise ValueError(f"`indent` can't be negative, got {indent}")
    extensions = _check_extensions(extensions)

    if partial:
        text = _heal_partial(text, extensions, footnotes, options)
    opts = _build_options(options, hardbreaks, smart, normalize, False, unsafe, footnotes)
    encoded = text.encode("utf-8")
    tagfilter = "tagfilter" in extensions

    if extensions:
        node, parser = _parse_with_extensions(encoded, opts, extensions)
        try:
            if url_filter is not None:
                _filter_urls(node, url_filter)
            tree, levels = _to_mdast(node, opts, tagfilter)
        finally:
            lib.cmark_node_free(node)
            lib.cmark_parser_free(parser)
    else:
        node = lib.cmark_parse_document(encoded, len(encoded), opts)
        if node == ffi.NULL:
            raise MemoryError("Failed to parse document")
        try:
            if url_filter is not None:
                _filter_urls(node, url_filter)
            tree, levels = _to_mdast(node, opts, tagfilter)
        finally:
            lib.cmark_node_free(node)

    return _dumps(tree, indent, levels)


def to_mdast(root, options: int = 0, tagfilter: bool = False) -> dict:
    """The mdast tree for a node and all that's in it.

    `options` are cmark's: `UNSAFE` keeps raw HTML and dangerous URLs, and `HARDBREAKS` and
    `NOBREAKS` decide what soft line breaks become, as in rendering.
    """
    return _to_mdast(root, options, tagfilter)[0]


def _to_mdast(root, options: int, tagfilter: bool) -> tuple[dict, int]:
    """The mdast tree for a node (as `to_mdast()` gives it), and how many levels it has."""
    unsafe = bool(options & lib.CMARK_OPT_UNSAFE)
    if options & lib.CMARK_OPT_HARDBREAKS:
        softbreak = None
    elif options & lib.CMARK_OPT_NOBREAKS:
        softbreak = " "
    else:
        softbreak = "\n"
    nodes, levels = _convert(root, unsafe, softbreak, tagfilter)
    kind = lib.cmark_node_get_type(root)
    if nodes and (kind in _LEAVES or kind in _CONTAINERS or _extension_type(root, kind) is not None):
        return nodes[0], levels
    # (a node with no mdast equivalent of its own, like a custom node, or raw HTML that's
    # left out, gives what's left of it in a root)
    return {"type": "root", "children": nodes}, levels + 1


def _convert(root, unsafe: bool, softbreak: str | None, tagfilter: bool) -> tuple[list[dict], int]:
    """The mdast nodes for a cmark node (one, or none or several if it has no equivalent),
    and how many levels of nodes it has at most.

    The tree is walked without recursion, so that a deeply nested document can't exhaust
    the stack.
    """
    kind = lib.cmark_node_get_type(root)
    if kind in _LEAVES:
        node = _leaf(root, kind, unsafe, softbreak, tagfilter)
        return ([] if node is None else [node]), 1

    # Each frame is a container's node, type, mdast children so far, and the children that
    # are left (in reverse, so that the next one is at the end)
    frames: list[tuple[Any, int, list[dict], list]] = [
        (root, kind, [], _child_nodes(root, kind))
    ]
    deepest = 1
    while True:
        ptr, kind, children, pending = frames[-1]
        if pending:
            child = pending.pop()
            child_kind = lib.cmark_node_get_type(child)
            if child_kind in _LEAVES:
                node = _leaf(child, child_kind, unsafe, softbreak, tagfilter)
                if node is not None:
                    children.append(node)
            else:
                frames.append((child, child_kind, [], _child_nodes(child, child_kind)))
                deepest = max(deepest, len(frames))
            continue
        frames.pop()
        nodes = _container(ptr, kind, _merge_text(children), unsafe)
        if not frames:
            # (with a level for the leaves below the deepest container)
            return nodes, deepest + 1
        frames[-1][2].extend(nodes)


def _child_nodes(ptr, kind: int) -> list:
    """A node's children, last first."""
    nodes = []
    child = lib.cmark_node_first_child(ptr)
    while child != ffi.NULL:
        nodes.append(child)
        child = lib.cmark_node_next(child)
    if kind == lib.CMARK_NODE_DOCUMENT:
        nodes = _in_source_order(nodes)
    nodes.reverse()
    return nodes


def _in_source_order(blocks: list) -> list:
    """A document's blocks, with its footnote definitions back where they were written.

    cmark moves the footnote definitions to the end of the document, in the order that
    they're referenced (and removes the ones that aren't).
    """
    definitions = [
        node for node in blocks if lib.cmark_node_get_type(node) == lib.CMARK_NODE_FOOTNOTE_DEFINITION
    ]
    if not definitions:
        return blocks
    others = [node for node in blocks if lib.cmark_node_get_type(node) != lib.CMARK_NODE_FOOTNOTE_DEFINITION]

    # (a definition with no line, as one made with `Node.new()` has, stays at the end)
    def line(node) -> float:
        return lib.cmark_node_get_start_line(node) or float("inf")

    definitions.sort(key=line)
    # (a paragraph that a table interrupts has no line, so it takes the table's, which
    # follows it)
    lines = []
    following = float("inf")
    for node in reversed(others):
        following = lib.cmark_node_get_start_line(node) or following
        lines.append(following)
    lines.reverse()

    ordered = []
    i = 0
    for node, start in zip(others, lines):
        while i < len(definitions) and line(definitions[i]) < start:
            ordered.append(definitions[i])
            i += 1
        ordered.append(node)
    ordered.extend(definitions[i:])
    return ordered


def _leaf(ptr, kind: int, unsafe: bool, softbreak: str | None, tagfilter: bool) -> dict | None:
    """The mdast node for a node with no children (or `None` if it's left out)."""
    if kind == lib.CMARK_NODE_TEXT:
        return {"type": "text", "value": _literal(ptr)}
    if kind == lib.CMARK_NODE_SOFTBREAK:
        if softbreak is None:
            return {"type": "break"}
        return {"type": "text", "value": softbreak}
    if kind == lib.CMARK_NODE_LINEBREAK:
        return {"type": "break"}
    if kind == lib.CMARK_NODE_CODE:
        return {"type": "inlineCode", "value": _literal(ptr)}
    if kind == lib.CMARK_NODE_CODE_BLOCK:
        lang, meta = _lang_and_meta(_string(lib.cmark_node_get_fence_info(ptr)))
        return {
            "type": "code",
            "lang": lang,
            "meta": meta,
            "value": _without_line_ending(_literal(ptr)),
        }
    if kind == lib.CMARK_NODE_THEMATIC_BREAK:
        return {"type": "thematicBreak"}
    if kind == lib.CMARK_NODE_HTML_BLOCK or kind == lib.CMARK_NODE_HTML_INLINE:
        if not unsafe:
            return None
        value = _literal(ptr)
        if kind == lib.CMARK_NODE_HTML_BLOCK:
            value = _without_line_ending(value)
            if tagfilter:
                value = _FILTERED_TAG.sub("&lt;", value)
        elif tagfilter and _FILTERED_TAG.match(value):
            # (cmark checks an inline tag only at its start)
            value = "&lt;" + value[1:]
        return {"type": "html", "value": value}
    if kind == lib.CMARK_NODE_FOOTNOTE_REFERENCE:
        definition = lib.cmark_node_parent_footnote_def(ptr)
        label = _literal(ptr if definition == ffi.NULL else definition)
        return {"type": "footnoteReference", "identifier": _identifier(label), "label": label}
    # A math node
    tex = _math_tex(ptr)
    display = bool(lib.cmark_gfm_extensions_get_math_display(ptr))
    return {
        "type": "inlineMath",
        "value": tex,
        "data": {
            "hName": "code",
            "hProperties": {"className": ["language-math", "math-display" if display else "math-inline"]},
            "hChildren": [{"type": "text", "value": tex}],
        },
    }


def _container(ptr, kind: int, children: list[dict], unsafe: bool) -> list[dict]:
    """The mdast nodes for a node with children, given the mdast nodes of its children."""
    if kind == lib.CMARK_NODE_PARAGRAPH:
        if len(children) == 1 and _is_display_math(children[0]):
            # Display math on its own is a block, as remark-math has it
            return [_math_block(children[0]["value"])]
        return [{"type": "paragraph", "children": children}]
    if kind == lib.CMARK_NODE_EMPH:
        return [{"type": "emphasis", "children": children}]
    if kind == lib.CMARK_NODE_STRONG:
        return [{"type": "strong", "children": children}]
    if kind == lib.CMARK_NODE_LINK:
        return [
            {
                "type": "link",
                "url": _url(ptr, unsafe),
                "title": _string(lib.cmark_node_get_title(ptr)) or None,
                "children": children,
            }
        ]
    if kind == lib.CMARK_NODE_IMAGE:
        return [
            {
                "type": "image",
                "url": _url(ptr, unsafe),
                "title": _string(lib.cmark_node_get_title(ptr)) or None,
                "alt": _to_string(children),
            }
        ]
    if kind == lib.CMARK_NODE_HEADING:
        return [{"type": "heading", "depth": lib.cmark_node_get_heading_level(ptr), "children": children}]
    if kind == lib.CMARK_NODE_LIST:
        return [_list(ptr, children)]
    if kind == lib.CMARK_NODE_ITEM:
        checked = None
        if _string(lib.cmark_node_get_type_string(ptr)) == "tasklist":
            checked = bool(lib.cmark_gfm_extensions_get_tasklist_item_checked(ptr))
        return [{"type": "listItem", "spread": _item_spread(ptr), "checked": checked, "children": children}]
    if kind == lib.CMARK_NODE_BLOCK_QUOTE:
        return [{"type": "blockquote", "children": children}]
    if kind == lib.CMARK_NODE_DOCUMENT:
        return [{"type": "root", "children": children}]
    if kind == lib.CMARK_NODE_FOOTNOTE_DEFINITION:
        label = _literal(ptr)
        return [
            {"type": "footnoteDefinition", "identifier": _identifier(label), "label": label, "children": children}
        ]

    mdast_type = _extension_type(ptr, kind)
    if mdast_type == "table":
        columns = lib.cmark_gfm_extensions_get_table_columns(ptr)
        alignments = lib.cmark_gfm_extensions_get_table_alignments(ptr)
        align = [None] * columns if alignments == ffi.NULL else [_ALIGN.get(alignments[i]) for i in range(columns)]
        return [{"type": "table", "align": align, "children": children}]
    if mdast_type is not None:
        return [{"type": mdast_type, "children": children}]
    # A custom node (or any other node with no mdast equivalent) is replaced by its children
    return children


def _list(ptr, items: list[dict]) -> dict:
    """The mdast `list` for a list node, whose items' `spread` it settles."""
    ordered = lib.cmark_node_get_list_type(ptr) == lib.CMARK_ORDERED_LIST
    spread = False
    item = lib.cmark_node_first_child(ptr)
    while item != ffi.NULL:
        following = lib.cmark_node_next(item)
        if following != ffi.NULL and (
            lib.mm_node_last_line_blank(item)
            or _ends_with_blank_line(lib.cmark_node_last_child(item))
        ):
            spread = True
            break
        item = following
    # (cmark decides whether the list is tight, and renders it so, which the tree has to
    # agree with)
    if lib.cmark_node_get_list_tight(ptr):
        spread = False
        for node in items:
            if node["type"] == "listItem":
                node["spread"] = False
    elif not spread and not any(node.get("spread") for node in items):
        spread = True
    return {
        "type": "list",
        "ordered": ordered,
        "start": lib.cmark_node_get_list_start(ptr) if ordered else None,
        "spread": spread,
        "children": items,
    }


def _item_spread(ptr) -> bool:
    """Whether a list item has a blank line between two of its blocks."""
    child = lib.cmark_node_first_child(ptr)
    while child != ffi.NULL:
        following = lib.cmark_node_next(child)
        if following != ffi.NULL and _ends_with_blank_line(child):
            return True
        child = following
    return False


def _ends_with_blank_line(ptr) -> bool:
    """Whether a block ends with a blank line, looking into the last item of a list.

    This is cmark's `S_ends_with_blank_line()`, without the memo that cmark keeps in the
    nodes as it parses.
    """
    while ptr != ffi.NULL:
        kind = lib.cmark_node_get_type(ptr)
        if kind == lib.CMARK_NODE_LIST or kind == lib.CMARK_NODE_ITEM:
            last = lib.cmark_node_last_child(ptr)
            if last != ffi.NULL:
                ptr = last
                continue
        return bool(lib.mm_node_last_line_blank(ptr))
    return False


def _extension_type(ptr, kind: int) -> str | None:
    """The mdast type of an extension's node, or `None` for a custom or unknown node."""
    if lib.cmark_node_get_syntax_extension(ptr) == ffi.NULL:
        # (a node that `Node.new()` made with the type of an extension's node isn't the
        # extension's: cmark renders it as an unknown node, and it has none of the
        # extension's data; it's checked first, since the cache is by type)
        return None
    try:
        return _extension_types[kind]
    except KeyError:
        pass
    if kind == lib.CMARK_NODE_CUSTOM_BLOCK or kind == lib.CMARK_NODE_CUSTOM_INLINE:
        mdast_type = None
    else:
        mdast_type = _EXTENSION_TYPES.get(_string(lib.cmark_node_get_type_string(ptr)))
    _extension_types[kind] = mdast_type
    return mdast_type


def _merge_text(children: list[dict]) -> list[dict]:
    """The children, with each run of `text` nodes made one, and empty ones left out."""
    if len(children) < 2:
        if children and children[0]["type"] == "text" and not children[0]["value"]:
            return []
        return children
    merged = []
    run = []
    for child in children:
        if child["type"] == "text":
            run.append(child["value"])
            continue
        if run:
            value = "".join(run)
            if value:
                merged.append({"type": "text", "value": value})
            run = []
        merged.append(child)
    if run:
        value = "".join(run)
        if value:
            merged.append({"type": "text", "value": value})
    return merged


def _to_string(nodes: list[dict]) -> str:
    """The text of some nodes, as mdast-util-to-string gives it (an image's `alt`, say)."""
    parts = []
    stack = nodes[::-1]
    while stack:
        node = stack.pop()
        if "value" in node:
            parts.append(node["value"])
        elif node.get("alt"):
            parts.append(node["alt"])
        elif "children" in node:
            stack.extend(reversed(node["children"]))
    return "".join(parts)


def _is_display_math(node: dict) -> bool:
    return node["type"] == "inlineMath" and node["data"]["hProperties"]["className"][1] == "math-display"


def _math_block(tex: str) -> dict:
    """The mdast `math` node (display math as a block) for some TeX."""
    return {
        "type": "math",
        "meta": None,
        "value": tex,
        "data": {
            "hName": "pre",
            "hChildren": [
                {
                    "type": "element",
                    "tagName": "code",
                    "properties": {"className": ["language-math", "math-display"]},
                    "children": [{"type": "text", "value": tex}],
                }
            ],
        },
    }


def _lang_and_meta(info: str) -> tuple[str | None, str | None]:
    """A code block's language (the first word of its info string) and the rest."""
    parts = re.split(r"[ \t]+", info, maxsplit=1)
    lang = parts[0] or None
    meta = parts[1] if len(parts) > 1 and parts[1] else None
    return lang, meta


def _identifier(label: str) -> str:
    """A footnote label, normalized as micromark normalizes it (case and whitespace)."""
    return re.sub(r"[\t\n\r ]+", " ", label).strip(" ").lower().upper().lower()


def _url(ptr, unsafe: bool) -> str:
    """A link's or image's URL, or `""` if it's dangerous and `unsafe` isn't set."""
    url = _string(lib.cmark_node_get_url(ptr))
    if not unsafe and _DANGEROUS_URL.match(url):
        return ""
    return url


def _literal(ptr) -> str:
    return _string(lib.cmark_node_get_literal(ptr))


def _string(ptr) -> str:
    return "" if ptr == ffi.NULL else ffi.string(ptr).decode("utf-8")


def _without_line_ending(value: str) -> str:
    """A code or HTML block's text without the line ending that cmark leaves at its end."""
    if value.endswith("\r\n"):
        return value[:-2]
    if value.endswith(("\n", "\r")):
        return value[:-1]
    return value


def _dumps(tree: dict, indent: int | None, levels: int) -> str:
    """A tree with `levels` levels of nodes as JSON, however deeply it's nested.

    A deep tree is written without recursion, and then it's taken apart, so that it isn't
    freed by recursion either.
    """
    if levels > _RECURSIVE_LEVELS:
        written = _dumps_iteratively(tree, indent)
        _take_apart(tree)
        return written
    separators = (",", ":") if indent is None else (",", ": ")
    try:
        return json.dumps(tree, ensure_ascii=False, indent=indent, separators=separators)
    except RecursionError:
        # (when it's called with the stack already deep)
        return _dumps_iteratively(tree, indent)


def _dumps_iteratively(tree: dict, indent: int | None) -> str:
    """What `json.dumps()` writes, but without recursion, for a tree too deep for it."""
    key_separator = ":" if indent is None else ": "
    out: list[str] = []
    # Each entry is a value to write and its level, or text to write as is (at level -1)
    stack: list[tuple[Any, int]] = [(tree, 0)]
    while stack:
        value, level = stack.pop()
        if level < 0:
            out.append(value)
            continue
        if isinstance(value, dict):
            entries = [(json.dumps(key, ensure_ascii=False) + key_separator, item) for key, item in value.items()]
            brackets = "{}"
        elif isinstance(value, list):
            entries = [("", item) for item in value]
            brackets = "[]"
        else:
            out.append(json.dumps(value, ensure_ascii=False))
            continue
        if not entries:
            out.append(brackets)
            continue
        inner = outer = ""
        if indent is not None:
            inner = "\n" + " " * (indent * (level + 1))
            outer = "\n" + " " * (indent * level)
        out.append(brackets[0])
        stack.append((outer + brackets[1], -1))
        for i in range(len(entries) - 1, -1, -1):
            prefix, item = entries[i]
            stack.append((item, level + 1))
            stack.append(((inner if i == 0 else "," + inner) + prefix, -1))
    return "".join(out)


def _take_apart(tree: dict) -> None:
    """Remove each node's children, from the top down, so that each node is freed on its own."""
    stack = [tree]
    while stack:
        stack.extend(stack.pop().pop("children", ()))
