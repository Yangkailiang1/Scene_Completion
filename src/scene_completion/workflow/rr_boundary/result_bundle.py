"""Project RR evidence onto the standard editable SSD result contract."""

import json
from copy import deepcopy
from itertools import product
from pathlib import Path

from scene_completion.domain.concern_registry import default_registry
from scene_completion.domain.ssd.matching import PAIRS
from scene_completion.infrastructure.storage import fingerprint
from scene_completion.workflow.rr_boundary import rules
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
    "stock_limit": "库存上限",
    "invalid_json": "JSON 格式",
    "missing_field": "响应完整性",
    "wrong_type": "响应字段类型",
    "payment_failed": "支付状态",
    "insufficient_funds": "余额不足",
    "payment_declined": "支付被拒绝",
    "unreachable": "连接不可达",
    "access_failed": "访问失败",
    "unavailable": "数据库不可用",
    "update_failed": "数据库更新失败",
    "write_failed": "数据库写入失败",
}


def _id(prefix, value):
    return prefix + "-" + fingerprint(value)[:20]


def registry(results=()):
    services = {s["sender"].get("technology") for result in results for s in result["sequence"]}
    optional = {rules.LLM: "llm", "支付结果有效性": "payment"}
    value = default_registry()
    for definition in value["definitions"].values():
        definition["enabled"] = False
    for label, key in {**KEYS, **rules.SCENARIO_KEYS}.items():
        value["definitions"][key] = {
            **deepcopy(value["definitions"]["service.base.request_data"]),
            "key": key,
            "label": label,
            "enabled": label in KEYS and (label not in optional or optional[label] in services),
            "scenario_family_only": label in rules.SCENARIO_KEYS,
            "parents": [],
            "scope": "interaction",
            "layer": "base",
            "group": "business_attribute",
            "description": "RR 系统边界交互上的" + label,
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


def _steps(sequence):
    for order, row in enumerate(sequence, 1):
        refs = _refs(row["source_refs"])
        yield {
            **{
                key: row[key]
                for key in ("id", "direction", "sender", "receiver", "api_id", "parent_id", "route")
            },
            "order": order,
            "kind": "interaction",
            "layer": "RR",
            "operation": {"name": row["message"], "kinds": []},
            "entity_ids": [],
            "data": [
                {
                    "id": field,
                    "name": field.split(".", 1)[-1],
                    "location": field.split(".", 1)[0] if "." in field else "",
                    "constraints": [],
                    "source_refs": refs,
                }
                for field in row["fields"]
            ],
            "source_refs": refs,
        }


def build(root, result):
    root = Path(root)
    returns = {step["id"] for step in result["sequence"] if step["direction"] == "return"}

    def target(anchor, cause):
        if cause["category"] in rules.SERVICE_CONCERNS:
            return "sender" if anchor in returns else "receiver"
        return "data"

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
                    "target": target(anchor, members[0]["cause"]),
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
                "target": target(anchor, record["cause"]),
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
                "target": target(anchor, members[0]["cause"]),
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
                    "condition": family
                    if family in {rules.LLM_FAILURE, rules.PAYMENT_FAILURE}
                    else family + "导致本次业务操作失败",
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
        "steps": list(_steps(result["sequence"])),
        "channels": channels,
        "registry": registry([result]),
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
