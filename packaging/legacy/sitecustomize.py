"""What the standard library has learned since Python 3.8, as far as OpenTeX uses it."""

import builtins
import functools
import importlib
import importlib.resources
import os
import pathlib
import sys
import tempfile

_zip = builtins.zip


def _strict(*a):
    done, its = object(), [iter(x) for x in a]
    while True:
        row = [next(i, done) for i in its]
        if all(x is done for x in row):
            return
        if any(x is done for x in row):
            raise ValueError("zip(): the arguments are not equally long")
        yield tuple(row)


class zip_(_zip):  # noqa: N801
    def __new__(cls, *a, strict=False):
        return _strict(*a) if strict else _zip(*a)


builtins.zip = zip_

if not hasattr(pathlib.PurePath, "is_relative_to"):

    def is_relative_to(self, *other):
        try:
            self.relative_to(*other)
            return True
        except ValueError:
            return False

    pathlib.PurePath.is_relative_to = is_relative_to

if not hasattr(functools, "cache"):
    functools.cache = functools.lru_cache(maxsize=None)

if not hasattr(importlib.resources, "files"):

    def files(package):
        name = package if isinstance(package, str) else package.__name__
        return pathlib.Path(importlib.import_module(name).__file__).parent

    importlib.resources.files = files

if sys.version_info < (3, 10):

    def write_text(self, data, encoding=None, errors=None, newline=None):
        with self.open("w", encoding=encoding, errors=errors, newline=newline) as f:
            return f.write(data)

    pathlib.Path.write_text = write_text

if not hasattr(pathlib.Path, "readlink"):
    pathlib.Path.readlink = lambda self: type(self)(os.readlink(self))


if sys.version_info < (3, 10):

    class TemporaryDirectory(tempfile.TemporaryDirectory):
        def __init__(self, *a, ignore_cleanup_errors=False, **kw):
            self._lenient = ignore_cleanup_errors
            super().__init__(*a, **kw)

        def cleanup(self):
            try:
                super().cleanup()
            except OSError:
                if not self._lenient:
                    raise

        def __exit__(self, *_):
            self.cleanup()

    tempfile.TemporaryDirectory = TemporaryDirectory
