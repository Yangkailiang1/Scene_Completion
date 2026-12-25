"""Trace a generated scene to positive evidence separately from published E."""

from provenance.lookup import Sources

from .discovery import INVALID
from .evaluation_reader import publications
from .storage import get, safe


def existing(db, s, sid):
    results = publications(db, s)
    if not results:
        return None
    published = results[0]
    folder = safe(db.root, "evaluation", "results", s.project, s.id, published["eval_id"])
    ids = next(
        (g["members"] for g in published["completion"].get("service_groups", []) if sid in g["members"]),
        [sid],
    )
    edges = [x for x in get(safe(folder, "matches.jsonl")) if x["pair"] == "G_E" and x["left_id"] in ids]
    matches = {x["right_id"] for x in edges if x["status"] == "full"}
    members = [fact for e in get(safe(folder, "e.jsonl")) if e["id"] in matches for fact in e["members"]]
    return dict(eval_id=published["eval_id"], members=members)


def direct(rows, r, t):
    refs = set()
    for d in rows:
        for key in d["evidence"]:
            item = t["evidence"][key].get("value")
            if (
                "/data_model/entities/" in key
                and isinstance(item, dict)
                and "field_constraints/" not in key
            ):
                if item.get("id") not in d.get("targets", []):
                    continue
                if d["concern"] == "horizontal":
                    key += "/isolated"
            if "/permissions/" in key and isinstance(item, dict):
                if item.get("entity") not in d.get("targets", []) or item.get("operation") != d.get(
                    "operation"
                ):
                    continue
            if (
                "/sr_events/" in key
                and isinstance(item, dict)
                and r.get("event_id")
                and r["event_id"] != item["id"]
            ):
                continue
            refs.add(key)
            if "/steps/" in key and isinstance(item, dict):
                for i, op in enumerate(item.get("operations", [])):
                    if op["operation"] == d.get("operation") and any(
                        op["target"] == v
                        or op["target"].split(".")[0] == v
                        or v.split(".")[0] == op["target"]
                        for v in d.get("targets", [])
                    ):
                        refs.add(key + f"/operations/{i}")
                if d["concern"] == "input":
                    refs.update(
                        key + f"/input_fields/{i}" for i in range(len(item.get("input_fields", [])))
                    )
    return refs


def origins(db, s, r, t):
    result = dict(locations=[], direct=[], errors=[], existing=None)
    try:
        result["existing"] = existing(db, s, r["scenario_id"])
    except INVALID:
        result["errors"].append("已发布评审无法核对")
    keys = direct(t["stages"]["3"], r, t)
    result["direct"] = sorted(keys)
    try:
        sources = Sources(db, s)
    except INVALID:
        result["errors"].append("运行定位表失效")
        return result
    result["archived"] = bool(sources.versions)
    if not sources.versions:
        return result
    cid = r["case_id"]
    for i, step in enumerate(s.rows(cid, 1)):
        if step["step_id"] in (r["mount_step_id"], r["branch"].get("after_step_id")):
            keys.add(f"cases/{cid}.json#/steps/{i}")
    seen = set()
    for key in sorted(keys):
        try:
            for loc in sources.locations(key):
                identity = tuple(
                    (k, str(v)) for k, v in loc.items() if k not in ("ref", "document_id", "step_label")
                )
                if identity not in seen or loc.get("gap"):
                    result["locations"].append(loc)
                    seen.add(identity)
        except INVALID:
            result["errors"].append(key + " 原文或定位版本失效")
    return result
