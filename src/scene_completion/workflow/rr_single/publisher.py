"""Publish rr-single-v1 stage artifacts (00->07) and project onto ssd-case-v1 workbench."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

from scene_completion.application.project_service import Workbench
from scene_completion.application.ssd_revision_service import publish as publish_case
from scene_completion.domain.concern_registry import default_registry
from scene_completion.infrastructure.storage import fingerprint, write_json
from scene_completion.workflow.rr_single import rr_v2
from scene_completion.workflow.rr_single.stages import (
    CONCERN_LABELS,
    canonical_json_bytes,
    sha256_bytes,
)
from scene_completion.workflow.rr_single.trace import build_trace


def _id(prefix: str, value: Any) -> str:
    return prefix + "-" + fingerprint(value)[:20]


def _source_map(
    project: dict[str, Any],
    case: dict[str, Any],
    existing: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    mapping: dict[str, dict[str, Any]] = {}
    for doc in (project, case, existing or {}):
        for s in doc.get("sources", []):
            mapping[s["id"]] = s
    return mapping


def _to_refs(source_ids: list[str], smap: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for sid in source_ids:
        if sid in seen or sid not in smap:
            continue
        seen.add(sid)
        s = smap[sid]
        loc = re.match(r"L(\d+)", s.get("location", ""))
        line_start = s.get("line_start") or (int(loc[1]) if loc else 1)
        line_end = s.get("line_end") or line_start
        refs.append(
            {
                "document_id": s["document"],
                "start_line": line_start,
                "end_line": line_end,
                "quote": s.get("quote") or s.get("location") or sid,
                "kind": "origin",
            }
        )
    return refs


def build_registry(concerns_doc: dict[str, Any]) -> dict[str, Any]:
    reg = default_registry()
    for defn in reg["definitions"].values():
        defn["enabled"] = False
    base = deepcopy(reg["definitions"]["service.base.request_data"])
    labels = (
        {k: v[0] for k, v in rr_v2.RULES.items()}
        if concerns_doc.get("version") == rr_v2.VERSION
        else CONCERN_LABELS
    )
    used_keys = {c["key"] for c in concerns_doc["concerns"]} | set(labels)
    for key in sorted(used_keys):
        label = labels.get(key, key)
        reg["definitions"][key] = {
            **deepcopy(base),
            "key": key,
            "label": label,
            "enabled": key in {c["key"] for c in concerns_doc["concerns"]},
            "parents": [],
            "scope": "interaction",
            "layer": "base",
            "group": "business_attribute",
            "description": f"RR 单用例关注点：{label}",
        }
    reg["definitions"]["rr.scenario.merged"] = {
        **deepcopy(base),
        "key": "rr.scenario.merged",
        "label": "RR 系统级异常场景",
        "enabled": False,
        "scenario_family_only": True,
        "parents": [],
        "scope": "interaction",
        "layer": "base",
        "group": "business_attribute",
        "description": "按相同后续处理归并的 RR 系统级异常场景",
    }
    reg["hash"] = fingerprint({k: v for k, v in reg.items() if k != "hash"})
    return reg


def _party_obj(part: dict[str, Any]) -> dict[str, Any]:
    kind = part["kind"]
    return {
        "id": part["id"],
        "name": part["name"],
        "type": "human" if kind == "external_actor" else "service",
        "external": kind in ("external_actor", "external_service"),
        "technology": part.get("technology"),
    }


def build_ssd_bundle(
    *,
    spec_docs: list[dict[str, str]],
    project: dict[str, Any],
    case: dict[str, Any],
    existing: dict[str, Any] | None,
    facts_doc: dict[str, Any],
    anchors_doc: dict[str, Any],
    concerns_doc: dict[str, Any],
    causes_doc: dict[str, Any],
    paths_doc: dict[str, Any],
    generated_doc: dict[str, Any],
    diff_doc: dict[str, Any] | None,
    model_summary: dict[str, Any],
) -> dict[str, Any]:
    """Project rr-single-v1 outputs onto ssd-case-v1 (E and G only, GT intentionally empty)."""
    part_by_id = {p["id"]: p for p in project["participants"]}
    smap = _source_map(project, case, existing)
    fact_by_id = {f["id"]: f for f in facts_doc["facts"]}
    concern_by_id = {c["id"]: c for c in concerns_doc["concerns"]}
    cause_by_id = {t["id"]: t for t in causes_doc["causes"]}
    path_by_id = {p["id"]: p for p in paths_doc["paths"]}
    anchor_by_id = {a["id"]: a for a in anchors_doc["anchors"]}
    diff_by_cause = {item["cause_id"]: item for item in (diff_doc or {}).get("items", [])}

    # Build ordered sequence combining original RR interactions + derived/expected exception returns
    anchors_after_phase: dict[str, list[dict[str, Any]]] = {}
    for anchor in anchors_doc["anchors"]:
        if anchor["mode"] != "existing":
            anchors_after_phase.setdefault(anchor["phase_step_id"], []).append(anchor)

    steps: list[dict[str, Any]] = []
    order = 0
    for raw_step in case["steps"]:
        if raw_step["kind"] == "interaction":
            order += 1
            refs = _to_refs(raw_step["source_ids"], smap)
            steps.append(
                {
                    "id": raw_step["id"],
                    "order": order,
                    "kind": "interaction",
                    "layer": "RR",
                    "direction": raw_step["direction"],
                    "sender": _party_obj(part_by_id[raw_step["sender"]]),
                    "receiver": _party_obj(part_by_id[raw_step["receiver"]]),
                    "api_id": raw_step.get("api_id") or "",
                    "parent_id": raw_step.get("parent_id"),
                    "route": "",
                    "operation": {"name": raw_step["operation"], "kinds": []},
                    "entity_ids": [],
                    "data": [
                        {
                            "id": f["id"],
                            "name": f["name"],
                            "location": "body",
                            "constraints": f.get("constraints", []),
                            "source_refs": _to_refs(
                                f.get("source_ids") or raw_step["source_ids"], smap
                            ),
                        }
                        for f in raw_step["data"]
                    ],
                    "source_refs": refs,
                    "rr_anchor_mode": "main_flow",
                }
            )
        # Insert derived_return / expected_return anchors immediately after their phase step
        for anchor in anchors_after_phase.get(raw_step["id"], []):
            order += 1
            f_sources = [
                sid
                for fid in anchor["fact_ids"]
                if fid in fact_by_id
                for sid in fact_by_id[fid]["source_ids"]
            ]
            steps.append(
                {
                    "id": anchor["step_id"],
                    "order": order,
                    "kind": "interaction",
                    "layer": "RR",
                    "direction": "return",
                    "sender": _party_obj(part_by_id[anchor["sender"]]),
                    "receiver": _party_obj(part_by_id[anchor["receiver"]]),
                    "api_id": "",
                    "parent_id": anchor["request_id"],
                    "route": "",
                    "operation": {"name": anchor["operation"], "kinds": []},
                    "entity_ids": [],
                    "data": [
                        {
                            "id": d,
                            "name": d,
                            "location": "body",
                            "constraints": [],
                            "source_refs": [],
                        }
                        for d in anchor["data"]
                    ],
                    "source_refs": _to_refs(f_sources, smap),
                    "rr_anchor_mode": anchor["mode"],
                    "rr_phase_step_id": anchor["phase_step_id"],
                }
            )

    channels: dict[str, dict[str, list[dict[str, Any]]]] = {
        ch: {"concerns": [], "scenarios": [], "pending": []} for ch in ("E", "G", "GT")
    }

    # Populate G concerns
    for concern in concerns_doc["concerns"]:
        anchor = anchor_by_id[concern["anchor_id"]]
        f_sources = [
            sid
            for fid in concern["fact_ids"]
            if fid in fact_by_id
            for sid in fact_by_id[fid]["source_ids"]
        ]
        target = (
            "data"
            if concern["key"].startswith("data.")
            else "sender"
            if anchor["mode"] == "existing"
            else "receiver"
        )
        channels["G"]["concerns"].append(
            {
                "id": concern["id"],
                "step_id": anchor["step_id"],
                "target": target,
                "key": concern["key"],
                "label": concern["label"],
                "field_id": None,
                "condition": concern["label"],
                "status": "active",
                "source_refs": _to_refs(f_sources, smap),
                "rr_causes": [
                    {
                        "field": fact_by_id[fid].get("field_id") or fact_by_id[fid]["subject"],
                        "rule": fact_by_id[fid]["operator"],
                        "spec": fact_by_id[fid]["value"],
                    }
                    for fid in concern["fact_ids"]
                    if fid in fact_by_id
                ],
            }
        )

    # Populate G scenarios
    for sc in generated_doc["scenarios"]:
        anchor = anchor_by_id[sc["anchor_id"]]
        c_objs = [concern_by_id[cid] for cid in sc["concern_ids"]]
        t_objs = [cause_by_id[tid] for tid in sc["cause_ids"]]
        p_objs = {path_by_id[pid]["cause_id"]: path_by_id[pid] for pid in sc["path_ids"]}
        f_sources = [
            sid
            for t in t_objs
            for fid in t["fact_ids"]
            if fid in fact_by_id
            for sid in fact_by_id[fid]["source_ids"]
        ]
        channels["G"]["scenarios"].append(
            {
                "id": sc["id"],
                "step_id": anchor["step_id"],
                "target": "data" if c_objs[0]["key"].startswith("data.") else "receiver",
                "key": "rr.scenario.merged",
                "label": f"[{sc['level']}] {sc['title']}",
                "field_id": None,
                "concern_ids": sc["concern_ids"],
                "condition": sc["title"],
                "rr_scenario_family": sc["level"],
                "expected": sc["expected"],
                "status": "active",
                "analysis": "\n".join(
                    f"• {t['condition']} [{diff_by_cause.get(t['id'], {}).get('status', 'g_only')}]"
                    for t in t_objs
                ),
                "source_refs": _to_refs(f_sources, smap),
                "handling_status": (
                    "documented" if sc["handling_origin"] == "explicit" else "method_policy"
                ),
                "rr_concern_labels": [c["label"] for c in c_objs],
                "rr_causes": [
                    {
                        "field": t["id"],
                        "rule": t["concern_key"],
                        "spec": t["condition"],
                    }
                    for t in t_objs
                ],
                "rr_records": [
                    {
                        "id": t["id"],
                        "trigger": t["condition"],
                        "concern_label": concern_by_id[t["concern_id"]]["label"],
                        "concern_ids": [t["concern_id"]],
                        "cause": {
                            "field": t["id"],
                            "rule": t["concern_key"],
                            "spec": t["condition"],
                        },
                        "expected_result": sc["expected"],
                        "handling_origin": p["derivation_method"],
                        "source_refs": _to_refs(
                            [
                                sid
                                for fid in t["fact_ids"]
                                if fid in fact_by_id
                                for sid in fact_by_id[fid]["source_ids"]
                            ],
                            smap,
                        ),
                        "diff_status": diff_by_cause.get(t["id"], {}).get("status"),
                        "matched_e_ids": diff_by_cause.get(t["id"], {}).get("exception_ids", []),
                        "committed_effects_before_failure": p.get(
                            "committed_effects_before_failure", []
                        ),
                    }
                    for t in t_objs
                    for p in [p_objs[t["id"]]]
                ],
                "generation_origin": sc["derivation_method"],
            }
        )

    # Populate E (existing RR exceptions) — zero GT!
    anchor_step_by_phase: dict[str, str] = {}
    for a in anchors_doc["anchors"]:
        anchor_step_by_phase.setdefault(a["phase_step_id"], a["step_id"])

    if existing:
        for exc in existing.get("exceptions", []):
            step_id = anchor_step_by_phase.get(exc.get("step_id") or "", "") or (
                exc.get("step_id") or ""
            )
            refs = _to_refs(exc["source_ids"], smap)
            e_cid = _id("E-rr-concern", [case["case_id"], exc["id"]])
            channels["E"]["concerns"].append(
                {
                    "id": e_cid,
                    "step_id": step_id,
                    "target": "receiver",
                    "key": "rr.scenario.merged",
                    "label": f"原文异常 {exc['id']}",
                    "field_id": None,
                    "condition": exc["condition"],
                    "status": "active" if step_id else "unbound",
                    "source_refs": refs,
                }
            )
            channels["E"]["scenarios"].append(
                {
                    "id": exc["id"],
                    "step_id": step_id,
                    "target": "receiver",
                    "key": "rr.scenario.merged",
                    "label": f"原文异常 {exc['id']}",
                    "field_id": None,
                    "concern_ids": [e_cid],
                    "condition": exc["condition"],
                    "expected": exc.get("expected") or "",
                    "status": "active" if step_id else "unbound",
                    "analysis": exc["condition"],
                    "source_refs": refs,
                }
            )

    # Build E vs G scenario match decisions from 07-diff
    decisions: list[dict[str, Any]] = []
    if diff_doc:
        for sc in generated_doc["scenarios"]:
            sc_items = [it for it in diff_doc["items"] if it["scenario_id"] == sc["id"]]
            e_hits: dict[str, list[dict[str, Any]]] = {}
            for it in sc_items:
                for eid in it["exception_ids"]:
                    e_hits.setdefault(eid, []).append(it)
            for eid, matched_items in e_hits.items():
                status = "full" if len(matched_items) == len(sc_items) else "partial"
                decisions.append(
                    {
                        "id": _id("ge-match", [sc["id"], eid]),
                        "pair": "G_E",
                        "level": "scenario",
                        "left_id": sc["id"],
                        "right_id": eid,
                        "status": status,
                        "origin": matched_items[0].get("method", "rule"),
                        "reason": f"原文异常 {eid} 覆盖该场景 {len(matched_items)}/{len(sc_items)} 个触发原因；"
                        + "；".join(dict.fromkeys(i["reason"] for i in matched_items)),
                    }
                )

    return {
        "version": "ssd-case-v1",
        "case": {"id": case["case_id"], "name": case["name"]},
        "analysis_profile": "rr-single-v1",
        "analysis_mode": "rr_single_e_g" if existing else "generation_only",
        "model_calls": model_summary.get("model_calls", 0),
        "steps": steps,
        "channels": channels,
        "registry": build_registry(concerns_doc),
        "decisions": decisions,
        "pending": generated_doc.get("pending", []),
        "documents": spec_docs,
    }


def publish_to_workbench(
    *,
    data_dir: Path,
    project_name: str,
    input_dir: Path,
    run_dir: Path,
    case_id: str,
    model_summary: dict[str, Any],
    include_existing: bool = True,
) -> dict[str, Any]:
    """Publish one case or all completed cases belonging to one input project."""
    root = Path(input_dir) / "cases"
    ids = (
        sorted(p.name for p in root.iterdir() if (p / "case.json").is_file())
        if case_id == "all"
        else [case_id]
    )
    if not ids or any(Path(cid).name != cid or cid in (".", "..", "") for cid in ids):
        raise ValueError("未找到合法用例")

    def initialize(proj_root: Path) -> dict[str, Any]:
        index = None
        registry = None
        for cid in ids:
            folder = Path(run_dir) / cid
            meta = (
                json.loads((folder / "run-meta.json").read_text(encoding="utf-8"))
                if case_id == "all"
                else model_summary
            )
            entry, reg = _prepare_case(
                input_dir,
                run_dir,
                cid,
                meta,
                include_existing if case_id != "all" else (folder / "07-diff.json").is_file(),
            )(proj_root)
            if index is None:
                index, registry = entry, reg
            else:
                index["cases"].extend(entry["cases"])
                for key, v in reg["definitions"].items():
                    if v["enabled"]:
                        registry["definitions"][key] = v
        registry["hash"] = fingerprint({k: v for k, v in registry.items() if k != "hash"})
        write_json(proj_root / "run" / "registry_override.json", registry)
        write_json(proj_root / "rr-single" / "index.json", index)
        return {"case_count": len(ids)}

    service = Workbench(data_dir)
    try:
        return service.create(
            {"name": project_name, "supplied_only_default": True, "case_ids": ids},
            initialize=initialize,
        )
    finally:
        service.pool.shutdown(wait=False)


def _prepare_case(
    input_dir: Path,
    run_dir: Path,
    case_id: str,
    model_summary: dict[str, Any],
    include_existing: bool,
) -> Callable:
    input_dir = Path(input_dir)
    run_dir = Path(run_dir)
    project = json.loads((input_dir / "project.json").read_text(encoding="utf-8"))
    case = json.loads((input_dir / "cases" / case_id / "case.json").read_text(encoding="utf-8"))
    ex_path = input_dir / "cases" / case_id / "existing.json"
    existing = (
        json.loads(ex_path.read_text(encoding="utf-8"))
        if include_existing and ex_path.exists()
        else None
    )
    extract_meta_path = input_dir / "extraction_meta.json"
    extract_meta = (
        json.loads(extract_meta_path.read_text(encoding="utf-8"))
        if extract_meta_path.exists()
        else {}
    )

    facts_doc = json.loads((run_dir / case_id / "01-facts.json").read_text(encoding="utf-8"))
    anchors_doc = json.loads((run_dir / case_id / "02-anchors.json").read_text(encoding="utf-8"))
    concerns_doc = json.loads((run_dir / case_id / "03-concerns.json").read_text(encoding="utf-8"))
    causes_doc = json.loads((run_dir / case_id / "04-causes.json").read_text(encoding="utf-8"))
    paths_doc = json.loads((run_dir / case_id / "05-paths.json").read_text(encoding="utf-8"))
    generated_doc = json.loads(
        (run_dir / case_id / "06-generated.json").read_text(encoding="utf-8")
    )
    diff_path = run_dir / case_id / "07-diff.json"
    diff_doc = (
        json.loads(diff_path.read_text(encoding="utf-8"))
        if existing and diff_path.exists()
        else None
    )

    if diff_doc and (
        diff_doc["generated_sha256"]
        != sha256_bytes((run_dir / case_id / "06-generated.json").read_bytes())
        or diff_doc["existing_sha256"] != sha256_bytes(ex_path.read_bytes())
    ):
        raise ValueError("对照与冻结结果不匹配，请重新运行 diff")
    records = dict(
        project=project,
        case=case,
        facts=facts_doc,
        anchors=anchors_doc,
        concerns=concerns_doc,
        causes=causes_doc,
        paths=paths_doc,
    )
    for k, v in records.items():
        if generated_doc["snapshot"][k + "_sha256"] != sha256_bytes(canonical_json_bytes(v)):
            raise ValueError(f"冻结输入或阶段不一致: {k}")
    trace = build_trace(
        {
            **records,
            "existing": existing,
            "extraction_meta": extract_meta,
            "generated": generated_doc,
            "diff": diff_doc,
            "run_meta": model_summary,
        },
        historical=generated_doc.get("rule_version")
        not in ("rr-single-rules-v1.1", "rr-single-rules-v2"),
    )
    spec_docs: list[dict[str, str]] = []
    specs_dir = input_dir / "specs"
    if specs_dir.exists():
        for sf in sorted(specs_dir.glob("*.md")):
            role = (
                "RR"
                if "RR" in sf.name
                else "SR"
                if "SR" in sf.name
                else "AR"
                if "AR" in sf.name
                else "doc"
            )
            spec_docs.append(
                {
                    "id": sf.name,
                    "name": sf.name,
                    "role": role,
                    "content": sf.read_text(encoding="utf-8-sig"),
                }
            )

    bundle = build_ssd_bundle(
        spec_docs=spec_docs,
        project=project,
        case=case,
        existing=existing,
        facts_doc=facts_doc,
        anchors_doc=anchors_doc,
        concerns_doc=concerns_doc,
        causes_doc=causes_doc,
        paths_doc=paths_doc,
        generated_doc=generated_doc,
        diff_doc=diff_doc,
        model_summary=model_summary,
    )

    def initialize(proj_root: Path):
        rr_dir = proj_root / "rr-single" / case_id
        rr_dir.mkdir(parents=True, exist_ok=True)
        write_json(rr_dir / "00-project.json", project)
        write_json(rr_dir / "00-case.json", case)
        if existing is not None:
            write_json(rr_dir / "00-existing.json", existing)
        write_json(rr_dir / "00-extraction-meta.json", extract_meta)
        write_json(rr_dir / "01-facts.json", facts_doc)
        write_json(rr_dir / "02-anchors.json", anchors_doc)
        write_json(rr_dir / "03-concerns.json", concerns_doc)
        write_json(rr_dir / "04-causes.json", causes_doc)
        write_json(rr_dir / "05-paths.json", paths_doc)
        write_json(rr_dir / "06-generated.json", generated_doc)
        if diff_doc is not None:
            write_json(rr_dir / "07-diff.json", diff_doc)
        write_json(rr_dir / "run-meta.json", model_summary)
        write_json(rr_dir / "trace.json", trace)
        entry = {
            "version": case["version"],
            "project_id": project["project_id"],
            "name": project.get("name", project["project_id"]),
            "cases": [
                {
                    "case_id": case_id,
                    "name": case["name"],
                    "scenarios": len(generated_doc["scenarios"]),
                    "causes": len(causes_doc["causes"]),
                    "concerns": len(concerns_doc["concerns"]),
                    "existing_e": len(existing["exceptions"]) if existing else 0,
                    "diff_summary": diff_doc["summary"] if diff_doc else None,
                    "model_summary": model_summary,
                }
            ],
        }
        publish_case(proj_root, bundle)
        return entry, bundle["registry"]

    return initialize
