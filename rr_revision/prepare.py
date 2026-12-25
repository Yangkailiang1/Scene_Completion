"""Read evaluation's scene-level alignment. No second evidence or matching format."""

from collections import defaultdict

from evaluation.alignment import align, freeze, prepare_units
from evaluation.metrics import calculate
from scene_completion.common.io import digest, index
from workbench.diff import content_digest
from workbench.evaluation_reader import publications
from workbench.storage import Error, ensure, get, safe

from .markdown import documents, locate, sentence


def evidence(db, s, batch, eval_id):
    ensure(bool(batch) != bool(eval_id), "请选择工作批次或评审版本")
    if batch:
        folder = safe(db.root, "evaluation", "data", s.project, batch)
        frozen = get(safe(folder, "frozen.json"))
        ensure(frozen == freeze(s), "冻结 G 与当前运行不一致", 409)
        config = get(safe(folder, "completion.json"))
        e = get(safe(folder, "e.jsonl"))
        raw = get(safe(folder, "matches.jsonl"))
        ensure(isinstance(e, list) and isinstance(raw, list) and config, "缺少 E、对应文件或完成标记")
        from evaluation.packs import verify_folder

        verify_folder(folder, frozen, raw, strict=config["alignment_complete"])
        units, pending = prepare_units(frozen, e, [], config)
        edges = align(units, [x for x in raw if x["pair"] == "G_E"], pending)
        # Validate shared service memberships with the same rules as scoring.
        calculate(units, edges, pending, config, True)
        meta = dict(batch=batch, e_revision=digest(e), mapping_revision=digest([raw, config]))
    else:
        published = publications(db, s, eval_id)
        m = published["manifest"]
        config = m["completion"]
        folder = safe(db.root, "evaluation", "results", s.project, s.id, eval_id)
        units = {
            key: index(get(safe(folder, name + ".jsonl")), field)
            for key, name, field in [("G", "g_units", "scenario_id"), ("E", "e", "id")]
        }
        ensure(units["G"].keys() == s.by_id.keys(), "评审单位与本轮不符", 409)
        pending = published["pending"]
        edges = get(safe(folder, "matches.jsonl"))
        meta = {k: m[k] for k in ["batch", "eval_id", "e_revision", "mapping_revision"]}
    links = defaultdict(list)
    for edge in edges:
        if edge["pair"] == "G_E":
            links[edge["left_id"]].append(edge)
    unclear = {x.get("case_id") for x in pending if x.get("channel") == "E" and x["status"] == "pending"}
    groups = {r["members"][0]: r["members"] for r in config.get("service_groups", [])}
    members = {i for ids in groups.values() for i in ids[1:]}
    result = []
    for sid, g in units["G"].items():
        if sid in members:
            continue
        ids = groups.get(sid, [sid])
        refs = [x for i in ids for x in links[i]]
        cases = {units["G"][i]["case_id"] for i in ids}
        reason = ""
        if any(x["status"] == "full" for x in refs):
            reason = "原文已覆盖"
            state = "covered"
        elif (
            not config["e_complete"]
            or not config["alignment_complete"]
            or unclear & (cases | {None})
            or (unclear and g["template_id"] in ("timeout", "auth_failed"))
            or any(x["status"] == "pending" for x in refs)
        ):
            reason = "E 抽取或 G_E 对齐尚未确认"
            state = "blocked"
        else:
            state = "proposed"
        result.append(
            dict(
                scenario_ids=ids,
                case_id=g["case_id"],
                request_step_id=g["request_step_id"],
                branch=g["branch"],
                mount_step_id=g["mount_step_id"],
                content_digest=digest([content_digest(s.by_id[i]) for i in ids]),
                evidence=refs,
                state=state,
                reason=reason,
            )
        )
    return meta | dict(completion=config), result


def build(db, s, anchors, *, batch=None, eval_id=None):
    ensure(
        s.output and s.output["complete"] and not s.stale and not s.locked,
        "请选择完整、可写的本地运行",
        409,
    )
    meta, items = evidence(db, s, batch, eval_id)
    hashes = anchors["files"]
    docs = documents(db.folders[s.project], hashes)
    locations = {}
    problems = {}
    taken = defaultdict(list)
    cases = anchors["cases"]
    notes = anchors["suggestions"]
    ensure(cases.keys() <= s.cases.keys() and notes.keys() <= s.by_id.keys(), "锚点中存在未知用例或场景")
    for cid, anchor in cases.items():
        path = anchor["file"]
        ensure(path in docs, "用例指向未登记原文")
        try:
            loc = locate(docs[path], anchor)
            locations[cid] = loc
            taken[path].append((loc["start"], loc["end"], cid))
        except Error as exc:
            problems[cid] = str(exc)
    for rows in taken.values():
        top, owner = -1, None
        for a, b, cid in sorted(rows):
            if a < top:
                problems[cid] = problems[owner] = "用例范围重叠"
            if b > top:
                top, owner = b, cid
    for cid in problems:
        locations.pop(cid, None)
    for item in items:
        cid = item["case_id"]
        loc = locations.get(cid)
        sid = item["scenario_ids"][0]
        note = notes.get(sid, {})
        text = note.get("suggested_text", "")
        step = note.get("step", "")
        conflict = next(
            (notes[k]["conflict"] for k in item["scenario_ids"] if notes.get(k, {}).get("conflict")),
            None,
        )
        if item["state"] != "covered":
            if conflict or not loc:
                item.update(state="blocked", reason=conflict or problems.get(cid, "缺少用例定位"))
            elif item["state"] == "proposed":
                try:
                    step = sentence(step)
                    text = sentence(text)
                except Error:
                    item.update(state="blocked", reason="待补充原文步骤和完整建议文案")
        path = cases.get(cid, {}).get("file")
        identity = [s.project, cid, item["scenario_ids"], item["branch"], path, hashes.get(path)]
        item.update(
            file=path,
            heading=cases.get(cid, {}).get("heading"),
            step=step,
            suggested_text=text,
            suggestion_id=digest(identity),
            suggestion_digest=digest([identity, loc, step, text, item["content_digest"]]),
        )
    return dict(
        project_id=s.project,
        run_id=s.id,
        g_revision=digest(s.output),
        source=meta,
        files=hashes,
        locations=locations,
        items=items,
    )
