"""Resolve JSON pointers, original text lines and read-only spreadsheet ranges."""

import csv
import json
import re
from functools import lru_cache
from hashlib import sha256
from io import BytesIO, StringIO

from scene_completion.common.paths import io_path
from workbench.storage import ensure, safe, stamp


def unique(pairs):
    data = dict(pairs)
    ensure(len(data) == len(pairs), "JSON 出现重复键")
    return data


def load(path):
    return json.loads(io_path(path).read_bytes(), object_pairs_hook=unique)


def pointer(x, ptr):
    for part in ptr.split("/")[1:]:
        k = part.replace("~1", "/").replace("~0", "~")
        if isinstance(x, list):
            ensure(bool(re.fullmatch("0|[1-9][0-9]*", k)) and int(k) < len(x), f"数组位置无效 {ptr}")
            x = x[int(k)]
        else:
            ensure(isinstance(x, dict) and k in x, f"指针未命中 {ptr}")
            x = x[k]
    return x


@lru_cache(maxsize=48)
def content(path, version, expected):
    raw = io_path(path).read_bytes()
    ensure(sha256(raw).hexdigest() == expected, f"来源摘要失效 {path.name}")
    return raw


def original(folder, doc):
    path = safe(folder, *doc["path"].split("/"))
    return content(path, stamp(path), doc["sha256"])


@lru_cache(maxsize=24)
def lines(raw):
    return raw.decode("utf-8-sig").splitlines()


@lru_cache(maxsize=16)
def table(raw, suffix, name):
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        try:
            book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
            try:
                ensure(name in book.sheetnames, "页签不存在")
                return tuple(book[name].values)
            finally:
                book.close()
        except Exception as e:
            raise ValueError(f"无法读取工作表 {name}") from e
    ensure(suffix in (".csv", ".tsv"), "不支持的表格格式")
    return tuple(
        csv.reader(StringIO(raw.decode("utf-8-sig")), delimiter="," if suffix == ".csv" else "\t")
    )


def excerpt(folder, doc, ref):
    raw = original(folder, doc)
    suffix = doc["path"].lower().rsplit(".", 1)[-1]
    ensure(doc["kind"] != "intermediate", "中间文件仅支持 via")
    if "line_start" in ref:
        ensure(suffix not in ("xlsx", "xls", "csv", "tsv", "xlsm"), "表格须使用单元格坐标")
        src = lines(raw)
        a, b = ref["line_start"], ref["line_end"]
        ensure(1 <= a <= b <= len(src), "行号越界或起止倒置")
        if "heading" in ref:
            ensure(ref["heading"] == src[a - 1].lstrip("# ").strip(), "标题不一致")
        return "\n".join(src[a - 1 : min(b, a + 19)])[:1600]
    from openpyxl.utils import range_boundaries

    name = ref.get("sheet") or ref["locator"]
    if suffix in ("csv", "tsv"):
        ensure(ref.get("locator") == doc["path"].split("/")[-1], "分隔表请用文件名定位")
    rows = table(raw, "." + suffix, name)
    left, top, right, bottom = range_boundaries(ref["cell_range"])
    ensure(
        1 <= top <= bottom <= min(len(rows), 1048576)
        and 1 <= left <= right <= min(max(map(len, rows), default=0), 16384),
        "单元格越界或起止倒置",
    )
    return "\n".join(
        " | ".join("" if c is None else str(c) for c in row[left - 1 : min(left + 15, right)])
        for row in rows[top - 1 : min(bottom, top + 19)]
    )[:1600]
