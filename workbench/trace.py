"""Resolve only the two standard input namespaces and only at matching revisions."""

from .storage import ensure


def evidence(s, cid, ref):
    file, _, ptr = ref.partition("#")
    source = (
        s.source() if file == "project.json" else s.source(cid) if file == f"cases/{cid}.json" else None
    )
    if source is None:
        return dict(error="输入缺失或版本变化")
    try:
        for part in ptr.split("/")[1:]:
            part = part.replace("~1", "/").replace("~0", "~")
            source = source[int(part)] if isinstance(source, list) and part.isdigit() else source[part]
        return dict(
            value=source,
            revision=s.manifest["project_revision"]
            if file == "project.json"
            else s.cases[cid]["case_revision"],
        )
    except (TypeError, ValueError, KeyError, IndexError):
        return dict(error="引用无法解析")


def trace(s, r):
    cid, step = r["case_id"], r["step_id"]
    candidate = r.get("candidate_id")
    ids = r.get("decision_ids") or ([r["decision_id"]] if r.get("decision_id") else [])
    lines = {str(i): [] for i in range(1, 8)}
    lines["3"] = (
        [x for x in s.rows(cid, 3) if x["decision_id"] in ids]
        if ids
        else [x for x in s.rows(cid, 3) if x["step_id"] == step]
    )
    inputs = {d["input_id"] for d in lines["3"]}
    lines["2"] = [
        x for x in s.rows(cid, 2) if x["input_id"] in inputs or (not ids and x["step_id"] == step)
    ]
    lines["1"] = [
        x for x in s.rows(cid, 1) if x["step_id"] in {step, r.get("mount_step_id"), *r.get("prefix", [])}
    ]
    if candidate:
        for i in range(4, 8):
            lines[str(i)] = [x for x in s.rows(cid, i) if x["candidate_id"] == candidate]
    refs = {v for row in lines["2"] + lines["3"] for v in row.get("sources", row.get("evidence", []))}
    return dict(
        stages=lines,
        absent=[k for k, v in lines.items() if not v],
        evidence={v: evidence(s, cid, v) for v in sorted(refs)},
        missing_decisions=sorted(set(ids) - {x["decision_id"] for x in lines["3"]}),
        interactions=s.rows(cid, 1),
    )


def find(s, sid):
    ensure(sid in s.by_id, "场景不存在", 404)
    return s.by_id[sid]
