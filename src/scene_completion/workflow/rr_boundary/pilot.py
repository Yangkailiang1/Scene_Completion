"""RR scenario grouping and independent cause-level comparison."""

import re
from collections import Counter
from pathlib import Path

from scene_completion.infrastructure.storage import fingerprint
from scene_completion.workflow.rr_boundary import rules, sources

BRANCH = re.compile(r"^-\s+(.+?)(?:[；;→]|->)\s*(.+)$")
SHARED = re.compile(
    r"^-\s+统一处理[（(](输入校验|字段约束|数据库异常|LLM 响应解析|支付结果)[）)]"
    r"(?:\[([\w.-]+)\])?\s*[：:]\s*(.+)$"
)
DB_REQUIRED = re.compile(r"^-\s+数据库(?:服务)?(?:必须|应保持)可用[。.]?$")


def _id(prefix, *parts):
    return f"{prefix}-{fingerprint(parts)[:12]}"


def _record(channel, interaction, cause, text, expected, refs, **details):
    outcome = rules.handling(expected)
    return {
        "id": details.pop("test_id", None)
        or _id(channel, interaction, cause, text, expected, refs),
        "channel": channel,
        "interaction_id": interaction,
        "cause": cause,
        "trigger": text,
        "expected_result": expected or None,
        "handling": outcome if expected else None,
        "path_verified": rules.verified_path(outcome),
        "source_refs": refs,
        **details,
    }


def _causes(sections):
    for ref in sections.get("请求参数", []):
        if field := sources.FIELD.match(ref["quote"]):
            for clause in re.split(r"[；;]", field[2]):
                for cause in rules.positive(field[1], clause.strip()):
                    yield cause, ref
    # Entity rules can be described alongside the response object. Only an
    # explicit scoped uniqueness rule on a submitted field is projected here.
    for ref in sections.get("成功响应", []):
        if field := re.match(r"^-\s+response\.([\w-]+)\s*[（(](.*)[）)]", ref["quote"]):
            for clause in re.split(r"[；;]", field[2]):
                for cause in rules.positive(f"body.{field[1]}", clause.strip()):
                    if (
                        cause["category"] == rules.FIELD
                        and cause["rule"] == "unique"
                        and cause["spec"]
                    ):
                        yield cause, ref


def _anchored_causes(interactions, sections, sequence):
    for cause, ref in _causes(sections):
        anchor = sources.locate(interactions, field=cause["field"], text=ref["quote"])
        if anchor or ref not in sections.get("成功响应", []):
            yield anchor, cause, [ref]

    # A service's failure belongs to its expected return, never to the
    # human-facing response or to the outgoing request carrying the same data.
    databases = []
    for step in sequence:
        if step["direction"] != "return" or not step["sender"]["external"]:
            continue
        technology = step["sender"].get("technology")
        if technology == "database":
            databases.append(step)
        for ref in step["source_refs"]:
            for cause in rules.service_causes(technology, ref["quote"]):
                yield step["id"], cause, [ref]
    for ref in sections.get("业务规则", []):
        if not DB_REQUIRED.fullmatch(ref["quote"]):
            continue
        cause = rules.cause(rules.DATABASE, "unavailable")
        if databases:
            for step in databases:
                for rule in ("unreachable", "access_failed"):
                    yield step["id"], rules.cause(rules.DATABASE, rule), [ref, *step["source_refs"]]
        else:
            # Original Mini inputs describe the database only as a precondition.
            explicit_db = any(s["receiver"].get("technology") == "database" for s in sequence)
            yield None if explicit_db else sources.locate(interactions), cause, [ref]


