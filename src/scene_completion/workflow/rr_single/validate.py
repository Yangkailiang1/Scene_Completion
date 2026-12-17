"""Strict deterministic validator for frozen rr-single-v1 input contracts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator

SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "rr-single-v1.schema.json"
VERSION = "rr-single-v1"
ID_RE = re.compile(r"^[^\s/\\]+$")


def _load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _validate_definition(doc: Any, definition_name: str, file_label: str) -> list[dict[str, str]]:
    root_schema = (
        json.loads(SCHEMA_PATH.with_name("rr-single-v2.schema.json").read_text(encoding="utf-8"))
        if isinstance(doc, dict) and doc.get("version") == "rr-single-v2"
        else _load_schema()
    )
    schema = {
        "$schema": root_schema["$schema"],
        "definitions": root_schema["definitions"],
        "$ref": f"#/definitions/{definition_name}",
    }
    validator = Draft7Validator(schema)
    errors: list[dict[str, str]] = []
    for err in sorted(validator.iter_errors(doc), key=lambda e: list(e.absolute_path)):
        path = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in err.absolute_path)
        errors.append({"file": file_label, "path": path, "message": err.message})
    return errors


def _check_unique_ids(
    items: list[dict[str, Any]],
    key: str,
    file_label: str,
    list_path: str,
) -> tuple[set[str], list[dict[str, str]]]:
    seen: set[str] = set()
    errors: list[dict[str, str]] = []
    for idx, item in enumerate(items):
        val = item.get(key)
        if not isinstance(val, str):
            continue
        if val in seen:
            errors.append(
                {
                    "file": file_label,
                    "path": f"{list_path}[{idx}].{key}",
                    "message": f"duplicate id '{val}'",
                }
            )
        seen.add(val)
    return seen, errors


def validate_contract(
    project: dict[str, Any],
    case: dict[str, Any],
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate frozen project, case, and optional existing documents with cross-file checks."""
    errors: list[dict[str, str]] = []
    errors.extend(_validate_definition(project, "project", "project.json"))
    errors.extend(_validate_definition(case, "case", "case.json"))
    if existing is not None:
        errors.extend(_validate_definition(existing, "existing", "existing.json"))

    if errors:
        return {"valid": False, "errors": errors}

    if project["version"] != case["version"] or (
        existing is not None and existing["version"] != case["version"]
    ):
        return {
            "valid": False,
            "errors": [dict(file="case.json", path="version", message="mixed versions")],
        }
    if case["version"] == "rr-single-v2":
        _validate_v2(project, case, existing, errors)

    # 1. Project identity & uniqueness
    if project["project_id"] != case["project_id"]:
        errors.append(
            {
                "file": "case.json",
                "path": "$.project_id",
                "message": f"project_id '{case['project_id']}' does not match project.json '{project['project_id']}'",
            }
        )

    part_ids, e = _check_unique_ids(project["participants"], "id", "project.json", "$.participants")
    errors.extend(e)
    proj_source_ids, e = _check_unique_ids(project["sources"], "id", "project.json", "$.sources")
    errors.extend(e)

    systems = [p for p in project["participants"] if p["kind"] == "system"]
    if len(systems) != 1:
        errors.append(
            {
                "file": "project.json",
                "path": "$.participants",
                "message": f"expected exactly 1 participant with kind='system', found {len(systems)}",
            }
        )

    for idx, p in enumerate(project["participants"]):
        for sid in p["source_ids"]:
            if sid not in proj_source_ids:
                errors.append(
                    {
                        "file": "project.json",
                        "path": f"$.participants[{idx}].source_ids",
                        "message": f"unknown project source_id '{sid}'",
                    }
                )

    shared_ctx_ids, e = _check_unique_ids(
        project.get("shared_context", []), "id", "project.json", "$.shared_context"
    )
    errors.extend(e)
    for idx, ctx in enumerate(project.get("shared_context", [])):
        for sid in ctx["source_ids"]:
            if sid not in proj_source_ids:
                errors.append(
                    {
                        "file": "project.json",
                        "path": f"$.shared_context[{idx}].source_ids",
                        "message": f"unknown source_id '{sid}'",
                    }
                )

    # 2. Case sources must not collide with project sources
    case_source_ids, e = _check_unique_ids(case["sources"], "id", "case.json", "$.sources")
    errors.extend(e)
    collisions = proj_source_ids & case_source_ids
    if collisions:
        errors.append(
            {
                "file": "case.json",
                "path": "$.sources",
                "message": f"source_ids collide with project.json: {sorted(collisions)}",
            }
        )
    all_source_ids = proj_source_ids | case_source_ids

    for sid in case.get("shared_context_ids", []):
        if sid not in shared_ctx_ids:
            errors.append(
                {
                    "file": "case.json",
                    "path": "$.shared_context_ids",
                    "message": f"unknown shared_context_id '{sid}'",
                }
            )

    # 3. Steps, interaction pairing, and RR boundary enforcement
    step_ids, e = _check_unique_ids(case["steps"], "id", "case.json", "$.steps")
    errors.extend(e)
    part_by_id = {p["id"]: p for p in project["participants"]}
    step_order: dict[str, int] = {}
    step_by_id: dict[str, dict[str, Any]] = {}
    fields_by_step: dict[str, set[str]] = {}

    for idx, step in enumerate(case["steps"]):
        sid = step["id"]
        step_order[sid] = idx
        step_by_id[sid] = step
        for src in step["source_ids"]:
            if src not in all_source_ids:
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.steps[{idx}].source_ids",
                        "message": f"unknown source_id '{src}'",
                    }
                )
        if step["kind"] == "interaction":
            for side in ("sender", "receiver"):
                if step[side] not in part_ids:
                    errors.append(
                        {
                            "file": "case.json",
                            "path": f"$.steps[{idx}].{side}",
                            "message": f"unknown participant '{step[side]}'",
                        }
                    )
                elif part_by_id[step[side]]["kind"] == "internal_component":
                    errors.append(
                        {
                            "file": "case.json",
                            "path": f"$.steps[{idx}].{side}",
                            "message": f"internal_component '{step[side]}' cannot appear as an RR boundary interaction party",
                        }
                    )
            kinds = {part_by_id.get(step[k], {}).get("kind") for k in ("sender", "receiver")}
            if "system" not in kinds or not (kinds & {"external_actor", "external_service"}):
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.steps[{idx}]",
                        "message": "RR 交互必须连接当前系统与已确认的外部参与者",
                    }
                )
            fids, fe = _check_unique_ids(step["data"], "id", "case.json", f"$.steps[{idx}].data")
            errors.extend(fe)
            fields_by_step[sid] = fids
            for fidx, fld in enumerate(step["data"]):
                for src in fld.get("source_ids", []):
                    if src not in all_source_ids:
                        errors.append(
                            {
                                "file": "case.json",
                                "path": f"$.steps[{idx}].data[{fidx}].source_ids",
                                "message": f"unknown source_id '{src}'",
                            }
                        )
            if step["direction"] == "request" and step["parent_id"] is not None:
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.steps[{idx}].parent_id",
                        "message": "request interaction must have parent_id = null",
                    }
                )
            if step["direction"] == "return" and step["parent_id"] is not None:
                pid = step["parent_id"]
                if pid not in step_by_id:
                    errors.append(
                        {
                            "file": "case.json",
                            "path": f"$.steps[{idx}].parent_id",
                            "message": f"return parent_id '{pid}' must reference an earlier step",
                        }
                    )
                else:
                    parent = step_by_id[pid]
                    if parent["kind"] != "interaction" or parent["direction"] != "request":
                        errors.append(
                            {
                                "file": "case.json",
                                "path": f"$.steps[{idx}].parent_id",
                                "message": f"parent '{pid}' is not a request interaction",
                            }
                        )
                    elif (parent["sender"], parent["receiver"]) != (
                        step["receiver"],
                        step["sender"],
                    ):
                        errors.append(
                            {
                                "file": "case.json",
                                "path": f"$.steps[{idx}].parent_id",
                                "message": f"return direction ({step['sender']}->{step['receiver']}) does not reverse parent '{pid}' ({parent['sender']}->{parent['receiver']})",
                            }
                        )
        else:
            if step["executor"] not in part_ids:
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.steps[{idx}].executor",
                        "message": f"unknown executor participant '{step['executor']}'",
                    }
                )
            req_id = step["request_id"]
            if req_id is not None:
                if req_id not in step_by_id or step_by_id[req_id].get("direction") != "request":
                    errors.append(
                        {
                            "file": "case.json",
                            "path": f"$.steps[{idx}].request_id",
                            "message": f"action request_id '{req_id}' must reference an earlier interaction",
                        }
                    )
                else:
                    for fid in step.get("field_ids", []):
                        if fid not in fields_by_step.get(req_id, set()):
                            errors.append(
                                {
                                    "file": "case.json",
                                    "path": f"$.steps[{idx}].field_ids",
                                    "message": f"field_id '{fid}' not found in request '{req_id}'",
                                }
                            )

    # 4. Controls, state_machines, operation_effects, decision_tables, context
    for idx, ctrl in enumerate(case.get("controls", [])):
        for st in ctrl["step_ids"]:
            if st not in step_ids:
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.controls[{idx}].step_ids",
                        "message": f"unknown step_id '{st}'",
                    }
                )
        for src in ctrl["source_ids"]:
            if src not in all_source_ids:
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.controls[{idx}].source_ids",
                        "message": f"unknown source_id '{src}'",
                    }
                )

    for idx, sm in enumerate(case.get("state_machines", [])):
        state_set = set(sm["states"])
        for tidx, tr in enumerate(sm["transitions"]):
            if tr.get("step_id") and tr["step_id"] not in step_ids:
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.state_machines[{idx}].transitions[{tidx}].step_id",
                        "message": f"unknown step_id '{tr['step_id']}'",
                    }
                )
            if tr["from"] not in ("(NEW)", "(新建)") and tr["from"] not in state_set:
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.state_machines[{idx}].transitions[{tidx}].from",
                        "message": f"state '{tr['from']}' not in states {sm['states']}",
                    }
                )
            if tr["to"] not in ("(REJECT)", "(拒绝)") and tr["to"] not in state_set:
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.state_machines[{idx}].transitions[{tidx}].to",
                        "message": f"state '{tr['to']}' not in states {sm['states']}",
                    }
                )
            for src in tr["source_ids"]:
                if src not in all_source_ids:
                    errors.append(
                        {
                            "file": "case.json",
                            "path": f"$.state_machines[{idx}].transitions[{tidx}].source_ids",
                            "message": f"unknown source_id '{src}'",
                        }
                    )

    for idx, op in enumerate(case.get("operation_effects", [])):
        if op["step_id"] not in step_ids:
            errors.append(
                {
                    "file": "case.json",
                    "path": f"$.operation_effects[{idx}].step_id",
                    "message": f"unknown step_id '{op['step_id']}'",
                }
            )
        for pidx, pre in enumerate(op["preconditions"]):
            for src in pre["source_ids"]:
                if src not in all_source_ids:
                    errors.append(
                        {
                            "file": "case.json",
                            "path": f"$.operation_effects[{idx}].preconditions[{pidx}].source_ids",
                            "message": f"unknown source_id '{src}'",
                        }
                    )
        for eidx, eff in enumerate(op["effects"]):
            for src in eff["source_ids"]:
                if src not in all_source_ids:
                    errors.append(
                        {
                            "file": "case.json",
                            "path": f"$.operation_effects[{idx}].effects[{eidx}].source_ids",
                            "message": f"unknown source_id '{src}'",
                        }
                    )

    for idx, dt in enumerate(case.get("decision_tables", [])):
        if dt["step_id"] not in step_ids:
            errors.append(
                {
                    "file": "case.json",
                    "path": f"$.decision_tables[{idx}].step_id",
                    "message": f"unknown step_id '{dt['step_id']}'",
                }
            )

    for idx, ctx in enumerate(case.get("context", [])):
        if ctx.get("step_id") and ctx["step_id"] not in step_ids:
            errors.append(
                {
                    "file": "case.json",
                    "path": f"$.context[{idx}].step_id",
                    "message": f"unknown step_id '{ctx['step_id']}'",
                }
            )
        for src in ctx["source_ids"]:
            if src not in all_source_ids:
                errors.append(
                    {
                        "file": "case.json",
                        "path": f"$.context[{idx}].source_ids",
                        "message": f"unknown source_id '{src}'",
                    }
                )

    # 5. Optional existing.json validation (strictly isolated from case)
    if existing is not None:
        if existing["project_id"] != project["project_id"]:
            errors.append(
                {
                    "file": "existing.json",
                    "path": "$.project_id",
                    "message": "project_id mismatch with project.json",
                }
            )
        if existing["case_id"] != case["case_id"]:
            errors.append(
                {
                    "file": "existing.json",
                    "path": "$.case_id",
                    "message": "case_id mismatch with case.json",
                }
            )
        ex_src_ids, e = _check_unique_ids(existing["sources"], "id", "existing.json", "$.sources")
        errors.extend(e)
        _, e = _check_unique_ids(existing["exceptions"], "id", "existing.json", "$.exceptions")
        errors.extend(e)
        ex_allowed_sources = all_source_ids | ex_src_ids
        for idx, exc in enumerate(existing["exceptions"]):
            if exc["step_id"] is not None and exc["step_id"] not in step_ids:
                errors.append(
                    {
                        "file": "existing.json",
                        "path": f"$.exceptions[{idx}].step_id",
                        "message": f"unknown step_id '{exc['step_id']}'",
                    }
                )
            for src in exc["source_ids"]:
                if src not in ex_allowed_sources:
                    errors.append(
                        {
                            "file": "existing.json",
                            "path": f"$.exceptions[{idx}].source_ids",
                            "message": f"unknown source_id '{src}'",
                        }
                    )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "summary": {
            "project_id": project["project_id"],
            "case_id": case["case_id"],
            "participants": len(project["participants"]),
            "steps": len(case["steps"]),
            "controls": len(case.get("controls", [])),
            "state_machines": len(case.get("state_machines", [])),
            "operation_effects": len(case.get("operation_effects", [])),
            "decision_tables": len(case.get("decision_tables", [])),
            "existing_exceptions": len(existing["exceptions"]) if existing else 0,
        },
    }


