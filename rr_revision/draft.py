"""Build a reviewable initial proposal without issuing an edition or a business decision."""

from provenance.lookup import Sources
from provenance.maps import archive
from scene_completion.common.io import digest, read, write
from scene_completion.common.paths import io_path
from workbench.storage import ensure, safe

from .markdown import documents, locate, sentence
from .prepare import evidence


def only_rr(sources, name, ptr):
    rows = [
        x for x in sources.locations(name + "#" + ptr) if x.get("kind") == "rr" and "line_start" in x
    ]
    ensure(len(rows) == 1, "缺少唯一的 RR 坐标")
    return rows[0]


def step_label(sources, s, item):
    cid = item["case_id"]
    branch = item["branch"]
    pos = branch["position"]
    step = {
        "before": item["request_step_id"],
        "replace": branch.get("replaces"),
        "after": branch.get("after_step_id"),
    }[pos]
    index = next((i for i, row in enumerate(s.rows(cid, 1)) if row["step_id"] == step), None)
    ensure(index is not None, "无法找到交互步骤")
    ref = only_rr(sources, f"cases/{cid}.json", f"/steps/{index}")
    return ref, ref.get("step_label", "第" + str(ref["line_start"]) + "行") + {
        "before": "前",
        "replace": "（替代正常返回）",
        "after": "后",
    }[pos]


def draft(db, s, *, batch=None, eval_id=None):
    ensure(s.output and s.output["complete"] and not s.stale and not s.locked, "请选择完整本地运行")
    meta, items = evidence(db, s, batch, eval_id)
    folder = db.folders[s.project]
    sources = Sources(db, s)
    if not io_path(sources.folder).exists():
        archive(db.root, folder, s.manifest)
        sources = Sources(db, s)
    ensure(sources.versions, "缺少本轮原文定位表")
    dest = (
        safe(db.root, "evaluation", "data", s.project, batch)
        if batch
        else safe(db.root, "exports", s.project, s.id, "drafts", eval_id)
    )
    out = safe(dest, "anchors.json")
    report = safe(dest, "draft-report.json")
    version = digest([s.id, meta, sources.versions, digest(s.output)])
    files, cases, notes, problems, sections = {}, {}, {}, {}, {}
    texts = {}
    for cid in s.cases:
        try:
            root = only_rr(sources, f"cases/{cid}.json", "")
            path = root["path"]
            files[path] = root["sha256"]
            anchor = dict(file=path, heading=root["heading"])
            if path not in texts:
                texts.update(documents(folder, {path: root["sha256"]}))
            doc = texts[path]
            section = locate(doc, anchor)
            ensure(section["start"] + 1 == root["line_start"], "章节坐标失效")
            cases[cid] = anchor
            sections[cid] = section
        except ValueError as exc:
            problems[cid] = str(exc)
    for cid, left in sections.items():
        for other, right in sections.items():
            if (
                cid != other
                and left["file"] == right["file"]
                and left["start"] < right["end"]
                and right["start"] < left["end"]
            ):
                problems[cid] = "用例章节重叠"
                cases.pop(cid, None)
    covered = 0
    for item in items:
        if item["state"] == "covered":
            covered += 1
            continue
        sid = item["scenario_ids"][0]
        g = s.by_id[sid]
        cid = g["case_id"]
        try:
            ensure(item["state"] == "proposed", item["reason"])
            ensure(cid in cases, problems.get(cid, "缺少原文章节"))
            ref, step = step_label(sources, s, item)
            section = sections[cid]
            ensure(
                ref["path"] == section["file"]
                and section["start"] + 1 < ref["line_start"] <= ref["line_end"] <= section["end"],
                "步骤位于用例章节之外",
            )
            reason = g["reason"].rstrip("。，")
            text = sentence(" ".join(f"{step}，若{reason}，系统{g['response'].rstrip('。')}。".split()))
            notes[sid] = dict(step=step, suggested_text=text)
        except ValueError as exc:
            problems[sid] = str(exc)
            notes[sid] = dict(conflict=str(exc))
    ensure(files, "未找到任何可核对的 RR Markdown 原件")
    documents(folder, files)
    if io_path(out).exists():
        ensure(
            io_path(report).exists() and read(report)["revision"] == version,
            "检测到已有文案或来源变化，拒绝覆盖",
        )
        return out
    write(
        report,
        dict(
            revision=version,
            covered=covered,
            proposed=sum("suggested_text" in x for x in notes.values()),
            problems=problems,
        ),
    )
    write(out, dict(files=files, cases=cases, suggestions=notes))
    return out
