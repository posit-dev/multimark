from __future__ import annotations

import weakref
from enum import IntEnum
from typing import Any, Generator, Sequence

from multimark._binding import ffi, lib
from multimark._cmark import (
    _MATH_NODE_TYPE,
    MathRenderer,
    _build_options,
    _check_extensions,
    _get_extension,
    _math_tex,
    _render_html,
)
from multimark._mdast import to_mdast


_FOOTNOTE_TYPES = (lib.CMARK_NODE_FOOTNOTE_REFERENCE, lib.CMARK_NODE_FOOTNOTE_DEFINITION)
_INLINE_LITERAL_TYPES = (
    lib.CMARK_NODE_TEXT,
    lib.CMARK_NODE_CODE,
    lib.CMARK_NODE_HTML_INLINE,
    lib.CMARK_NODE_FOOTNOTE_REFERENCE,
)

# The extensions to give the HTML renderer for a tree parsed with tagfilter (the renderer
# uses them only for their filters of raw HTML, and only tagfilter has one)
_TAGFILTER = ffi.new("cmark_llist *", {"next": ffi.NULL, "data": _get_extension("tagfilter")})


class NodeType(IntEnum):
    """CommonMark/GFM AST node types."""

    NONE = lib.CMARK_NODE_NONE
    # Block nodes
    DOCUMENT = lib.CMARK_NODE_DOCUMENT
    BLOCK_QUOTE = lib.CMARK_NODE_BLOCK_QUOTE
    LIST = lib.CMARK_NODE_LIST
    ITEM = lib.CMARK_NODE_ITEM
    CODE_BLOCK = lib.CMARK_NODE_CODE_BLOCK
    HTML_BLOCK = lib.CMARK_NODE_HTML_BLOCK
    CUSTOM_BLOCK = lib.CMARK_NODE_CUSTOM_BLOCK
    PARAGRAPH = lib.CMARK_NODE_PARAGRAPH
    HEADING = lib.CMARK_NODE_HEADING
    THEMATIC_BREAK = lib.CMARK_NODE_THEMATIC_BREAK
    FOOTNOTE_DEFINITION = lib.CMARK_NODE_FOOTNOTE_DEFINITION
    # Inline nodes
    TEXT = lib.CMARK_NODE_TEXT
    SOFTBREAK = lib.CMARK_NODE_SOFTBREAK
    LINEBREAK = lib.CMARK_NODE_LINEBREAK
    CODE = lib.CMARK_NODE_CODE
    HTML_INLINE = lib.CMARK_NODE_HTML_INLINE
    CUSTOM_INLINE = lib.CMARK_NODE_CUSTOM_INLINE
    EMPH = lib.CMARK_NODE_EMPH
    STRONG = lib.CMARK_NODE_STRONG
    LINK = lib.CMARK_NODE_LINK
    IMAGE = lib.CMARK_NODE_IMAGE
    FOOTNOTE_REFERENCE = lib.CMARK_NODE_FOOTNOTE_REFERENCE
    # Extension nodes
    MATH = _MATH_NODE_TYPE


class ListType(IntEnum):
    """List type for LIST nodes."""

    NONE = lib.CMARK_NO_LIST
    BULLET = lib.CMARK_BULLET_LIST
    ORDERED = lib.CMARK_ORDERED_LIST


class DelimType(IntEnum):
    """Delimiter type for ordered lists."""

    NONE = lib.CMARK_NO_DELIM
    PERIOD = lib.CMARK_PERIOD_DELIM
    PAREN = lib.CMARK_PAREN_DELIM