def validate_input_dir(
    input_dir: Path, case_id: str, *, include_existing: bool = True
) -> dict[str, Any]:
    """Load and validate project.json, cases/{case_id}/case.json, and optional existing.json."""
    input_dir = Path(input_dir)
    proj_path = input_dir / "project.json"
    case_path = input_dir / "cases" / case_id / "case.json"
    existing_path = input_dir / "cases" / case_id / "existing.json"

    errors: list[dict[str, str]] = []
    if not proj_path.exists():
        errors.append({"file": "project.json", "path": "$", "message": "file not found"})
    if not case_path.exists():
        errors.append(
            {"file": f"cases/{case_id}/case.json", "path": "$", "message": "file not found"}
        )
    if errors:
        return {"valid": False, "errors": errors}

    project = json.loads(proj_path.read_text(encoding="utf-8"))
    case = json.loads(case_path.read_text(encoding="utf-8"))
    if case.get("case_id") != case_id:
        return {
            "valid": False,
            "errors": [
                {"file": "case.json", "path": "$.case_id", "message": "case_id 与目录不一致"}
            ],
        }
    existing = (
        json.loads(existing_path.read_text(encoding="utf-8"))
        if include_existing and existing_path.exists()
        else None
    )
    return validate_contract(project, case, existing)