def _generated(interactions, sections, sequence=()):
    policies = {}
    for ref in sections.get("业务规则", []):
        if policy := SHARED.fullmatch(ref["quote"]):
            policies.setdefault((policy[1], policy[2]), []).append((policy[3], ref))
    routes = {row["id"]: row["api_id"] for row in sequence}
    found = {}
    for anchor, cause, refs in _anchored_causes(interactions, sections, sequence):
        category = cause["category"]
        matches = policies.get((category, routes.get(anchor)), policies.get((category, None), []))
        expected = ""
        ref = refs[0]
        if len(matches) == 1:
            expected, evidence = matches[0]
            refs.append(evidence)
        key = (anchor, fingerprint(cause)) if anchor else (anchor, fingerprint([cause, ref]))
        if key in found:
            current = found[key]
            current["source_refs"].extend(
                item for item in refs if item not in current["source_refs"]
            )
        else:
            trigger = rules.failure_condition(cause)
            found[key] = _record(
                "G",
                anchor,
                cause,
                trigger,
                expected,
                refs,
                handling_origin="positive_contract"
                if expected
                else ("conflicting_contracts" if len(matches) > 1 else "unspecified"),
            )
    positions = {step["id"]: i for i, step in enumerate(sequence)}
    return sorted(
        found.values(), key=lambda row: positions.get(row["interaction_id"], len(positions))
    )


def _existing(interactions, sections, fields):
    existing = []
    for ref in sections.get("已有异常分支", []):
        match = BRANCH.match(ref["quote"])
        if not match or not (cause := rules.negative(match[1], fields)):
            continue
        trigger = _display_trigger(cause, match[1])
        anchor = sources.locate(interactions, field=cause["field"], text=match[1])
        existing.append(_record("E", anchor, cause, trigger, match[2], [ref]))
    return existing


def _display_trigger(cause, original):
    if cause["category"] == rules.DATABASE:
        return {
            "unavailable": "数据库不可用",
            "update_failed": "数据库更新失败",
            "write_failed": "数据库写入失败",
        }[cause["rule"]]
    return original


def _ground(interactions, fields, contract, tests):
    ground, excluded = [], []
    for test in tests:
        location = test["source_location"]
        test_id = location["extension_id"]
        cause = rules.negative(test["trigger"], fields)
        if not cause or test["scenario_type"] in {"normal", "optional"}:
            excluded.append(
                {
                    "id": test_id,
                    "reason": "成功备选" if test["scenario_type"] == "normal" else "试点范围外",
                    "source_location": location,
                }
            )
            continue
        anchor = sources.locate(interactions, field=cause["field"], text=test["trigger"])
        constraint = (anchor, cause)
        exclusion = None
        if cause["category"] == rules.DATABASE and not any(
            constraint == (row["interaction_id"], row["cause"]) for row in contract
        ):
            exclusion = "RR 未声明该数据库触发条件"
        row = _record(
            "GT",
            anchor,
            cause,
            _display_trigger(cause, test["trigger"]),
            test["expected_result"],
            test["source_refs"],
            test_id=test_id,
            source_location=location,
        )
        # The shared importer can leave an untyped test pending when the
        # failure is a user-facing prompt. Keep explicit/ambiguous types intact.
        untyped = test["classification_reason"].startswith("没有明确场景类型或失败预期")
        if test["scenario_type"] != "exception" and not (
            untyped and rules.explicit_ui_failure(row["handling"])
        ):
            exclusion = test["classification_reason"]
        if exclusion:
            row["pending_reason"] = exclusion
        ground.append(row)
    return ground, excluded


def scenario_key(row):
    """One failure family and treatment path at one system interaction."""
    if row["interaction_id"] and row["path_verified"] and not row.get("pending_reason"):
        return row["interaction_id"], fingerprint(
            [rules.scenario_family(row["cause"]), row["handling"]]
        )
    return None


def _generation_handling(records):
    # These are the method's RR generation policies agreed for this pilot.
    # They are recommendations, not quoted requirements or recovered test outcomes.
    validation = "提示校验失败及具体原因；不执行本次业务操作；返回输入步骤"
    policies = {
        rules.INPUT: ("rr-validation-reject-return-v1", validation),
        rules.FIELD: ("rr-validation-reject-return-v1", validation),
        rules.DATABASE: ("rr-database-stop-v1", "提示数据库访问异常；停止本次业务操作"),
    }
    for row in records:
        if row.get("handling_origin") != "unspecified":
            continue
        policy = policies.get(row["cause"]["category"])
        if not policy:
            continue
        policy_id, expected = policy
        row.update(
            expected_result=expected,
            handling=rules.handling(expected),
            path_verified=True,
            handling_origin="method_policy",
            handling_basis={"id": policy_id, "description": expected},
        )