class Node:
    """A node in the CommonMark/GFM abstract syntax tree.

    Nodes are obtained by calling `parse()` or `Parser.finish()`. They should not be
    instantiated directly.

    Provides tree traversal, node property access, and rendering methods.

    A node is rendered with the options that its tree was parsed with, as in
    `markdown_to_html()` and the other renderers: those that change the output (like
    `hardbreaks`, `unsafe`, or `Options.NOBREAKS`), and the `tagfilter` extension. The
    `options` of a render method are added to them. A node that's unlinked keeps the
    options of its tree, one that's moved into another tree takes that tree's, and one from
    `Node.new()` has none.
    """

    # Identity map: pointer address → weak reference to Node wrapper.
    # Ensures `node.next is node.next` holds True for the same tree.
    _identity_map: dict[int, weakref.ref[Node]] = {}

    __slots__ = ("_ptr", "_owner", "__weakref__")

    def __init__(self, ptr: Any, owner: _Tree) -> None:
        self._ptr = ptr
        # The owner keeps the tree that the node is in alive, and frees it once no wrapper is
        # left: it's the `_ParseResult` of a parsed tree, or a `_Tree` for one from `new()`
        # or `unlink()`. It's changed when the node moves to another tree (see `_adopt()`).
        self._owner = owner

    @classmethod
    def _from_ptr(cls, ptr, owner) -> Node | None:
        """Get or create a Node wrapper for a C pointer (`None` for a NULL one)."""
        return None if ptr == ffi.NULL else cls._wrap(ptr, owner)

    @classmethod
    def _wrap(cls, ptr, owner) -> Node:
        """Get or create a Node wrapper for a C pointer that isn't NULL."""
        addr = int(ffi.cast("uintptr_t", ptr))
        ref = cls._identity_map.get(addr)
        if ref is not None:
            node = ref()
            if node is not None:
                return node
        node = cls.__new__(cls)
        node._ptr = ptr
        node._owner = owner
        cls._identity_map[addr] = weakref.ref(node, lambda r: cls._identity_map.pop(addr, None))
        return node

    @classmethod
    def new(cls, node_type: NodeType) -> Node:
        """Create a new detached node of the given type.

        The node is not part of any tree. Use mutation methods
        (`append_child()`, `insert_before()`, etc.) to attach it.

        Parameters
        ----------
        node_type : NodeType
            The type of node to create.

        Returns
        -------
        Node
            A new detached node.
        """
        ptr = lib.cmark_node_new(int(node_type))
        if ptr == ffi.NULL:
            raise MemoryError("Failed to create node")
        node = cls.__new__(cls)
        node._ptr = ptr
        node._owner = _Tree(ptr)
        addr = int(ffi.cast("uintptr_t", ptr))
        cls._identity_map[addr] = weakref.ref(node, lambda r: cls._identity_map.pop(addr, None))
        return node

    def _check_alive(self):
        if self._ptr == ffi.NULL:
            raise ValueError("Node has been freed")

    def _check_movable(self, other: Node) -> None:
        """Raise if `other` can't be moved into or next to this node.

        That's when it's this node, or one of its ancestors, which would end up inside
        itself.
        """
        other._check_alive()
        if other._ptr == self._ptr:
            raise ValueError("Can't insert a node into or next to itself")
        cur = lib.cmark_node_parent(self._ptr)
        while cur != ffi.NULL:
            if cur == other._ptr:
                raise ValueError("Can't insert a node into a node that's inside it")
            cur = lib.cmark_node_parent(cur)

    def _adopt(self, owner: _Tree) -> None:
        """Give the wrappers of this node, and of the nodes under it, a new owner.

        This is done when the node moves to another tree (or out of one), so that each
        wrapper keeps alive the tree that its node is in now. If the node was the root of
        its old tree, the old tree is left with nothing to free. If there's a footnote
        reference or definition among the nodes, the old tree and the new one keep each
        other alive, since a reference points to its definition, which may be in the other.

        The parser leaves the literal of an inline node pointing into the text of the
        paragraph (or heading, or cell) that it's in, so each inline node is given a copy
        of its own: the node may now outlive that block.
        """
        old = self._owner
        footnotes = False
        it = lib.cmark_iter_new(self._ptr)
        if it == ffi.NULL:
            raise MemoryError("Failed to create iterator")
        try:
            while True:
                ev = lib.cmark_iter_next(it)
                if ev == lib.CMARK_EVENT_DONE:
                    break
                if ev != lib.CMARK_EVENT_ENTER:
                    continue
                ptr = lib.cmark_iter_get_node(it)
                node_type = lib.cmark_node_get_type(ptr)
                if node_type in _INLINE_LITERAL_TYPES:
                    # (getting the literal makes the copy, as cmark needs one that ends in
                    # a NUL byte)
                    lib.cmark_node_get_literal(ptr)
                if node_type in _FOOTNOTE_TYPES:
                    footnotes = True
                ref = Node._identity_map.get(int(ffi.cast("uintptr_t", ptr)))
                node = None if ref is None else ref()
                if node is not None:
                    node._owner = owner
        finally:
            lib.cmark_iter_free(it)
        if owner is not old:
            if old._root == self._ptr:
                # (the node is freed with the tree that it's in now)
                old._root = ffi.NULL
            if footnotes:
                owner._keep(old)
                old._keep(owner)

    # -- Tree traversal --

    @property
    def type(self) -> NodeType | int:
        """The node type.

        It's a `NodeType`, except for the nodes that the table and strikethrough extensions
        add, which `NodeType` doesn't name, and whose type is a plain `int` (`type_string`
        names every node).
        """
        self._check_alive()
        raw = lib.cmark_node_get_type(self._ptr)
        try:
            return NodeType(raw)
        except ValueError:
            # Extension node types may not be in our enum
            return raw

    @property
    def type_string(self) -> str:
        """Human-readable node type name from cmark (e.g., `'heading'`)."""
        self._check_alive()
        ptr = lib.cmark_node_get_type_string(self._ptr)
        if ptr == ffi.NULL:
            return "none"
        return ffi.string(ptr).decode("utf-8")

    @property
    def parent(self) -> Node | None:
        """The parent node, or `None` if this is the root."""
        self._check_alive()
        return Node._from_ptr(lib.cmark_node_parent(self._ptr), self._owner)

    @property
    def first_child(self) -> Node | None:
        """The first child node, or `None`."""
        self._check_alive()
        return Node._from_ptr(lib.cmark_node_first_child(self._ptr), self._owner)

    @property
    def last_child(self) -> Node | None:
        """The last child node, or `None`."""
        self._check_alive()
        return Node._from_ptr(lib.cmark_node_last_child(self._ptr), self._owner)

    @property
    def next(self) -> Node | None:
        """The next sibling, or `None`."""
        self._check_alive()
        return Node._from_ptr(lib.cmark_node_next(self._ptr), self._owner)

    @property
    def previous(self) -> Node | None:
        """The previous sibling, or `None`."""
        self._check_alive()
        return Node._from_ptr(lib.cmark_node_previous(self._ptr), self._owner)

    @property
    def children(self) -> Generator[Node, None, None]:
        """Iterate over direct child nodes."""
        self._check_alive()
        child = lib.cmark_node_first_child(self._ptr)
        while child != ffi.NULL:
            yield Node._wrap(child, self._owner)
            child = lib.cmark_node_next(child)

    # -- Node properties --

    @property
    def literal(self) -> str | None:
        """Text content for text, code, and HTML nodes. `None` if not applicable."""
        self._check_alive()
        ptr = lib.cmark_node_get_literal(self._ptr)
        if ptr == ffi.NULL:
            return None
        return ffi.string(ptr).decode("utf-8")

    @literal.setter
    def literal(self, value: str) -> None:
        self._check_alive()
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        rc = lib.cmark_node_set_literal(self._ptr, value.encode("utf-8"))
        if rc == 0:
            raise ValueError("Cannot set literal on this node type")

    @property
    def url(self) -> str | None:
        """URL for link and image nodes. `None` if not applicable."""
        self._check_alive()
        ptr = lib.cmark_node_get_url(self._ptr)
        if ptr == ffi.NULL:
            return None
        return ffi.string(ptr).decode("utf-8")

    @url.setter
    def url(self, value: str) -> None:
        self._check_alive()
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        rc = lib.cmark_node_set_url(self._ptr, value.encode("utf-8"))
        if rc == 0:
            raise ValueError("Cannot set URL on this node type")

    @property
    def title(self) -> str | None:
        """Title for link and image nodes. `None` if not applicable."""
        self._check_alive()
        ptr = lib.cmark_node_get_title(self._ptr)
        if ptr == ffi.NULL:
            return None
        return ffi.string(ptr).decode("utf-8")

    @title.setter
    def title(self, value: str) -> None:
        self._check_alive()
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        rc = lib.cmark_node_set_title(self._ptr, value.encode("utf-8"))
        if rc == 0:
            raise ValueError("Cannot set title on this node type")

    @property
    def heading_level(self) -> int:
        """Heading level (1–6) for `HEADING` nodes; 0 otherwise."""
        self._check_alive()
        return lib.cmark_node_get_heading_level(self._ptr)

    @heading_level.setter
    def heading_level(self, value: int) -> None:
        self._check_alive()
        rc = lib.cmark_node_set_heading_level(self._ptr, value)
        if rc == 0:
            raise ValueError("Cannot set heading level on this node type")

    @property
    def list_type(self) -> ListType:
        """List type (`BULLET` or `ORDERED`) for `LIST` nodes."""
        self._check_alive()
        return ListType(lib.cmark_node_get_list_type(self._ptr))

    @list_type.setter
    def list_type(self, value: ListType) -> None:
        self._check_alive()
        rc = lib.cmark_node_set_list_type(self._ptr, int(value))
        if rc == 0:
            raise ValueError("Cannot set list type on this node type")

    @property
    def list_delim(self) -> DelimType:
        """Delimiter type for ordered `LIST` nodes."""
        self._check_alive()
        return DelimType(lib.cmark_node_get_list_delim(self._ptr))

    @property
    def list_start(self) -> int:
        """Starting number for ordered `LIST` nodes; 0 otherwise."""
        self._check_alive()
        return lib.cmark_node_get_list_start(self._ptr)

    @list_start.setter
    def list_start(self, value: int) -> None:
        self._check_alive()
        rc = lib.cmark_node_set_list_start(self._ptr, value)
        if rc == 0:
            raise ValueError("Cannot set list start on this node type")

    @property
    def list_tight(self) -> bool:
        """Whether a `LIST` node is tight (no blank lines between items)."""
        self._check_alive()
        return bool(lib.cmark_node_get_list_tight(self._ptr))

    @list_tight.setter
    def list_tight(self, value: bool) -> None:
        self._check_alive()
        rc = lib.cmark_node_set_list_tight(self._ptr, int(value))
        if rc == 0:
            raise ValueError("Cannot set list tight on this node type")

    @property
    def fence_info(self) -> str | None:
        """Info string for fenced `CODE_BLOCK` nodes (e.g., `'python'`)."""
        self._check_alive()
        ptr = lib.cmark_node_get_fence_info(self._ptr)
        if ptr == ffi.NULL:
            return None
        return ffi.string(ptr).decode("utf-8")

    @fence_info.setter
    def fence_info(self, value: str) -> None:
        self._check_alive()
        if not isinstance(value, str):
            raise TypeError(f"Expected str, got {type(value).__name__}")
        rc = lib.cmark_node_set_fence_info(self._ptr, value.encode("utf-8"))
        if rc == 0:
            raise ValueError("Cannot set fence info on this node type")

    @property
    def math_display(self) -> bool:
        """Whether a `math` node is display math (`$$...$$`).

        `False` for inline math (`$...$`) and for all other node types. A math node's
        TeX source is its `tex`.
        """
        self._check_alive()
        return bool(lib.cmark_gfm_extensions_get_math_display(self._ptr))

    @property
    def tex(self) -> str | None:
        """The TeX source of a `math` node, without its dollar signs.

        `None` for all other node types. It's the `literal` of the math node's single text
        child.
        """
        self._check_alive()
        if lib.cmark_node_get_type(self._ptr) != _MATH_NODE_TYPE:
            return None
        return _math_tex(self._ptr)

    # -- Source positions --

    @property
    def start_line(self) -> int:
        """Start line (1-based) in source. 0 if not available."""
        self._check_alive()
        return lib.cmark_node_get_start_line(self._ptr)

    @property
    def start_column(self) -> int:
        """Start column (1-based) in source. 0 if not available."""
        self._check_alive()
        return lib.cmark_node_get_start_column(self._ptr)

    @property
    def end_line(self) -> int:
        """End line (1-based) in source. 0 if not available."""
        self._check_alive()
        return lib.cmark_node_get_end_line(self._ptr)

    @property
    def end_column(self) -> int:
        """End column (1-based) in source. 0 if not available."""
        self._check_alive()
        return lib.cmark_node_get_end_column(self._ptr)

    # -- Iterator / walk --

    def walk(self) -> Generator[tuple[str, Node], None, None]:
        """Depth-first walk of the subtree rooted at this node.

        Yields `(event, node)` pairs where *event* is `"enter"` or `"exit"`.
        Leaf nodes (`text`, `softbreak`, `linebreak`, `code`, `thematic_break`, `html`) only
        produce an `"enter"` event.

        Examples
        --------
        ```python
        for event, node in doc.walk():
            if event == "enter" and node.type == NodeType.HEADING:
                print(f"Heading level {node.heading_level}")
        ```
        """
        self._check_alive()
        it = lib.cmark_iter_new(self._ptr)
        if it == ffi.NULL:
            raise MemoryError("Failed to create iterator")
        try:
            while True:
                ev = lib.cmark_iter_next(it)
                if ev == lib.CMARK_EVENT_DONE:
                    break
                cur = lib.cmark_iter_get_node(it)
                event_str = "enter" if ev == lib.CMARK_EVENT_ENTER else "exit"
                yield event_str, Node._wrap(cur, self._owner)
        finally:
            lib.cmark_iter_free(it)

    # -- Mutation --

    def unlink(self) -> None:
        """Remove this node from its parent tree (a node with no parent is left as it is)."""
        self._check_alive()
        if lib.cmark_node_parent(self._ptr) == ffi.NULL:
            return
        lib.cmark_node_unlink(self._ptr)
        # (this node is the root of a tree of its own now, which keeps the options of the
        # one it was in)
        self._adopt(self._owner._split(self._ptr))

    def insert_before(self, sibling: Node) -> None:
        """Insert *sibling* as the node immediately before this one."""
        self._check_alive()
        self._check_movable(sibling)
        rc = lib.cmark_node_insert_before(self._ptr, sibling._ptr)
        if rc == 0:
            raise ValueError("Failed to insert node before")
        sibling._adopt(self._owner)

    def insert_after(self, sibling: Node) -> None:
        """Insert *sibling* as the node immediately after this one."""
        self._check_alive()
        self._check_movable(sibling)
        rc = lib.cmark_node_insert_after(self._ptr, sibling._ptr)
        if rc == 0:
            raise ValueError("Failed to insert node after")
        sibling._adopt(self._owner)

    def append_child(self, child: Node) -> None:
        """Append *child* as the last child of this node."""
        self._check_alive()
        self._check_movable(child)
        rc = lib.cmark_node_append_child(self._ptr, child._ptr)
        if rc == 0:
            raise ValueError("Failed to append child")
        child._adopt(self._owner)

    def prepend_child(self, child: Node) -> None:
        """Prepend *child* as the first child of this node."""
        self._check_alive()
        self._check_movable(child)
        rc = lib.cmark_node_prepend_child(self._ptr, child._ptr)
        if rc == 0:
            raise ValueError("Failed to prepend child")
        child._adopt(self._owner)

    def replace(self, new_node: Node) -> None:
        """Replace this node in the tree with *new_node*."""
        self._check_alive()
        self._check_movable(new_node)
        rc = lib.cmark_node_replace(self._ptr, new_node._ptr)
        if rc == 0:
            raise ValueError("Failed to replace node")
        new_node._adopt(self._owner)
        # (this node is the root of a tree of its own now, which keeps the options of the
        # one it was in)
        self._adopt(self._owner._split(self._ptr))

    # -- Rendering --

    def _render_options(self, options: int) -> int:
        """The options to render with: those of the tree that this node is in, and `options`."""
        return self._owner._options | options

    def render_html(
        self,
        *,
        sourcepos: bool = False,
        unsafe: bool = False,
        math_renderer: MathRenderer | None = None,
        options: int = 0,
    ) -> str:
        """Render this subtree as HTML.

        `math_renderer` is a function `math_renderer(tex, display)` that returns the HTML
        for each math node, as in `markdown_to_html()`. The tree is left unchanged.
        `options` is an `Options` bitmask, added to the options that the tree was parsed
        with (see `Node`).
        """
        self._check_alive()
        opts = self._render_options(options)
        if sourcepos:
            opts |= lib.CMARK_OPT_SOURCEPOS
        if unsafe:
            opts |= lib.CMARK_OPT_UNSAFE
        extensions = _TAGFILTER if self._owner._tagfilter else ffi.NULL
        return _render_html(self._ptr, opts, extensions, math_renderer)

    def render_xml(self, *, sourcepos: bool = False, options: int = 0) -> str:
        """Render this subtree as XML.

        `options` is an `Options` bitmask, added to the options that the tree was parsed
        with (see `Node`).
        """
        self._check_alive()
        opts = self._render_options(options)
        if sourcepos:
            opts |= lib.CMARK_OPT_SOURCEPOS
        result_ptr = lib.cmark_render_xml(self._ptr, opts)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render")
        result = ffi.string(result_ptr).decode("utf-8")
        lib.free(result_ptr)
        return result

    def render_latex(self, *, width: int = 0, options: int = 0) -> str:
        """Render this subtree as LaTeX.

        `options` is an `Options` bitmask, added to the options that the tree was parsed
        with (see `Node`).
        """
        self._check_alive()
        result_ptr = lib.cmark_render_latex(self._ptr, self._render_options(options), width)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render")
        result = ffi.string(result_ptr).decode("utf-8", errors="replace")
        lib.free(result_ptr)
        return result

    def render_man(self, *, width: int = 0, options: int = 0) -> str:
        """Render this subtree as a groff man page.

        `options` is an `Options` bitmask, added to the options that the tree was parsed
        with (see `Node`).
        """
        self._check_alive()
        result_ptr = lib.cmark_render_man(self._ptr, self._render_options(options), width)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render")
        result = ffi.string(result_ptr).decode("utf-8", errors="replace")
        lib.free(result_ptr)
        return result

    def render_commonmark(self, *, width: int = 0, options: int = 0) -> str:
        """Render this subtree as normalized CommonMark.

        `options` is an `Options` bitmask, added to the options that the tree was parsed
        with (see `Node`).
        """
        self._check_alive()
        result_ptr = lib.cmark_render_commonmark(
            self._ptr, self._render_options(options), width
        )
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render")
        result = ffi.string(result_ptr).decode("utf-8", errors="replace")
        lib.free(result_ptr)
        return result

    def render_plaintext(self, *, width: int = 0, options: int = 0) -> str:
        """Render this subtree as plain text using `markdown_to_plaintext` rules.

        `width` sets the approximate wrapping column; `0` disables automatic
        wrapping. Output includes a trailing newline. Options that change the parse, such
        as smart punctuation and extensions, must be set when creating the tree; `options`
        is an `Options` bitmask, added to the options that the tree was parsed with (see
        `Node`).
        """
        self._check_alive()
        result_ptr = lib.cmark_render_plaintext(
            self._ptr, self._render_options(options), width
        )
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render")
        try:
            return ffi.string(result_ptr).decode("utf-8", errors="replace")
        finally:
            lib.free(result_ptr)

    def to_dict(self, *, unsafe: bool = False, options: int = 0) -> dict:
        """This subtree as an mdast tree, made of dicts and lists.

        mdast is the Markdown syntax tree of remark and the unified ecosystem. Each node is
        a dict with a `"type"` (like `"heading"`), the fields of that type (like `"depth"`),
        and its `"children"`, so the tree can be passed to `json.dumps()` as it is. The
        tree is the one that `markdown_to_json()` writes, which has the details.

        As in `render_html()`, raw HTML and dangerous URLs are left out unless
        `unsafe=True` (here, or when the tree was parsed): `html` nodes are dropped, and a
        link or image with a `javascript:` URL (say) gets a `"url"` of `""`. A node with no
        mdast equivalent of its own (a custom node, or raw HTML that's left out) gives a
        `root` that holds what's left. `options` is an `Options` bitmask, added to the
        options that the tree was parsed with (see `Node`).

        Examples
        --------
        ```python
        doc = parse("# Hello, *world*!")
        doc.to_dict()["children"][0]["depth"]  # 1
        ```
        """
        self._check_alive()
        opts = self._render_options(options)
        if unsafe:
            opts |= lib.CMARK_OPT_UNSAFE
        return to_mdast(self._ptr, opts, self._owner._tagfilter)

    # -- Dunder methods --

    def __repr__(self) -> str:
        if self._ptr == ffi.NULL:
            return "<Node (freed)>"
        type_str = self.type_string
        extra = ""
        if self.type == NodeType.HEADING:
            extra = f" level={self.heading_level}"
        elif self.type in (NodeType.TEXT, NodeType.CODE, NodeType.MATH):
            lit = self.tex if self.type == NodeType.MATH else self.literal
            if lit and len(lit) > 30:
                lit = lit[:27] + "..."
            extra = f" {lit!r}"
        elif self.type in (NodeType.LINK, NodeType.IMAGE):
            extra = f" url={self.url!r}"
        return f"<Node {type_str}{extra}>"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Node):
            return NotImplemented
        return self._ptr == other._ptr

    def __hash__(self) -> int:
        return hash(int(ffi.cast("uintptr_t", self._ptr)))


