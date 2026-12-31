import gc
import sys

import pytest

from multimark import (
    markdown_to_html,
    markdown_to_latex,
    markdown_to_man,
    markdown_to_commonmark,
    markdown_to_xml,
    markdown_to_plaintext,
    markdown_to_json,
    markdown_to_html_batch,
    Options,
    Parser,
    VALID_EXTENSIONS,
    chunk_markdown,
    extract_code,
    extract_tables,
    heal,
    parse,
)

ALL_RENDERERS = [
    markdown_to_html,
    markdown_to_latex,
    markdown_to_man,
    markdown_to_commonmark,
    markdown_to_xml,
    markdown_to_plaintext,
    markdown_to_json,
]


def _parse_xml(text, **kwargs):
    return parse(text, **kwargs).render_xml()


def _parser_xml(text, **kwargs):
    with Parser(**kwargs) as parser:
        parser.feed(text)
        return parser.render_xml()


def _batch_html(text, **kwargs):
    return markdown_to_html_batch([text], **kwargs)


# Everything that takes `extensions=` (each is called with the text, and returns something to
# compare)
EXTENSION_TAKERS = [
    *ALL_RENDERERS,
    _parse_xml,
    _parser_xml,
    _batch_html,
    heal,
    extract_code,
    extract_tables,
    chunk_markdown,
]


def _ids(fn):
    return fn.__name__


# ---------------------------------------------------------------------------
# Type errors: wrong input types should raise TypeError
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_none_input_raises(fn):
    """Passing None raises TypeError."""
    with pytest.raises(TypeError, match="Expected str, got NoneType"):
        fn(None)


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_bytes_input_raises(fn):
    """Passing bytes instead of str raises TypeError."""
    with pytest.raises(TypeError, match="Expected str, got bytes"):
        fn(b"hello")


@pytest.mark.parametrize("fn", [*ALL_RENDERERS, _batch_html, extract_tables], ids=_ids)
def test_bytes_input_raises_when_partial(fn):
    """The text is checked before it's healed, too."""
    with pytest.raises(TypeError, match="Expected str, got bytes"):
        fn(b"hello", partial=True)


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_int_input_raises(fn):
    """Passing an int raises TypeError."""
    with pytest.raises(TypeError, match="Expected str, got int"):
        fn(42)


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_list_input_raises(fn):
    """Passing a list raises TypeError."""
    with pytest.raises(TypeError, match="Expected str, got list"):
        fn(["hello"])


def test_batch_non_str_text_raises():
    """A text in the batch that isn't a str raises TypeError, as a single render does."""
    with pytest.raises(TypeError, match="Expected str, got bytes"):
        markdown_to_html_batch(["# One", b"# Two"])


def test_batch_takes_an_iterator():
    """The texts can be an iterator, which is read once."""
    texts = (f"# {n}" for n in range(3))
    assert markdown_to_html_batch(texts) == [f"<h1>{n}</h1>\n" for n in range(3)]


# ---------------------------------------------------------------------------
# Invalid option values
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_negative_options_no_crash(renderer):
    """Negative option value doesn't crash (undefined but shouldn't segfault)."""
    # This tests that the C library handles garbage option bits gracefully
    result = renderer("hello\n", options=-1)
    assert isinstance(result, str)


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_large_options_raises_overflow(renderer):
    """Option value exceeding 32-bit int raises OverflowError (CFFI guard)."""
    with pytest.raises(OverflowError):
        renderer("hello\n", options=0xFFFFFFFF)


# ---------------------------------------------------------------------------
# Width parameter edge cases (for renderers that accept width)
# ---------------------------------------------------------------------------


def test_latex_negative_width_no_crash():
    """Negative width doesn't crash."""
    result = markdown_to_latex("hello world\n", width=-1)
    assert isinstance(result, str)


def test_man_negative_width_no_crash():
    result = markdown_to_man("hello world\n", width=-1)
    assert isinstance(result, str)


def test_commonmark_negative_width_no_crash():
    result = markdown_to_commonmark("hello world\n", width=-1)
    assert isinstance(result, str)


def test_latex_huge_width_no_crash():
    """Extremely large width doesn't crash."""
    result = markdown_to_latex("hello world\n", width=2**30)
    assert isinstance(result, str)


def test_man_huge_width_no_crash():
    result = markdown_to_man("hello world\n", width=2**30)
    assert isinstance(result, str)


def test_commonmark_huge_width_no_crash():
    result = markdown_to_commonmark("hello world\n", width=2**30)
    assert isinstance(result, str)