def _concerns(records):
    concerns = {}
    for row in records:
        if not (anchor := row["interaction_id"]) or row.get("pending_reason"):
            continue
        category = rules.concern_category(row["cause"])
        concern = concerns.setdefault(
            (anchor, category),
            {
                "id": _id("RR-CP", anchor, category),
                "interaction_id": anchor,
                "category": category,
                "record_ids": [],
            },
        )
        concern["record_ids"].append(row["id"])
    return list(concerns.values())


def _scenarios(records):
    grouped, pending = {}, []
    for row in records:
        if not (key := scenario_key(row)):
            reason = row.get("pending_reason") or (
                "缺少唯一 RR 交互" if not row["interaction_id"] else "来源未明确完整处理路径"
            )
            pending.append({"record_id": row["id"], "channel": row["channel"], "reason": reason})
            continue
        scenario = grouped.setdefault(
            key,
            {
                "id": _id("RR-SC", *key),
                "interaction_id": row["interaction_id"],
                "family": rules.scenario_family(row["cause"]),
                "handling": row["handling"],
                "causes": [],
            },
        )
        if cause := next((c for c in scenario["causes"] if c["cause"] == row["cause"]), None):
            cause["records"].append(row["id"])
        else:
            scenario["causes"].append(
                {
                    "cause": row["cause"],
                    "concern_id": _id(
                        "RR-CP",
                        row["interaction_id"],
                        rules.concern_category(row["cause"]),
                    ),
                    "records": [row["id"]],
                    "example_trigger": row["trigger"],
                }
            )
    return list(grouped.values()), pending


def _compare(ground, existing, generated):
    decisions = []
    for gt in ground:
        decision = {"test_id": gt["id"]}
        for name, rows in (("E", existing), ("G", generated)):
            candidates = [
                row
                for row in rows
                if gt["interaction_id"] and row["interaction_id"] == gt["interaction_id"]
            ]
            gt_key = scenario_key(gt)
            same_path = [row for row in candidates if gt_key and scenario_key(row) == gt_key]
            same_cause = [row for row in candidates if row["cause"] == gt["cause"]]
            exact = [row for row in same_path if row in same_cause]
            if exact:
                status = "匹配"
            elif not gt_key:
                status = "GT 处理或挂载待定"
            elif any(not scenario_key(row) for row in same_cause):
                status = "原因命中，处理路径待定"
            elif same_cause:
                status = "原因命中，处理断言不同"
            elif same_path:
                status = "同处理路径，缺该触发原因"
            else:
                status = "未找到对应原因和处理路径"
            decision[name] = {
                "status": status,
                "matched_record_ids": [row["id"] for row in exact],
                "same_path_record_ids": [row["id"] for row in same_path],
                "same_cause_record_ids": [row["id"] for row in same_cause],
            }
        decisions.append(decision)
    return decisions


def run(input_dir, case_id, *, generation_only=False):
    root = Path(input_dir)
    title, sections, routes, main = sources.requirements(root, case_id)
    sequence = sources.sequence(root, case_id, title, routes, main)
    interactions = sources.inputs(sequence)
    fields = sorted({field for row in interactions for field in row["fields"]})
    generated = _generated(interactions, sections, sequence)
    if generation_only:
        _generation_handling(generated)
        existing, ground, excluded = [], [], []
    else:
        existing = _existing(interactions, sections, fields)
        ground, excluded = _ground(
            interactions, fields, existing + generated, sources.tests(root, title)
        )
    records = {"G": generated, "E": existing, "GT": ground}
    evidence = generated + existing + ground
    scenarios, pending = _scenarios(evidence)
    comparison = [] if generation_only else _compare(ground, existing, generated)
    return {
        "version": "rr-boundary-pilot-v1",
        "case": {"id": case_id, "name": title},
        "model_calls": 0,
        "analysis_mode": "generation_only" if generation_only else "comparison",
        "interactions": interactions,
        "sequence": sequence,
        "records": records,
        "concerns": _concerns(evidence),
        "scenarios": scenarios,
        "pending": pending,
        "excluded_tests": excluded,
        "comparison": comparison,
        "summary": {
            "records": {channel: len(rows) for channel, rows in records.items()},
            "scenarios": len(scenarios),
            "pending_by_channel": dict(Counter(row["channel"] for row in pending)),
            "test_matches": {
                channel: dict(Counter(row[channel]["status"] for row in comparison))
                for channel in ("E", "G")
            },
        },
    }
