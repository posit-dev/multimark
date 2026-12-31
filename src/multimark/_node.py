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
    """The types of the nodes in a CommonMark/GFM tree, as `Node.type` gives them.

    The table and strikethrough extensions add node types that `NodeType` doesn't name
    (`table`, `table_header`, `table_row`, `table_cell`, and `strikethrough`), so the
    `type` of their nodes is a plain `int`, but `Node.type_string` names every node. A
    task list item is an `ITEM`, whose `type_string` is `"tasklist"`.

    Attributes
    ----------
    NONE
        The type of no node in a parsed tree.

    DOCUMENT
        The root of a parsed tree, which holds the document's blocks.

    BLOCK_QUOTE
        A block quote (lines that start with `>`).

    LIST
        A bullet or ordered list, whose children are its items (see `Node.list_type`).

    ITEM
        An item of a list.

    CODE_BLOCK
        A fenced or indented code block. Its code is its `literal`, and its info string
        (`"python"`, say) is its `fence_info`.

    HTML_BLOCK
        A block of raw HTML, which is its `literal`.

    CUSTOM_BLOCK
        A block with output of its own, which a parse doesn't make.

    PARAGRAPH
        A paragraph.

    HEADING
        An ATX (`# Title`) or setext heading, whose level is its `heading_level`.

    THEMATIC_BREAK
        A thematic break (`---`), which is `<hr />` in HTML.

    FOOTNOTE_DEFINITION
        The text of a footnote (`[^note]: ...`), with `footnotes=True`. Its label is its
        `literal`.

    TEXT
        Text, which is its `literal`.

    SOFTBREAK
        A line break within a paragraph, which is rendered as a newline (or as a space with
        `Options.NOBREAKS`, or a hard line break with `hardbreaks=True`).

    LINEBREAK
        A hard line break (a backslash, or two or more spaces, at the end of a line).

    CODE
        Inline code (`` `code` ``), which is its `literal`.

    HTML_INLINE
        An inline HTML tag, which is its `literal`.

    CUSTOM_INLINE
        Inline content with output of its own, which a parse doesn't make.

    EMPH
        Emphasis (`*text*`).

    STRONG
        Strong emphasis (`**text**`).

    LINK
        A link, with its `url` and `title`, whose children are its text.

    IMAGE
        An image, with its `url` and `title`, whose children are its description.

    FOOTNOTE_REFERENCE
        A reference to a footnote (`[^note]`), with `footnotes=True`. Its `literal` is the
        footnote's number.

    MATH
        TeX math (`$...$` or `$$...$$`), with the `"math"` extension. Its TeX is its `tex`,
        and `math_display` says whether it's display math.

    Examples
    --------
    Find the nodes of one type in a tree:

    ```{python}
    from multimark import parse, NodeType

    doc = parse("See [Python](https://python.org) and [Rust](https://rust-lang.org).")

    [
        node.url
        for event, node in doc.walk()
        if event == "enter" and node.type == NodeType.LINK
    ]
    ```
    """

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
    """The type of a list, as `Node.list_type` gives it.

    Attributes
    ----------
    NONE
        No list: the `list_type` of a node that isn't a `LIST`.

    BULLET
        A bullet list, whose items start with `-`, `+`, or `*`.

    ORDERED
        An ordered list, whose items start with a number (`1.` or `1)`).
    """

    NONE = lib.CMARK_NO_LIST
    BULLET = lib.CMARK_BULLET_LIST
    ORDERED = lib.CMARK_ORDERED_LIST


class DelimType(IntEnum):
    """The delimiter after the numbers of an ordered list, as `Node.list_delim` gives it.

    Attributes
    ----------
    NONE
        No delimiter: the `list_delim` of a bullet list, or of a node that isn't a `LIST`.

    PERIOD
        A period, as in `1.`.

    PAREN
        A closing parenthesis, as in `1)`.
    """

    NONE = lib.CMARK_NO_DELIM
    PERIOD = lib.CMARK_PERIOD_DELIM
    PAREN = lib.CMARK_PAREN_DELIM


