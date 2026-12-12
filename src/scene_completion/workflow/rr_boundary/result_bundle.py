"""Project RR evidence onto the standard editable SSD result contract."""

import json
from copy import deepcopy
from itertools import product
from pathlib import Path

from scene_completion.domain.concern_registry import default_registry
from scene_completion.domain.ssd.matching import PAIRS
from scene_completion.infrastructure.storage import fingerprint
from scene_completion.workflow.rr_boundary import rules, sources
from scene_completion.workflow.rr_boundary.pilot import scenario_key

KEYS = rules.CONCERN_KEYS
RULES = {
    "required": "必填",
    "empty": "非空",
    "type": "数据类型",
    "minimum": "最小值",
    "maximum": "最大值",
    "min_length": "最小长度",
    "max_length": "最大长度",
    "max_size": "最大大小",
    "enum": "允许值",
    "format": "格式",
    "legality": "合法性",
    "unique": "唯一性",
    "immutable": "不可修改",
    "unavailable": "数据库不可用",
    "update_failed": "数据库更新失败",
    "write_failed": "数据库写入失败",
}


def _id(prefix, value):
    return prefix + "-" + fingerprint(value)[:20]


def registry():
    value = default_registry()
    for definition in value["definitions"].values():
        definition["enabled"] = False
    for label, key in {**KEYS, **rules.SCENARIO_KEYS}.items():
        value["definitions"][key] = {
            **deepcopy(value["definitions"]["service.base.request_data"]),
            "key": key,
            "label": label,
            "enabled": label in KEYS,
            "scenario_family_only": label in rules.SCENARIO_KEYS,
            "parents": [],
            "scope": "interaction",
            "layer": "base",
            "group": "business_attribute",
            "description": "RR 系统请求交互上的" + label,
        }
    value["hash"] = fingerprint({k: v for k, v in value.items() if k != "hash"})
    return value


def _refs(refs):
    return [
        {
            "document_id": ref["source_id"],
            "start_line": ref["line_start"],
            "end_line": ref["line_end"],
            "quote": ref["quote"],
            "kind": "origin",
        }
        for ref in refs
    ]


def _unique(values):
    return list({fingerprint(value): value for value in values}.values())


def _rule(cause):
    spec = cause["spec"]
    return " · ".join(
        part
        for part in (
            cause["field"],
            RULES.get(cause["rule"], cause["rule"]),
            json.dumps(spec, ensure_ascii=False) if spec is not None else None,
        )
        if part
    )


def _steps(root, result):
    # Reuse the pilot's exact case/authority checks, then include the matched
    # public responses in their original SSD Order.
    case_id, title = result["case"]["id"], result["case"]["name"]
    _, _, routes, main = sources.requirements(root, case_id)
    requests = {row["id"]: row for row in result["interactions"]}
    matches = [
        path.with_name("SSD.json")
        for path in (root / "行为模型").rglob("SysOperation.json")
        if json.loads(path.read_text(encoding="utf-8-sig")).get("use_case_id") == case_id
        and path.with_name("SSD.json").exists()
    ]
    if len(matches) != 1:
        raise ValueError("RR 用例 SSD 必须唯一")
    ssd = json.loads(matches[0].read_text(encoding="utf-8-sig"))
    if ssd["use_case"] != title:
        raise ValueError("RR 用例名称不一致")
    steps = []
    for scene in ssd["scenarios"].values():
        if scene.get("scenario_kind") != "main":
            continue
        definitions = {row["id"]: row for row in scene["interaction"]}
        for item in scene["Order"]:
            if item["kind"] != "interaction":
                continue
            row = definitions[item["ref"]]
            request = requests.get(row["id"])
            parent = next(
                (
                    step
                    for step in reversed(steps)
                    if step["direction"] == "request"
                    and step["api_id"] == row.get("api_id")
                    and step["sender"]["id"] == row["receiver"]
                    and step["receiver"]["id"] == row["sender"]
                ),
                None,
            )
            if not request and (row.get("direction") != "return" or parent is None):
                continue
            refs = [
                ref
                for raw in row.get("source_refs", [])
                if raw.get("start_line") == raw.get("end_line")
                and (ref := main.get(raw.get("start_line")))
                and raw.get("quote", "").strip() == ref["quote"].strip()
                and raw.get("document") in {"spec", ref["source_id"]}
            ]
            if not refs:
                raise ValueError("RR 交互缺少有效的主流原文依据")
            people = scene["participant"]

            def party(key):
                person = people[key]
                return {
                    "id": key,
                    "name": person["name"],
                    "type": "human" if person.get("element_type") == "human" else "service",
                    "external": person.get("kind") == "external",
                }

            fields = (
                request["fields"]
                if request
                else [f for data in row.get("data_ref", []) for f in data["fields"]]
            )
            steps.append(
                {
                    "id": row["id"],
                    "order": len(steps) + 1,
                    "kind": "interaction",
                    "layer": "RR",
                    "direction": row["direction"],
                    "sender": party(row["sender"]),
                    "receiver": party(row["receiver"]),
                    "operation": {"name": row["message"], "kinds": []},
                    "api_id": row["api_id"],
                    "entity_ids": [],
                    "parent_id": parent["id"] if not request else None,
                    "data": [
                        {
                            "id": field,
                            "name": field.split(".", 1)[-1],
                            "location": field.split(".", 1)[0],
                            "constraints": [],
                            "source_refs": _refs(refs),
                        }
                        for field in dict.fromkeys(fields)
                    ],
                    "source_refs": _refs(refs),
                    "route": routes[row["api_id"]],
                }
            )
    return steps


