"""Locate headings by exact title, splice into untouched UTF-8 source slices."""

import re
from hashlib import sha256

from scene_completion.common.paths import io_path
from workbench.storage import ensure, safe

EXCEPTIONS = {"已有异常分支", "异常分支", "异常场景", "异常流", "异常流程", "补充异常分支"}
ITEM = re.compile(r"^( {0,3})([-+*]|\d{1,9}[.)])([ \t]+)")
TITLE = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*)")
FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})")


def relative(path):
    ensure(isinstance(path, str) and path.lower().endswith(".md"), "只接受 Markdown 文件")
    parts = path.split("/")
    ensure(
        all(k not in ("", ".", "..") and not any(x in k for x in "\\:\x00\r\n") for k in parts),
        "原文路径不合法",
    )
    return parts


def documents(base, hashes):
    ensure(hashes, "请登记 RR 原文")
    result = {}
    for path, expected in hashes.items():
        f = safe(base, *relative(path))
        ensure(io_path(f).is_file(), f"找不到原文 {path}", 409)
        data = io_path(f).read_bytes()
        ensure(sha256(data).hexdigest() == expected, f"原文已变化，请重新定位 {path}", 409)
        result[path] = data.decode("utf-8")
    return result


def scan(lines):
    titles = []
    items = []
    fence = None
    for i, line in enumerate(lines):
        line = line.rstrip("\r\n")
        if i == 0:
            line = line.removeprefix("\ufeff")
        if fence:
            if re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line):
                fence = None
            continue
        opener = FENCE.match(line)
        if opener:
            fence = opener[1]
        elif match := TITLE.match(line):
            titles.append((i, len(match[1]), re.sub(r"\s+#+\s*$", "", match[2]).strip()))
        elif match := ITEM.match(line):
            items.append((i, match.groups()))
    return titles, items, fence


def locate(text, anchor):
    lines = text.splitlines(keepends=True)
    titles, items, fence = scan(lines)
    target = anchor.get("heading", "").strip()
    matches = [(i, h) for i, h, label in titles if label == target]
    ensure(len(matches) == 1, "用例标题不存在或不唯一")
    start, level = matches[0]

    def end(pos, h):
        return next((i for i, n, _ in titles if i > pos and n <= h), len(lines))

    stop = end(start, level)
    allowed = {anchor["section"]} if anchor.get("section") else EXCEPTIONS
    subs = [(i, h, t) for i, h, t in titles if start < i < stop and t in allowed]
    ensure(len(subs) <= 1 and (subs or not anchor.get("section")), "异常小节定位不唯一或指定标题不存在")
    heading = ""
    style = ["", "-", " "]
    if subs:
        section, h, label = subs[0]
        pos = end(section, h)
        candidates = [x for i, x in items if section < i < pos]
        if candidates:
            outer = min(len(x[0]) for x in candidates)
            style = next(x for x in reversed(candidates) if len(x[0]) == outer)
    else:
        ensure(level < 6, "标题层级无法继续嵌套")
        pos = stop
        label = "补充异常分支"
        heading = "#" * (level + 1) + " " + label
    ensure(not fence or pos < len(lines), "代码围栏未闭合")
    while pos > start and not lines[pos - 1].strip():
        pos -= 1
    return dict(
        file=anchor["file"],
        heading=target,
        section=label,
        start=start,
        end=stop,
        insert=pos,
        new_heading=heading,
        style=list(style),
    )


def context(text, loc):
    lines = text.splitlines(keepends=True)
    return dict(
        before="".join(lines[loc["start"] : loc["insert"]]),
        after="".join(lines[loc["insert"] : loc["end"]]),
    )


def render(text, groups, review):
    lines = text.splitlines(keepends=True)
    nl = next(iter(re.findall(r"\r\n|\n|\r", text)), "\n")
    for loc, entries in sorted(groups, key=lambda x: x[0]["insert"], reverse=True):
        chosen = [e for e in entries if e["status"] == "accepted" or review and e["status"] == "pending"]
        if not chosen:
            continue
        pos = loc["insert"]
        extra = []
        if not lines[pos - 1].endswith(("\n", "\r")):
            extra.append("")
        if loc["new_heading"]:
            extra.extend(["", loc["new_heading"]])
        indent, mark, gap = loc["style"]
        for j, e in enumerate(chosen, 1):
            sentence = e["edited_text"] or e["suggested_text"]
            if review:
                tag = "已接受" if e["status"] == "accepted" else "建议新增"
                extra.extend(["", f"> **{tag} · {e['step']}**", ">", "> " + sentence])
            else:
                bullet = str(int(mark[:-1]) + j) + mark[-1] if mark[0].isdigit() else mark
                extra.append(indent + bullet + gap + sentence)
        if review and pos < len(lines) and lines[pos].strip():
            extra.append("")
        lines.insert(pos, nl.join(extra) + nl)
    return "".join(lines)


def sentence(text):
    ensure(
        isinstance(text, str)
        and bool(text.strip())
        and len(text) <= 4000
        and len(text.splitlines()) == 1
        and not text.endswith(("\n", "\r"))
        and "\0" not in text,
        "建议必须是一行非空业务文字",
    )
    return text.strip()