def parse(
    text: str,
    *,
    hardbreaks: bool = False,
    smart: bool = False,
    normalize: bool = False,
    unsafe: bool = False,
    footnotes: bool = False,
    extensions: Sequence[str] = (),
    options: int = 0,
) -> Node:
    """Parse a Markdown string and return the root AST node.

    This is the primary entry point for AST-based document inspection and transformation. The
    returned `Node` provides tree traversal, property access, mutation, and rendering methods.
    The tree's nodes are rendered with these options (and the `tagfilter` extension), so
    `parse(text, **kwargs).render_html()` is `markdown_to_html(text, **kwargs)`.

    Parameters
    ----------
    text
        The Markdown string to parse.
    hardbreaks
        Render soft breaks as hard breaks. Default `False`.
    smart
        Enable smart punctuation. Default `False`.
    normalize
        Has no effect (cmark-gfm always merges adjacent text nodes). Default `False`.
    unsafe
        Allow raw HTML passthrough. Default `False`.
    footnotes
        Enable footnote syntax. Default `False`.
    extensions
        Extensions to enable (e.g., `["table", "math"]`).
    options
        Raw `Options` bitmask.

    Returns
    -------
    Node
        The root document node. Its `~Node.type()` is `NodeType.DOCUMENT`.

    Examples
    --------
    ```python
    from multimark import parse, NodeType

    doc = parse("# Hello\\n\\nWorld!\\n")
    for event, node in doc.walk():
        if event == "enter" and node.type == NodeType.HEADING:
            print(f"Found heading level {node.heading_level}")
    ```
    """
    if not isinstance(text, str):
        raise TypeError(f"Expected str, got {type(text).__name__}")
    extensions = _check_extensions(extensions)

    opts = _build_options(options, hardbreaks, smart, normalize, False, unsafe, footnotes)
    encoded = text.encode("utf-8")

    if extensions:
        parser_ptr = lib.cmark_parser_new(opts)
        if parser_ptr == ffi.NULL:
            raise MemoryError("Failed to create parser")
        for ext_name in extensions:
            lib.cmark_parser_attach_syntax_extension(parser_ptr, _get_extension(ext_name))
        lib.cmark_parser_feed(parser_ptr, encoded, len(encoded))
        node_ptr = lib.cmark_parser_finish(parser_ptr)
        if node_ptr == ffi.NULL:
            lib.cmark_parser_free(parser_ptr)
            raise MemoryError("Failed to parse document")
        # Create an owner object that will free both node and parser on GC
        owner = _ParseResult(node_ptr, parser_ptr, opts, "tagfilter" in extensions)
    else:
        node_ptr = lib.cmark_parse_document(encoded, len(encoded), opts)
        if node_ptr == ffi.NULL:
            raise MemoryError("Failed to parse document")
        owner = _ParseResult(node_ptr, ffi.NULL, opts)

    return Node._wrap(node_ptr, owner)


