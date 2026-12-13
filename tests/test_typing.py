"""The package's type annotations, which `py.typed` tells type checkers to use."""

import enum
import inspect
import os
from importlib import resources

import pytest

import multimark

PACKAGE_DIR = os.path.dirname(os.path.abspath(multimark.__file__))


def test_py_typed_is_in_the_package():
    """The package has the `py.typed` marker, which a wheel has to include."""
    assert resources.files("multimark").joinpath("py.typed").is_file()


def _public_functions():
    """The functions of the public API: functions, and the methods and properties of classes.

    Each is a name and a function, with whether its first parameter (`self` or `cls`) is
    left out of the check.
    """
    for name in multimark.__all__:
        obj = getattr(multimark, name)
        if inspect.isfunction(obj):
            yield name, obj, False
        elif inspect.isclass(obj) and not issubclass(obj, enum.Enum):
            for attr, value in vars(obj).items():
                if attr.startswith("_") and not (attr.startswith("__") and attr.endswith("__")):
                    continue
                if isinstance(value, property):
                    for part in (value.fget, value.fset, value.fdel):
                        if part is not None:
                            yield f"{name}.{attr}", part, True
                elif isinstance(value, staticmethod):
                    yield f"{name}.{attr}", value.__func__, False
                elif isinstance(value, classmethod):
                    yield f"{name}.{attr}", value.__func__, True
                elif inspect.isfunction(value):
                    yield f"{name}.{attr}", value, True


# (the methods that dataclasses write, like `__init__()` and `__eq__()`, are left out, since
# they're annotated from the fields, or are known to type checkers)
PUBLIC_FUNCTIONS = [
    (name, fn, bound)
    for name, fn, bound in _public_functions()
    if os.path.dirname(os.path.abspath(fn.__code__.co_filename)) == PACKAGE_DIR
]


def test_public_functions_found():
    names = {name for name, _, _ in PUBLIC_FUNCTIONS}
    assert {"markdown_to_html", "Parser.finish", "Node.type", "Table.to_gt"} <= names
    assert "Table.__eq__" not in names


@pytest.mark.parametrize(
    "fn, bound", [(fn, bound) for _, fn, bound in PUBLIC_FUNCTIONS],
    ids=[name for name, _, _ in PUBLIC_FUNCTIONS],
)
def test_public_function_is_annotated(fn, bound):
    """Each parameter of a public function has a type annotation, and so does what it returns."""
    signature = inspect.signature(fn)
    params = list(signature.parameters.values())[1 if bound else 0 :]
    unannotated = [p.name for p in params if p.annotation is inspect.Parameter.empty]
    assert unannotated == []
    assert signature.return_annotation is not inspect.Signature.empty
