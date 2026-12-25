"""A single RR main path per case, with optional immutable source labels."""

from provenance.lookup import Sources
from scene_completion.common.rr_path import PathBuilder

from .storage import ensure


def builder(s, cid):
    project = s.source() or {}
    return PathBuilder(
        s.rows(cid, 1),
        s.source(cid) or {},
        project.get("actors", []),
        project.get("data_model", {}).get("entities", []),
    )


def presentation(s, row):
    if "steps" in row:
        return row
    try:
        return row | builder(s, row["case_id"]).expand(row)
    except (KeyError, ValueError, IndexError):
        return row | dict(location_error="定位待核对")


def case_ssd(db, s, cid):
    ensure(cid in s.cases, "无此用例", 404)
    ensure(1 in s.stages[cid], "完整 SSD 暂不可用", 409)
    view = builder(s, cid)
    try:
        table = Sources(db, s).get(f"cases/{cid}.json") or {}
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        table = {}
    labels = {}
    for i, key in enumerate(view.source):
        refs = table.get("links", {}).get(f"/steps/{i}", {}).get("source_refs", [])
        values = {x["step_label"].strip() for x in refs if x.get("step_label", "").strip()}
        if len(values) == 1:
            labels[key] = values.pop()
    messages = sorted(view.messages.values(), key=lambda x: x["ordinal"])
    interactions = [
        m | dict(text=view.source.get(m["step_id"], {}).get("text"), step_label=labels.get(m["step_id"]))
        for m in messages
    ]
    status = (
        "complete"
        if view.actors and view.name
        else "partial"
        if view.actors or view.name
        else "unavailable"
    )
    return dict(
        case_id=cid,
        case_name=view.name or cid,
        case_revision=s.cases[cid].get("case_revision"),
        actors=list(view.actors.values()),
        entities=[dict(id=k, name=v["name"]) for k, v in view.entities.items()],
        interactions=interactions,
        source_status=status,
        stage_07_ready=7 in s.stages[cid],
        published=s.output is not None,
    )
