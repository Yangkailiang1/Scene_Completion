"""Keep logical paths portable. Convert only at the filesystem boundary."""

import ntpath
import os
import secrets
import shutil
from contextlib import contextmanager
from pathlib import Path

_PREFIX = "\\\\?\\"
_UNC = _PREFIX + "UNC\\"


def units(value):
    """Windows counts UTF-16 code units, including both halves of a surrogate pair."""
    return len(str(value).encode("utf-16-le", "surrogatepass")) // 2


def windows_path(value):
    raw = os.fspath(value)
    if raw.startswith((_PREFIX, "\\\\.\\")):
        return raw
    absolute = ntpath.abspath(raw)
    if units(absolute) <= 240 or absolute.startswith((_PREFIX, "\\\\.\\")):
        return raw
    if absolute.startswith("\\\\"):
        return _UNC + absolute[2:]
    return _PREFIX + absolute


def io_path(path):
    if os.name == "nt":
        return Path(windows_path(path))
    return path if isinstance(path, Path) else Path(path)


def resolved(path):
    result = io_path(path).resolve()
    if os.name == "nt":
        text = str(result)
        if text.startswith(_UNC):
            return Path("\\\\" + text[len(_UNC) :])
        return Path(text.removeprefix(_PREFIX))
    return result


def is_link(path):
    target = io_path(path)
    return target.is_symlink() or (os.name == "nt" and target.is_junction())


def children(root, pattern="*"):
    """Return logical children even if enumeration requires a native prefix."""
    parent = io_path(root)
    if parent.is_dir():
        for child in parent.iterdir():
            if child.match(pattern):
                yield root / child.name


def walk(root):
    for path in children(root):
        yield path
        if not is_link(path) and io_path(path).is_dir():
            yield from walk(path)


def temporary(parent):
    io_path(parent).mkdir(parents=True, exist_ok=True)
    return parent / (".t-" + secrets.token_hex(4))


@contextmanager
def staged_directory(dest):
    """Publish an immutable tree in one rename from a short sibling directory."""
    stage = temporary(dest.parent)
    io_path(stage).mkdir(mode=0o700)
    try:
        yield stage
        if io_path(dest).exists():
            raise FileExistsError(dest)
        os.rename(io_path(stage), io_path(dest))
    except BaseException:
        # A short parent may contain long files. Remove those through the same boundary.
        if os.name == "nt":
            for path in reversed(list(walk(stage))):
                native = io_path(path)
                if native.is_dir() and not native.is_symlink():
                    native.rmdir()
                else:
                    native.unlink()
            io_path(stage).rmdir()
        else:
            shutil.rmtree(stage)
        raise
