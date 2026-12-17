"""Record-level provenance. Historical runs are projected in memory and never rewritten."""

from __future__ import annotations

from .llm_helper import summarize_calls

TASKS = {
    "00-agent-extract": "核对外卖演示输入契约",
    "01-facts-semantic": "从未结构化的正向规则中提取有依据的约束",
    "05-paths-handling": "根据失败位置和已提交效果补充后续处理",
    "07-diff-semantic": "核对同一触发条件是否已在原文中覆盖",
}


def build_trace(data, *, historical=False):
    project, case = data["project"], data["case"]
    meta = data.get("extraction_meta") or {}
    demo = (
        case.get("demo_profile")
        or meta.get("extraction_mode")
        in ("baseline-fallback", "ecnu-max-repaired-to-baseline", "demo-template")
        or (meta.get("extraction_mode") == "rule-only" and project["project_id"] == "FOOD-DELIVERY")
    )
    calls = [dict(c) for c in (data.get("run_meta") or {}).get("calls", [])]
    if (
        historical
        and meta.get("extraction_mode") == "baseline-fallback"
        and not any(c["stage"] == "00-agent-extract" for c in calls)
    ):
        calls.insert(
            0,
            dict(
                stage="00-agent-extract",
                status="failed",
                fallback=True,
                error_type="抽取失败，旧日志缺失",
            ),
        )
    for i, c in enumerate(calls):
        c.setdefault("id", f"legacy-{i}")
        c.setdefault("status", "success")
        c["task"] = TASKS.get(c["stage"], c["stage"])
        c["adopted_ids"] = []
    rows = []

    def emit(n, kind, ident, refs, method, rule, reason, sources=(), call_id=None):
        if method in ("llm", "mixed"):
            matches = [
                c
                for c in calls
                if c["stage"].startswith(f"{n:02}-")
                and c["status"] == "success"
                and (not call_id or c["id"] == call_id)
            ]
            if len(matches) == 1:
                call_id = matches[0]["id"]
                matches[0]["adopted_ids"].append(f"{kind}:{ident}")
        rows.append(
            dict(
                stage=f"{n:02}",
                record_type=kind,
                record_id=ident,
                input_refs=list(dict.fromkeys(refs)),
                method=method,
                rule_id=None if historical else rule,
                model_call_id=call_id,
                reason=reason,
                source_ids=list(dict.fromkeys(sources)),
            )
        )

    inputs = [
        ("pre", case.get("preconditions", []), "id"),
        ("change", case.get("effects", []), "id"),
        ("guard", case.get("guards", []), "id"),
        ("handling", case.get("policies", []), "id"),
        ("review", case.get("reviews", []), "id"),
        ("step", case.get("steps", []), "id"),
        (
            "actor",
            [
                p
                for p in project.get("participants", [])
                if p["kind"] in ("external_actor", "external_service")
            ],
            "id",
        ),
        ("effect", case.get("operation_effects", []), "step_id"),
        ("state", case.get("state_machines", []), "entity"),
        ("control", case.get("controls", []), "id"),
        ("decision", case.get("decision_tables", []), "id"),
        ("context", case.get("context", []), "id"),
        (
            "shared",
            [
                c
                for c in project.get("shared_context", [])
                if c["id"] in case.get("shared_context_ids", [])
            ],
            "id",
        ),
    ]
    method = (
        "demo"
        if demo
        else "llm"
        if meta.get("extraction_mode") == "ecnu-max-validated"
        else "input"
    )
    for kind, items, key in inputs:
        for r in items:
            emit(
                0,
                kind,
                r[key],
                [],
                method,
                None,
                {
                    "input": "上游交付的原始记录",
                    "demo": "预置外卖样例，非模型抽取结果",
                    "llm": "模型核对后的输入契约",
                }[method],
                r.get("source_ids", []),
            )

    def items(k, name=None):
        return (data.get(k) or {}).get(name or k, [])

    facts = items("facts")
    for f in facts:
        refs = ["step:" + x for x in (f.get("request_id"), f["step_id"]) if x]
        refs.extend(f.get("refs", []))
        if f.get("scope") == "loop_item":
            refs.extend(
                "control:" + ctrl["id"]
                for ctrl in case.get("controls", [])
                if ctrl["kind"] == "loop" and f["step_id"] in ctrl["step_ids"]
            )
        for kind, records, key in [] if "refs" in f else inputs:
            for obj in records:
                sources = set(obj.get("source_ids", []))
                if kind == "effect":
                    for part in obj.get("effects", []) + obj.get("preconditions", []):
                        sources.update(part.get("source_ids", []))
                if sources.intersection(f["source_ids"]) and (
                    not obj.get("step_id") or obj["step_id"] == f["step_id"]
                ):
                    refs.append(kind + ":" + obj[key])
        emit(
            1,
            "fact",
            f["id"],
            refs,
            {"model": "llm", "review": "input"}.get(f["method"], "rule"),
            f["kind"] + "." + f["operator"],
            f"从 {f['step_id']} 对应的正向证据提取「{f['predicate']}」" + f.get("excluded", ""),
            f["source_ids"],
            f.get("model_call_id"),
        )
    for a in items("anchors"):
        reason = {
            "existing": "复用原交互",
            "expected_return": "标记应答缺失，不代表已收到消息",
            "derived_return": "反转原请求方向，补充失败返回",
        }[a["mode"]]
        emit(
            2,
            "anchor",
            a["id"],
            ["fact:" + x for x in a["fact_ids"]],
            "rule",
            a["mode"],
            f"{a['phase_step_id']} · {reason}，对应请求 {a.get('request_id') or '待确认'}",
        )
    for c in items("concerns"):
        emit(
            3,
            "concern",
            c["id"],
            ["anchor:" + c["anchor_id"]] + ["fact:" + x for x in c["fact_ids"]],
            "rule",
            c["key"],
            f"在 {c['anchor_id']} 挂载「{c['label']}」，同一位置的同类约束共用关注点",
        )
    for t in items("causes"):
        emit(
            4,
            "cause",
            t["id"],
            ["concern:" + t["concern_id"]] + ["fact:" + x for x in t["fact_ids"]],
            "rule",
            t.get("variant", t["concern_key"]),
            "依据 " + "、".join(t["fact_ids"]) + " 展开触发条件：" + t["condition"],
        )
    for p in items("paths"):
        model = p.get("derivation_method") == "ecnu-max"
        assertions = [p[k] for k in ("response", "flow", "state", "recovery") if p.get(k)]
        sources = [s for a in assertions for s in a.get("source_ids", [])]
        refs = ["cause:" + p["cause_id"]]
        effects = p.get("committed_effects_before_failure", [])
        refs.extend(
            ("change:" + e["id"]) if "id" in e else ("effect:" + e["step_id"]) for e in effects
        )
        refs.extend(p.get("review_refs", []))
        refs.extend(
            "fact:" + f["id"]
            for f in facts
            if f["kind"] == "handling"
            and (
                f["subject"] in [x.get("policy_id") for x in assertions]
                if "refs" in f
                else set(sources).intersection(f["source_ids"])
            )
        )
        why = (
            "模型复核原文处理范围"
            if model and case.get("version") == "rr-single-v2"
            else "模型补充后续处理"
            if model
            else "按原文处理约定推导"
            if sources
            else "采用默认处理建议，待业务核实"
        )
        if any(a.get("origin") == "default_policy" for a in assertions) and sources:
            why += "，缺失项采用默认建议"
        emit(
            5,
            "path",
            p["id"],
            refs,
            "mixed" if model else "rule",
            p.get("derivation_method"),
            f"检查失败前的 {len(effects)} 项已执行效果，{why}",
            sources,
            p.get("model_call_id"),
        )
    for g in items("generated", "scenarios"):
        why = (
            "按历史运行记录归并，未核验状态一致性"
            if historical
            else "挂载位置、影响级别、响应、流程、业务状态和恢复方式一致"
        )
        emit(
            6,
            "scenario",
            g["id"],
            ["path:" + x for x in g["path_ids"]],
            "rule",
            "group.handling.v2",
            why + f"，汇总 {len(g['cause_ids'])} 条原因",
        )
    for e in items("existing", "exceptions"):
        emit(
            7,
            "exception",
            e["id"],
            [],
            "input",
            None,
            "原文已有异常，仅用于冻结后的对照",
            e["source_ids"],
        )
    for v in items("diff", "items"):
        emit(
            7,
            "diff",
            v["cause_id"],
            ["scenario:" + v["scenario_id"], "cause:" + v["cause_id"]]
            + ["exception:" + x for x in v["exception_ids"]],
            "llm" if v.get("method") == "ecnu-max" else "rule",
            "diff.condition",
            v["reason"],
            [],
            v.get("model_call_id"),
        )
    for c in calls:
        if not c["adopted_ids"]:
            c["fallback"] = True
    return {
        "version": "rr-trace-v1",
        "historical": historical,
        "records": rows,
        "usage": summarize_calls(calls),
    }
