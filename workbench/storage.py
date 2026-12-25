"""Strict paths and bounded read cache. Cached JSON is never edited in place."""

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from threading import RLock

from scene_completion.common.io import load_rows
from scene_completion.common.paths import io_path, is_link

LOCK = RLock()


class Error(ValueError):
    def __init__(self, message, status=422):
        self.status = status
        super().__init__(message)


def ensure(ok, message, status=422):
    if not ok:
        raise Error(message, status)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def segment(s):
    ensure(
        isinstance(s, str) and s not in ("", ".", "..") and not any(x in s for x in "/\\:\x00"),
        "非法路径标识",
    )
    return s


def safe(root, *parts):
    p = Path(root)
    for name in parts:
        p = p / segment(name)
        ensure(not is_link(p), "不允许符号链接")
    return p


def stamp(p):
    st = io_path(p).stat()
    return st.st_mtime_ns, st.st_size, st.st_ino


@lru_cache(maxsize=1024)
def cached(path, version):
    return load_rows(path)


def get(path, default=None):
    if not io_path(path).exists():
        return default
    return cached(path, stamp(path))
