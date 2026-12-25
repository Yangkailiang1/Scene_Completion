"""Short on-disk IDs. The public IDs and all integrity checks use full hashes."""

import re
from pathlib import PurePosixPath

from scene_completion.common.io import digest
from scene_completion.common.paths import children, io_path, units
from workbench.storage import ensure, get, safe

MIN_PREFIX = 8
SHA = re.compile("[0-9a-f]{64}")


def bundle_at(folder):
    stored = get(safe(folder, "bundle.json"))
    ensure(stored, "无此修订版", 404)
    bundle = stored.copy()
    # Before short IDs the full directory name was the only version field.
    version = bundle.pop("version", folder.name)
    ensure(
        isinstance(version, str) and version.startswith(folder.name) and digest(bundle) == version,
        "建议集校验失败",
        409,
    )
    return version, bundle


def short_dir(parent, full, field, *, include_legacy=True):
    ensure(SHA.fullmatch(full), "修订标识无效", 404)
    legacy = safe(parent, "releases", full) if field == "release" else safe(parent, full)
    # A shorter colliding directory might have been archived since publication.
    taken = {p.name for p in children(parent) if full.startswith(p.name)}
    free = None
    for size in range(MIN_PREFIX, 64, 2):
        name = full[:size]
        if name not in taken:
            free = free or name
            continue
        candidate = safe(parent, name)
        if field == "version":
            actual = bundle_at(candidate)[0]
        else:
            actual = get(safe(candidate, "manifest.json"), {}).get("release", "")
        ensure(
            isinstance(actual, str) and SHA.fullmatch(actual) and actual.startswith(name),
            "导出目录摘要不符",
            409,
        )
        if actual == full:
            return candidate
    if include_legacy and io_path(legacy).is_dir():
        return legacy
    ensure(free, "无法分配导出目录", 409)
    return safe(parent, free)


def document_names(dest, sources):
    """Keep ordinary relative names. Shorten deep originals independently of their content."""
    names = {}
    used = set()
    for path in sorted(sources):
        name = path
        if units(path) > 56 or units(dest / "accepted" / path) > 220 or name.casefold() in used:
            token = digest(path)
            for size in range(12, 65, 2):
                name = token[:size] + ".md"
                if name.casefold() not in used:
                    break
            else:
                raise ValueError("无法分配文档名")
        names[path] = name
        used.add(name.casefold())
    return names


def download_name(key):
    name = key.replace("/", "-")
    if units(name) <= 72:
        return name
    return key.split("/")[0] + "-" + digest(key)[:12] + PurePosixPath(key).suffix