def _validate_v2(project, case, existing, errors):
    steps = {s["id"]: s for s in case["steps"]}
    guards = {g["id"] for g in case.get("guards", [])}
    sources = {s["id"] for doc in (project, case) for s in doc["sources"]}
    participants = {p["id"] for p in project["participants"]}

    def check(ok, path, reason):
        if not ok:
            errors.append(dict(file="case.json", path=path, message=reason))

    def walk(o, path):
        if isinstance(o, list):
            for n, item in enumerate(o):
                walk(item, f"{path}[{n}]")
        if not isinstance(o, dict):
            return
        check(set(o.get("source_ids", [])) <= sources, path, "unknown source_id")
        if o.get("guard_id"):
            check(o["guard_id"] in guards, path, "unknown guard_id")
        if o.get("step_id"):
            check(o["step_id"] in steps, path, "unknown step_id")
        if o.get("executor"):
            check(o["executor"] in participants, path, "unknown executor")
        if "operator" in o:
            op = o["operator"]
            if op in ("all", "any", "not"):
                check(
                    bool(o.get("args")) and (op != "not" or len(o["args"]) == 1),
                    path,
                    "invalid operands",
                )
            elif op not in ("permission", "present", "valid", "parse", "unique"):
                check(o.get("value") is not None, path, "missing operand")
            if op in ("between", "length"):
                v = o.get("value")
                check(
                    isinstance(v, list)
                    and len(v) == 2
                    and all(type(x) in (float, int) for x in v)
                    and v[0] <= v[1],
                    path,
                    "invalid limits",
                )
            if op in ("in", "failure_in"):
                check(
                    isinstance(o.get("value"), list) and bool(o["value"]),
                    path,
                    "expected non-empty value list",
                )
        for k, v in o.items():
            walk(v, path + "." + k)

    for name in (
        "guards",
        "preconditions",
        "effects",
        "policies",
        "reviews",
        "controls",
        "context",
        "decision_tables",
    ):
        errors.extend(_check_unique_ids(case.get(name, []), "id", "case.json", name)[1])
    walk(case, "$")
    for source in project["sources"] + case["sources"] + (existing or {}).get("sources", []):
        check(
            source.get("line_start", 0) <= source.get("line_end", float("inf")),
            "sources",
            "reversed source range",
        )
    check(
        len({m["entity"] for m in case.get("state_machines", [])})
        == len(case.get("state_machines", [])),
        "state_machines",
        "duplicate state machine",
    )
    system = next((p["id"] for p in project["participants"] if p["kind"] == "system"), None)
    for step in steps.values():
        if step["kind"] == "action":
            check(
                step["executor"] == system,
                "steps",
                "internal action must be executed by target system",
            )
        for f in step.get("data", []):
            for rule in f.get("rules", []):
                if rule["operator"] in ("failure_in", "parse"):
                    check(
                        step.get("direction") == "return" and step.get("receiver") == system,
                        "steps",
                        "service result rule requires incoming return",
                    )
        if step.get("failure_for"):
            target = steps.get(step["failure_for"], {})
            check(
                step.get("direction") == "return"
                and step.get("parent_id") == (target.get("request_id") or target.get("id"))
                and bool(target),
                "steps",
                "invalid failure_for",
            )
    for sm in case.get("state_machines", []):
        check(
            set(sm.get("entry_states", [])) <= set(sm["states"]),
            "state_machines",
            "unknown entry state",
        )
    for pre in case.get("preconditions", []) + case.get("effects", []):
        if pre.get("scope") == "loop_item" or pre.get("item_scoped"):
            check(
                any(
                    ctrl["kind"] == "loop" and pre["step_id"] in ctrl["step_ids"]
                    for ctrl in case.get("controls", [])
                ),
                "preconditions",
                "item requires loop",
            )
    for r in case.get("reviews", []):
        check(
            all(
                a["step_id"] == r["step_id"] and set(a["source_ids"]) <= set(r["source_ids"])
                for a in r["alternatives"]
            ),
            "reviews",
            "alternatives must use supplied evidence for the same step",
        )
        check(
            len({"handling" in a for a in r["alternatives"]}) == 1, "reviews", "mixed review types"
        )