class Node:
    """A node in the CommonMark/GFM abstract syntax tree.

    Nodes come from `parse()` and `Parser.finish()`, which give the root of a tree, and
    from `Node.new()`, which makes a node to put in one. Don't make a `Node` directly.

    A node has properties that say what it is (like `type`, `literal`, and `url`) and that
    lead to the nodes around it (like `parent`, `first_child`, and `next`), methods that
    change the tree (like `append_child()` and `unlink()`), and methods that render it, with
    the nodes under it (like `render_html()` and `to_dict()`).

    There's one `Node` for each node in a tree: getting the same node twice (as
    `node.next.previous`, say) gives the same object, so `==` and `is` agree, and nodes can
    be dict keys and be put in sets.

    A node is rendered with the options that its tree was parsed with, as in
    `markdown_to_html()` and the other renderers: those that change the output (like
    `hardbreaks`, `unsafe`, or `Options.NOBREAKS`), and the `tagfilter` extension. The
    `options` of a render method are added to them. A node that's unlinked keeps the
    options of its tree, one that's moved into another tree takes that tree's, and one from
    `Node.new()` has none.

    Examples
    --------
    Walk a tree and change it, making every `http://` link an `https://` one, then render
    it:

    ```{python}
    from multimark import parse, NodeType

    doc = parse("Visit [example](http://example.com) for details.")

    for event, node in doc.walk():
        if event == "enter" and node.type == NodeType.LINK:
            if node.url.startswith("http://"):
                node.url = node.url.replace("http://", "https://", 1)

    doc.render_html()
    ```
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
        """Make a node of the given type, which isn't in a tree.

        Put it in one with `append_child()`, `prepend_child()`, `insert_before()`,
        `insert_after()`, or `replace()`. Until then, it's the root of a tree of its own,
        which can be rendered, and which has no options to render with (see `Node`).

        Parameters
        ----------
        node_type : NodeType
            The type of node to make.

        Returns
        -------
        Node
            The new node, which has no parent and no children.

        Examples
        --------
        Make a heading, with a text node in it, and put it at the top of a document:

        ```{python}
        from multimark import Node, NodeType, parse

        doc = parse("Some content.")

        heading = Node.new(NodeType.HEADING)
        heading.heading_level = 2
        text = Node.new(NodeType.TEXT)
        text.literal = "Contents"
        heading.append_child(text)
        doc.prepend_child(heading)

        doc.render_html()
        ```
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
        """The name of the node's type, from cmark (`"heading"`, say).

        Unlike `type`, it names the nodes of every extension (`"table"`, `"strikethrough"`,
        and the rest), and tells a task list item (`"tasklist"`) from an ordinary one
        (`"item"`).
        """
        self._check_alive()
        ptr = lib.cmark_node_get_type_string(self._ptr)
        if ptr == ffi.NULL:
            return "none"
        return ffi.string(ptr).decode("utf-8")

    @property
    def parent(self) -> Node | None:
        """The parent node, or `None` for the root of a tree."""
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
        """The node's children, as an iterator that goes from the first child to the last.

        To change the children while going through them (by unlinking some, say), make a
        list of them first, with `list(node.children)`: the iterator stops early if the
        child that it's on is taken out.
        """
        self._check_alive()
        child = lib.cmark_node_first_child(self._ptr)
        while child != ffi.NULL:
            yield Node._wrap(child, self._owner)
            child = lib.cmark_node_next(child)

    # -- Node properties --

    @property
    def literal(self) -> str | None:
        """The text of a text, code, code block, or raw HTML node.

        For a footnote definition, it's the footnote's label (`"note"` for `[^note]: ...`),
        and for a footnote reference, the footnote's number (`"1"`, as the HTML shows it).
        It's `None` for other node types: the text of a heading or a paragraph is in its
        children, and the TeX of a math node is its `tex`.

        It can be set to a `str` (other values raise `TypeError`). Setting it on a footnote
        definition, or on a node that it's `None` for, raises `ValueError`.
        """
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
        """The URL of a link or image node, and `None` for other node types.

        It can be set on a link or image, to a `str` (other values raise `TypeError`).
        Setting it on another type of node raises `ValueError`.
        """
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
        """The title of a link or image node, and `None` for other node types.

        It's `"t"` for `[a](url "t")`, and `""` for a link or image without a title. It can
        be set on a link or image, to a `str` (other values raise `TypeError`). Setting it
        on another type of node raises `ValueError`.
        """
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
        """The level (1 to 6) of a `HEADING` node, and `0` for other node types.

        It can be set on a heading, to an `int` from 1 to 6 (other values raise `TypeError`,
        and other numbers `ValueError`). Setting it on another type of node raises
        `ValueError`.
        """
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
        """The type of a `LIST` node, and `ListType.NONE` for other node types.

        It's `ListType.BULLET` or `ListType.ORDERED`, and can be set on a list to either of
        them. Setting it to `ListType.NONE`, or on another type of node, raises
        `ValueError`.
        """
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
        """The delimiter after the numbers of an ordered `LIST` node.

        It's `DelimType.PERIOD` or `DelimType.PAREN`, and `DelimType.NONE` for a bullet list
        and other node types.
        """
        self._check_alive()
        return DelimType(lib.cmark_node_get_list_delim(self._ptr))

    @property
    def list_start(self) -> int:
        """The number that an ordered `LIST` node starts at, and `0` for other node types.

        It's `3` for a list that starts with `3.`, and `0` for a bullet list. It can be set
        on a list, to an `int` of `0` or more (other values raise `TypeError`, and negative
        numbers `ValueError`). Setting it on another type of node raises `ValueError`.
        """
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
        """Whether a `LIST` node is tight, and `False` for other node types.

        A list is tight when there are no blank lines between its items, and the items of a
        tight list are rendered without `<p>` tags around their text. It can be set on a
        list. Setting it on another type of node raises `ValueError`.
        """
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
        """The info string of a `CODE_BLOCK` node, and `None` for other node types.

        The info string is the text after a code block's opening fence, whose first word is
        the language of the code (`"python"`, say). It's `""` for an indented code block or
        a fence without one. It can be set on a code block, to a `str` (other values raise
        `TypeError`). Setting it on another type of node raises `ValueError`.
        """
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
        """Go through this node and the nodes under it, depth first.

        A node that can hold other nodes, like a paragraph, gives an `"enter"` event before
        its children and an `"exit"` event after them. A leaf node gives only an `"enter"`
        event: these are the `text`, `softbreak`, `linebreak`, `code`, `html_inline`,
        `code_block`, `html_block`, and `thematic_break` nodes.

        To take nodes out of the tree or move them, collect them in a list, and change the
        tree after the walk: a change in the middle of a walk can make it lose its place.

        Yields
        ------
        tuple[str, Node]
            An `(event, node)` pair for each step, where `event` is `"enter"` or `"exit"`.

        Examples
        --------
        Print the level and text of each heading:

        ```{python}
        from multimark import parse, NodeType

        doc = parse("# Intro\\n\\nSome text.\\n\\n## Usage\\n\\nMore text.\\n")

        for event, node in doc.walk():
            if event == "enter" and node.type == NodeType.HEADING:
                print(f"Level {node.heading_level}: {node.first_child.literal}")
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
        """Take this node, with the nodes under it, out of its tree.

        The node becomes the root of a tree of its own, which can be rendered or put in a
        tree again. A node with no parent is left as it is.
        """
        self._check_alive()
        if lib.cmark_node_parent(self._ptr) == ffi.NULL:
            return
        lib.cmark_node_unlink(self._ptr)
        # (this node is the root of a tree of its own now, which keeps the options of the
        # one it was in)
        self._adopt(self._owner._split(self._ptr))

    def insert_before(self, sibling: Node) -> None:
        """Put a node in the tree just before this one, as its previous sibling.

        A node that's in a tree (this one or another) is moved out of it, with the nodes
        under it.

        Parameters
        ----------
        sibling : Node
            The node to put before this one.

        Raises
        ------
        ValueError
            If this node has no parent, if its parent can't hold `sibling` (a paragraph
            can't hold another paragraph, say), or if `sibling` is this node or a node that
            it's in.
        """
        self._check_alive()
        self._check_movable(sibling)
        rc = lib.cmark_node_insert_before(self._ptr, sibling._ptr)
        if rc == 0:
            raise ValueError("Failed to insert node before")
        sibling._adopt(self._owner)

    def insert_after(self, sibling: Node) -> None:
        """Put a node in the tree just after this one, as its next sibling.

        A node that's in a tree (this one or another) is moved out of it, with the nodes
        under it.

        Parameters
        ----------
        sibling : Node
            The node to put after this one.

        Raises
        ------
        ValueError
            If this node has no parent, if its parent can't hold `sibling` (a paragraph
            can't hold another paragraph, say), or if `sibling` is this node or a node that
            it's in.
        """
        self._check_alive()
        self._check_movable(sibling)
        rc = lib.cmark_node_insert_after(self._ptr, sibling._ptr)
        if rc == 0:
            raise ValueError("Failed to insert node after")
        sibling._adopt(self._owner)

    def append_child(self, child: Node) -> None:
        """Put a node in this one, as its last child.

        A node that's in a tree (this one or another) is moved out of it, with the nodes
        under it.

        Parameters
        ----------
        child : Node
            The node to put in this one.

        Raises
        ------
        ValueError
            If this node can't hold `child` (a text node can't hold any node, and a
            paragraph can't hold another paragraph, say), or if `child` is this node or a
            node that it's in.
        """
        self._check_alive()
        self._check_movable(child)
        rc = lib.cmark_node_append_child(self._ptr, child._ptr)
        if rc == 0:
            raise ValueError("Failed to append child")
        child._adopt(self._owner)

    def prepend_child(self, child: Node) -> None:
        """Put a node in this one, as its first child.

        A node that's in a tree (this one or another) is moved out of it, with the nodes
        under it.

        Parameters
        ----------
        child : Node
            The node to put in this one.

        Raises
        ------
        ValueError
            If this node can't hold `child` (a text node can't hold any node, and a
            paragraph can't hold another paragraph, say), or if `child` is this node or a
            node that it's in.
        """
        self._check_alive()
        self._check_movable(child)
        rc = lib.cmark_node_prepend_child(self._ptr, child._ptr)
        if rc == 0:
            raise ValueError("Failed to prepend child")
        child._adopt(self._owner)

    def replace(self, new_node: Node) -> None:
        """Put a node in the tree in this one's place, and take this one out.

        This node, with the nodes under it, becomes the root of a tree of its own, as with
        `unlink()`. A `new_node` that's in a tree (this one or another) is moved out of it,
        with the nodes under it.

        Parameters
        ----------
        new_node : Node
            The node to put in this one's place.

        Raises
        ------
        ValueError
            If this node has no parent, if its parent can't hold `new_node` (a paragraph
            can't hold another paragraph, say), or if `new_node` is this node or a node that
            it's in.
        """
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
        """Render this node, with the nodes under it, as HTML.

        It's rendered with the options that its tree was parsed with (see `Node`), and the
        `tagfilter` extension if the tree was parsed with it.

        Parameters
        ----------
        sourcepos : bool
            Include `data-sourcepos` attributes on block-level HTML elements, with their
            line/column positions in the Markdown. By default, this is `False`.

        unsafe : bool
            Allow raw HTML and dangerous URLs (like `javascript:`) through to the output. By
            default, this is `False`, which replaces raw HTML with
            `<!-- raw HTML omitted -->` and blanks the dangerous URLs, unless the tree was
            parsed with `unsafe=True`.

        math_renderer : Callable[[str, bool], str] | None
            A function that renders TeX math to HTML, called as
            `math_renderer(tex, display)` for each math node, as in `markdown_to_html()`.
            The tree is left unchanged. By default, this is `None`.

        options : int
            An integer bitmask of `Options` flags, added to the options that the tree was
            parsed with. Defaults to `0`.

        Returns
        -------
        str
            The HTML.

        Raises
        ------
        TypeError
            If `math_renderer` returns something other than a `str`.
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
        """Render this node, with the nodes under it, as XML.

        Parameters
        ----------
        sourcepos : bool
            Include `sourcepos` attributes on the elements, with their line/column positions
            in the Markdown. By default, this is `False`.

        options : int
            An integer bitmask of `Options` flags, added to the options that the tree was
            parsed with (see `Node`). Defaults to `0`.

        Returns
        -------
        str
            The XML, in the CommonMark DTD.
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
        """Render this node, with the nodes under it, as LaTeX.

        Parameters
        ----------
        width : int
            The column at which to wrap output lines. Set to `0` (the default) to disable
            line wrapping entirely.

        options : int
            An integer bitmask of `Options` flags, added to the options that the tree was
            parsed with (see `Node`). Defaults to `0`.

        Returns
        -------
        str
            The LaTeX.
        """
        self._check_alive()
        result_ptr = lib.cmark_render_latex(self._ptr, self._render_options(options), width)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render")
        result = ffi.string(result_ptr).decode("utf-8", errors="replace")
        lib.free(result_ptr)
        return result

    def render_man(self, *, width: int = 0, options: int = 0) -> str:
        """Render this node, with the nodes under it, as a groff man page.

        Parameters
        ----------
        width : int
            The column at which to wrap output lines. Set to `0` (the default) to disable
            line wrapping entirely.

        options : int
            An integer bitmask of `Options` flags, added to the options that the tree was
            parsed with (see `Node`). Defaults to `0`.

        Returns
        -------
        str
            The man page, in groff.
        """
        self._check_alive()
        result_ptr = lib.cmark_render_man(self._ptr, self._render_options(options), width)
        if result_ptr == ffi.NULL:
            raise MemoryError("Failed to render")
        result = ffi.string(result_ptr).decode("utf-8", errors="replace")
        lib.free(result_ptr)
        return result

    def render_commonmark(self, *, width: int = 0, options: int = 0) -> str:
        """Render this node, with the nodes under it, as normalized CommonMark.

        Parameters
        ----------
        width : int
            The column at which to wrap output lines. Set to `0` (the default) to disable
            line wrapping entirely.

        options : int
            An integer bitmask of `Options` flags, added to the options that the tree was
            parsed with (see `Node`). Defaults to `0`.

        Returns
        -------
        str
            The CommonMark.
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
        """Render this node, with the nodes under it, as plain text.

        The text is written as `markdown_to_plaintext()` writes it. Options that change the
        parse, such as smart punctuation and extensions, have to be given when the tree is
        parsed.

        Parameters
        ----------
        width : int
            The column at which to wrap output lines, approximately. Set to `0` (the
            default) to disable line wrapping entirely. It's ignored when the tree was
            parsed with `hardbreaks=True`.

        options : int
            An integer bitmask of `Options` flags, added to the options that the tree was
            parsed with (see `Node`). Defaults to `0`.

        Returns
        -------
        str
            The plain text, which ends with a newline.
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
        `root` that holds what's left.

        Parameters
        ----------
        unsafe : bool
            Keep raw HTML (as `html` nodes) and dangerous URLs (like `javascript:`). By
            default, this is `False`, unless the tree was parsed with `unsafe=True`.

        options : int
            An integer bitmask of `Options` flags, added to the options that the tree was
            parsed with (see `Node`). Defaults to `0`.

        Returns
        -------
        dict
            The mdast node, which is a `root` for a document.

        Examples
        --------
        Get the mdast tree of a heading:

        ```{python}
        from multimark import parse

        doc = parse("# Hello, *world*!")

        doc.first_child.to_dict()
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
    text : str
        The Markdown string to parse.

    hardbreaks : bool
        Render soft line breaks (single newlines within a paragraph) as hard line breaks
        when the tree is rendered. By default, this is `False`.

    smart : bool
        Convert straight quotes to curly quotes, `--` to en-dashes, `---` to em-dashes,
        and `...` to ellipses. By default, this is `False`.

    normalize : bool
        Has no effect, and is kept for compatibility: cmark-gfm always merges adjacent
        text nodes as it parses. By default, this is `False`.

    unsafe : bool
        Allow raw HTML and dangerous URLs (like `javascript:`) through when the tree is
        rendered. By default, this is `False`.

    footnotes : bool
        Enable footnote syntax parsing. By default, this is `False`.

    extensions : Sequence[str]
        A sequence of extension names to enable. Valid names are `"table"`,
        `"strikethrough"`, `"autolink"`, `"tagfilter"`, `"tasklist"`, and `"math"`.

    options : int
        An integer bitmask of `Options` flags (e.g., `Options.SMART | Options.UNSAFE`).
        Merged via OR with any boolean keyword arguments set to `True`. Defaults to `0`.

    Returns
    -------
    Node
        The root node of the tree, whose `Node.type` is `NodeType.DOCUMENT`.

    Raises
    ------
    TypeError
        If `text` isn't a `str`, or if `extensions=` isn't a sequence of extension names (a
        single string, say).
    ValueError
        If `extensions=` names an extension that multimark doesn't have.

    Examples
    --------
    Parse a document, and look at its headings:

    ```{python}
    from multimark import parse, NodeType

    doc = parse("# Hello\\n\\nWorld!\\n\\n## Again\\n")

    for event, node in doc.walk():
        if event == "enter" and node.type == NodeType.HEADING:
            print(f"Found heading level {node.heading_level}")
    ```

    Render the tree, which gives the same HTML as `markdown_to_html()`:

    ```{python}
    doc.render_html()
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