class _Tree:
    """The owner of a tree of nodes, which the wrappers of the nodes keep alive.

    It frees the tree when it's garbage collected, unless the tree's root was moved into
    another tree, which then frees it instead.
    """

    __slots__ = ("_kept", "_options", "_root", "_tagfilter")

    def __init__(self, root: Any, options: int = 0, tagfilter: bool = False) -> None:
        # (the root of the tree, or NULL once it's moved into another tree; see
        # `Node._adopt()`)
        self._root = root
        # (the options that the tree was parsed with, and whether the tagfilter extension was
        # one of them, which its nodes are rendered with)
        self._options = options
        self._tagfilter = tagfilter
        # (the other trees that this one keeps alive, since a footnote reference in one of
        # them may point to a definition in the other; see `Node._adopt()`)
        self._kept: set[_Tree] | None = None

    def _keep(self, other: _Tree) -> None:
        if self._kept is None:
            self._kept = set()
        self._kept.add(other)

    def _split(self, root: Any) -> _Tree:
        """A tree for `root`, a node that's unlinked from this tree, with the same options."""
        return _Tree(root, self._options, self._tagfilter)

    def __del__(self):
        if self._root != ffi.NULL:
            lib.cmark_node_free(self._root)
            self._root = ffi.NULL


class _ParseResult(_Tree):
    """The owner of a parsed tree, which frees it (and its parser) when garbage collected."""

    __slots__ = ("_parser",)

    def __init__(self, node, parser, options: int = 0, tagfilter: bool = False):
        super().__init__(node, options, tagfilter)
        self._parser = parser

    def __del__(self):
        super().__del__()
        if self._parser != ffi.NULL:
            lib.cmark_parser_free(self._parser)
            self._parser = ffi.NULL