def build(root, result):
    root = Path(root)
    channels = {
        channel: {"concerns": [], "scenarios": [], "pending": []} for channel in ("E", "G", "GT")
    }
    comparisons = {item["test_id"]: item for item in result["comparison"]}
    concern_ids = {}
    for channel, records in result["records"].items():
        grouped = {}
        for record in records:
            if record.get("pending_reason"):
                continue
            category, anchor = (
                rules.concern_category(record["cause"]),
                record["interaction_id"],
            )
            grouped.setdefault((anchor, category), []).append(record)
        for (anchor, category), members in grouped.items():
            ident = _id(channel + "-rr-concern", [result["case"]["id"], anchor, category])
            concern_ids[channel, anchor, category] = ident
            channels[channel]["concerns"].append(
                {
                    "id": ident,
                    "step_id": anchor,
                    "target": "receiver" if category == "数据库服务可用性" else "data",
                    "key": KEYS[category],
                    "label": category,
                    "field_id": None,
                    "condition": category,
                    "status": "active" if anchor else "unbound",
                    "source_refs": _unique(
                        _refs([ref for row in members for ref in row["source_refs"]])
                    ),
                    "rr_causes": [row["cause"] for row in members],
                }
            )
        by_path = {}
        for record in records:
            category, anchor = (
                rules.concern_category(record["cause"]),
                record["interaction_id"],
            )
            base = {
                "step_id": anchor,
                "target": "receiver" if category == "数据库服务可用性" else "data",
                "key": KEYS[category],
                "label": category,
                "field_id": None,
                "concern_ids": [concern_ids[channel, anchor, category]]
                if (channel, anchor, category) in concern_ids
                else [],
            }
            if not scenario_key(record):
                channels[channel]["pending"].append(
                    {
                        **base,
                        "id": record["id"],
                        "status": "pending",
                        "condition": record["trigger"],
                        "reason": record.get("pending_reason") or "来源未明确完整处理路径",
                        "analysis": _rule(record["cause"]),
                        "expected": record["expected_result"] or "",
                        "source_refs": _refs(record["source_refs"]),
                        "rr_causes": [record["cause"]],
                    }
                )
                continue
            by_path.setdefault(scenario_key(record), []).append(record)
        for (anchor, path_hash), members in by_path.items():
            causes = _unique([row["cause"] for row in members])
            categories = [
                category
                for category in rules.CONCERN_KEYS
                if any(rules.concern_category(row["cause"]) == category for row in members)
            ]
            family = rules.scenario_family(members[0]["cause"])
            base = {
                "step_id": anchor,
                "target": "receiver" if family == rules.DATABASE_FAILURE else "data",
                "key": rules.SCENARIO_KEYS[family],
                "label": family,
                "field_id": None,
                "concern_ids": [
                    concern_ids[channel, anchor, label]
                    for label in categories
                    if (channel, anchor, label) in concern_ids
                ],
            }
            outcome = members[0]["handling"]
            expected = (
                ""
                if outcome is None
                else "；".join(
                    [
                        *(
                            [
                                f"返回 HTTP {outcome['response_status']}"
                                + (
                                    f"，error.code={outcome['error_code']}"
                                    if outcome["error_code"]
                                    else ""
                                )
                            ]
                            if outcome["response_status"]
                            else []
                        ),
                        *outcome["response_text"],
                        *outcome["actions"],
                    ]
                )
            )
            channels[channel]["scenarios"].append(
                {
                    **base,
                    "id": _id(channel + "-rr-scene", [result["case"]["id"], anchor, path_hash]),
                    "condition": family + "导致本次业务操作失败",
                    "rr_scenario_family": family,
                    "expected": expected,
                    "status": "active",
                    "analysis": "\n".join(
                        dict.fromkeys(
                            row["trigger"] + "（" + _rule(row["cause"]) + "）" for row in members
                        )
                    ),
                    "source_refs": _unique(
                        _refs([ref for row in members for ref in row["source_refs"]])
                    ),
                    "rr_causes": causes,
                    "rr_handling": outcome,
                    "handling_status": (
                        "method_policy"
                        if any(row.get("handling_origin") == "method_policy" for row in members)
                        else "documented"
                    ),
                    "rr_concern_labels": categories,
                    "rr_handling_bases": _unique(
                        [row["handling_basis"] for row in members if row.get("handling_basis")]
                    ),
                    "generation_origin": "deterministic_constraint" if channel == "G" else None,
                    "rr_records": [
                        {
                            **deepcopy(member),
                            "concern_label": rules.concern_category(member["cause"]),
                            "concern_ids": [
                                concern_ids[
                                    channel, anchor, rules.concern_category(member["cause"])
                                ]
                            ],
                            **(
                                {"comparison": deepcopy(comparisons[member["id"]])}
                                if member["id"] in comparisons
                                else {}
                            ),
                        }
                        for member in members
                    ],
                }
            )
    decisions = []
    for pair, (a, b) in PAIRS.items():
        for left, right in product(channels[a]["scenarios"], channels[b]["scenarios"]):
            if (left["step_id"], left["key"]) != (right["step_id"], right["key"]):
                continue
            lc, rc = ({fingerprint(c) for c in row["rr_causes"]} for row in (left, right))
            shared = lc & rc
            same_path = left["rr_handling"] == right["rr_handling"]
            status = (
                "full" if same_path and lc == rc else "partial" if same_path and shared else "none"
            )
            decisions.append(
                {
                    "id": _id("rr-match", [pair, left["id"], right["id"]]),
                    "pair": pair,
                    "level": "scenario",
                    "left_id": left["id"],
                    "right_id": right["id"],
                    "status": status,
                    "origin": "deterministic",
                    "reason": f"共同原因 {len(shared)} 个，左侧 {len(lc)} 个，右侧 {len(rc)} 个；"
                    + ("处理路径一致" if same_path else "处理断言不同"),
                }
            )
    return {
        "version": "ssd-case-v1",
        "case": deepcopy(result["case"]),
        "analysis_profile": "rr-boundary-v1",
        "analysis_mode": result.get("analysis_mode", "comparison"),
        "model_calls": 0,
        "steps": _steps(root, result),
        "channels": channels,
        "registry": registry(),
        "decisions": decisions,
        "pending": [],
        "documents": [
            {
                "id": filename,
                "name": filename,
                "role": role,
                "content": (root / filename).read_text(encoding="utf-8-sig"),
            }
            for filename, role in (
                [("系统需求_spec.md", "RR")]
                if result.get("analysis_mode") == "generation_only"
                else [("系统需求_spec.md", "RR"), ("recovered_usecases.json", "test")]
            )
        ],
        "rr_comparison": deepcopy(result["comparison"]),
        "rr_excluded_tests": deepcopy(result["excluded_tests"]),
    }