# ---------------------------------------------------------------------------
# Invalid keyword argument types
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_non_int_options_raises(renderer):
    """Non-integer value for options raises TypeError."""
    with pytest.raises(TypeError):
        renderer("hello\n", options="all")


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_truthy_bool_kwargs_accepted(renderer):
    """Truthy non-bool values work (standard Python truthiness)."""
    # Python doesn't enforce strict bool — any truthy value should work
    result = renderer("hello\n", smart=1, hardbreaks=0)
    assert isinstance(result, str)


# ---------------------------------------------------------------------------
# Invalid extensions parameter
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_unknown_extension_name_raises(fn):
    """Unknown extension name raises ValueError, which lists the valid names."""
    with pytest.raises(ValueError, match="Unknown extension: 'nonexistent'. Valid extensions"):
        fn("hello\n", extensions=["nonexistent"])


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_empty_string_extension_raises(fn):
    """Empty string extension name raises ValueError."""
    with pytest.raises(ValueError, match="Unknown extension"):
        fn("hello\n", extensions=[""])


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_none_in_extensions_raises(fn):
    """None inside extensions list raises TypeError."""
    with pytest.raises(TypeError, match="Extension names must be strings, got NoneType"):
        fn("hello\n", extensions=[None])


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_int_in_extensions_raises(fn):
    """Integer in extensions list raises TypeError."""
    with pytest.raises(TypeError, match="Extension names must be strings, got int"):
        fn("hello\n", extensions=["table", 42])


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_string_extensions_raises(fn):
    """Passing a string instead of a list for extensions raises TypeError."""
    # (rather than taking "table" a character at a time, as "t", "a", "b", "l", "e")
    with pytest.raises(TypeError, match=r"like \['table'\], not a string"):
        fn("hello\n", extensions="table")


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_non_iterable_extensions_raises(fn):
    """Passing something that isn't a list of names for extensions raises TypeError."""
    with pytest.raises(TypeError, match="takes a list of extension names, got int"):
        fn("hello\n", extensions=5)


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_extensions_case_sensitive(fn):
    """Extension names are case-sensitive — uppercase should fail."""
    with pytest.raises(ValueError, match="Unknown extension"):
        fn("hello\n", extensions=["Table"])


@pytest.mark.parametrize(
    "kwargs", [dict(extensions=5), dict(extensions="table"), dict(options="all")], ids=str
)
def test_bad_parser_arguments_leave_nothing_to_free(kwargs, monkeypatch):
    """A `Parser` whose arguments are bad raises, without `__del__` failing as well."""
    unraisable = []
    monkeypatch.setattr(sys, "unraisablehook", unraisable.append)

    def make():
        with pytest.raises(TypeError):
            Parser(**kwargs)

    make()
    gc.collect()
    assert unraisable == []


# ---------------------------------------------------------------------------
# Positional argument rejection (keyword-only enforcement)
# ---------------------------------------------------------------------------


def test_positional_args_rejected_html():
    """Second positional arg is rejected (keyword-only after text)."""
    with pytest.raises(TypeError):
        markdown_to_html("hello\n", True)


def test_positional_args_rejected_latex():
    with pytest.raises(TypeError):
        markdown_to_latex("hello\n", True)


def test_positional_args_rejected_man():
    with pytest.raises(TypeError):
        markdown_to_man("hello\n", True)


def test_positional_args_rejected_xml():
    with pytest.raises(TypeError):
        markdown_to_xml("hello\n", True)


def test_positional_args_rejected_commonmark():
    with pytest.raises(TypeError):
        markdown_to_commonmark("hello\n", True)


# ---------------------------------------------------------------------------
# Unexpected keyword arguments
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_unknown_kwarg_raises(renderer):
    """Unknown keyword argument raises TypeError."""
    with pytest.raises(TypeError):
        renderer("hello\n", nonexistent_param=True)


def test_width_rejected_for_html():
    """HTML renderer doesn't accept width parameter."""
    with pytest.raises(TypeError):
        markdown_to_html("hello\n", width=80)


def test_width_rejected_for_xml():
    """XML renderer doesn't accept width parameter."""
    with pytest.raises(TypeError):
        markdown_to_xml("hello\n", width=80)


def test_sourcepos_rejected_for_latex():
    """LaTeX renderer doesn't accept sourcepos parameter."""
    with pytest.raises(TypeError):
        markdown_to_latex("hello\n", sourcepos=True)


def test_sourcepos_rejected_for_man():
    """Man renderer doesn't accept sourcepos parameter."""
    with pytest.raises(TypeError):
        markdown_to_man("hello\n", sourcepos=True)


def test_sourcepos_rejected_for_commonmark():
    """CommonMark renderer doesn't accept sourcepos parameter."""
    with pytest.raises(TypeError):
        markdown_to_commonmark("hello\n", sourcepos=True)


# ---------------------------------------------------------------------------
# Duplicate/redundant extensions (should still work, not crash)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_duplicate_extension_no_crash(renderer):
    """Passing same extension twice doesn't crash."""
    result = renderer("hello\n", extensions=["table", "table"])
    assert isinstance(result, str)


# ---------------------------------------------------------------------------
# Boolean kwargs are orthogonal (all combos shouldn't crash)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_all_bool_flags_true(renderer):
    """Enabling all boolean flags at once doesn't crash."""
    kwargs = dict(hardbreaks=True, smart=True, normalize=True, unsafe=True, footnotes=True)
    result = renderer("hello\n", **kwargs)
    assert isinstance(result, str)


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_bool_flags_with_extensions(renderer):
    """Boolean flags combined with extensions doesn't crash."""
    result = renderer(
        "hello\n",
        smart=True,
        unsafe=True,
        extensions=["table", "strikethrough"],
    )
    assert isinstance(result, str)


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_options_int_with_extensions(renderer):
    """Raw options bitmask combined with extensions doesn't crash."""
    result = renderer(
        "hello\n",
        options=Options.SMART | Options.UNSAFE,
        extensions=["autolink"],
    )
    assert isinstance(result, str)


# ---------------------------------------------------------------------------
# Empty extensions list (should behave same as no extensions)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("renderer", ALL_RENDERERS, ids=_ids)
def test_empty_extensions_same_as_none(renderer):
    """Empty extensions list produces same output as no extensions."""
    md = "**bold** text\n"
    result_no_ext = renderer(md)
    result_empty = renderer(md, extensions=[])
    assert result_no_ext == result_empty


# ---------------------------------------------------------------------------
# `extensions=None`, and extensions given as an iterator
# ---------------------------------------------------------------------------

# (it ends cut off, for `heal()`, which closes the `~~` only with "strikethrough")
EXT_TEXT = (
    "# Title\n\n| a | b |\n|---|---|\n| 1 | $x$ |\n\n```py\nx = 1\n```\n\n"
    "<xmp>raw</xmp> and ~~cut"
)
EXT_NAMES = ["table", "tagfilter", "strikethrough", "math"]


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_extensions_none_same_as_default(fn):
    """`extensions=None` is taken as no extensions."""
    assert fn(EXT_TEXT, extensions=None) == fn(EXT_TEXT)


@pytest.mark.parametrize("fn", EXTENSION_TAKERS, ids=_ids)
def test_extensions_iterator_same_as_list(fn):
    """Extensions can be given by an iterator, which is only gone through once."""
    assert fn(EXT_TEXT, extensions=iter(EXT_NAMES)) == fn(EXT_TEXT, extensions=EXT_NAMES)


def test_json_tagfilter_with_iterator():
    """Testing for "tagfilter" doesn't use up the extensions given by an iterator."""
    expected = markdown_to_json(EXT_TEXT, unsafe=True, extensions=EXT_NAMES)
    assert '"type":"table"' in expected
    assert markdown_to_json(EXT_TEXT, unsafe=True, extensions=iter(EXT_NAMES)) == expected


@pytest.mark.parametrize("renderer", [*ALL_RENDERERS, _batch_html], ids=_ids)
def test_partial_with_extensions_none(renderer):
    """`partial=True` heals the text with `extensions=None` as with no extensions."""
    md = "Some **bold"
    assert renderer(md, partial=True, extensions=None) == renderer(md, partial=True)


def test_math_renderer_with_extensions_none():
    """`math_renderer=` with `extensions=None` asks for the math extension."""
    with pytest.raises(ValueError, match="needs the 'math' extension"):
        markdown_to_html("$x$", extensions=None, math_renderer=lambda tex, display: tex)
    with Parser(extensions=None) as parser:
        parser.feed("$x$")
        with pytest.raises(ValueError, match="needs the 'math' extension"):
            parser.render_html(math_renderer=lambda tex, display: tex)


def test_math_renderer_with_iterator():
    """Testing for "math" doesn't use up the extensions given by an iterator."""
    html = markdown_to_html(
        EXT_TEXT, extensions=iter(EXT_NAMES), math_renderer=lambda tex, display: "MATH"
    )
    assert "<table>" in html
    assert "MATH" in html
