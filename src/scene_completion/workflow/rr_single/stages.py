"""Algorithm-first 7-stage pipeline for rr-single-v1 (G generation + E diff, zero GT)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from scene_completion.workflow.rr_single.food_demo import demo_path
from scene_completion.workflow.rr_single.llm_helper import EcnuJsonRunner

from . import rr_v2 as v2

VERSION = "rr-single-v1"
RULE_VERSION = "rr-single-rules-v1.1"
POLICY_VERSION = "rr-single-policy-v1.1"

CONCERN_LABELS = {
    "actor.identity.authentication": "A1 请求方身份 · 认证",
    "actor.identity.permission": "A1 请求方身份 · 授权",
    "actor.service.reject": "A2 外部服务响应 · 明确拒绝",
    "actor.service.timeout": "A2 外部服务响应 · 超时无响应",
    "actor.service.response_format": "A2 外部服务响应 · 响应格式异常",
    "data.syntax.validation": "D 消息数据 · 参数校验",
    "data.syntax.required": "D 消息数据 · 必填完整性",
    "data.syntax.type": "D 消息数据 · 数据类型",
    "data.syntax.range": "D 消息数据 · 数值范围",
    "data.syntax.length": "D 消息数据 · 长度约束",
    "data.syntax.legality": "D 消息数据 · 枚举合法性",
    "data.semantic.cross_field": "D 消息数据 · 跨字段语义约束",
    "data.unique": "D 消息数据 · 唯一性",
    "operation.pre.state": "O1 操作准入 · 对象状态",
    "operation.pre.existence": "O1 操作准入 · 目标资源存在",
    "operation.pre.dependency": "O1 操作准入 · 前置依赖与完整性",
    "operation.pre.rule": "O1 操作准入 · 业务准入规则",
    "operation.exec.internal_failure": "O2 操作执行 · 内部执行失败",
    "operation.exec.partial_completion": "O2 操作执行 · 部分完成不可逆",
    "operation.exec.batch_item_failure": "O2 操作执行 · 批次循环单项失败",
}

AUDIT_FAMILIES = [
    ("A1 请求方身份", ("actor.identity.",)),
    ("A2 外部服务响应", ("actor.service.",)),
    ("D 消息数据", ("data.",)),
    ("O1 操作准入", ("operation.pre.",)),
    ("O2 操作执行", ("operation.exec.",)),
    ("R 跨交互关系（预留）", ("relation.",)),
]


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _norm_text(text: str | None) -> str:
    if not text:
        return ""
    return " ".join(text.split()).rstrip("。")


def _parse_constraint_string(text: str) -> tuple[str, Any]:
    """Deterministically parse common structured constraint strings into (operator, value)."""
    s = text.strip()
    range_m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:<=|≤)\s*[^<=≤]+\s*(?:<=|≤)\s*(-?\d+(?:\.\d+)?)", s)
    if range_m:
        lo, hi = float(range_m.group(1)), float(range_m.group(2))
        return "range", [int(lo) if lo.is_integer() else lo, int(hi) if hi.is_integer() else hi]
    dash_range = re.search(r"(?:范围|取值)\s*[:：]?\s*(\d+)\s*[-~～]\s*(\d+)", s)
    if dash_range:
        return "range", [int(dash_range.group(1)), int(dash_range.group(2))]
    len_m = re.search(r"长度\s*[:：]?\s*(\d+)\s*[-~～.]+\s*(\d+)", s)
    if len_m:
        return "length_range", [int(len_m.group(1)), int(len_m.group(2))]
    enum_m = re.search(r"\{([^}]+)\}", s)
    if enum_m:
        vals = [v.strip() for v in re.split(r"[|,，/]", enum_m.group(1)) if v.strip()]
        if vals:
            return "enum", vals
    ge_m = re.search(r"(?:>=|≥)\s*(-?\d+(?:\.\d+)?)", s)
    if ge_m:
        val = float(ge_m.group(1))
        return "gte", int(val) if val.is_integer() else val
    if "非空" in s or "不能为空" in s or "必填" in s:
        return "non_empty", True
    if "唯一" in s or "重名" in s:
        return "unique", True
    return "text", s


def _step_index(case: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    by_id: dict[str, dict[str, Any]] = {}
    order: dict[str, int] = {}
    for i, step in enumerate(case["steps"]):
        by_id[step["id"]] = step
        order[step["id"]] = i
    return by_id, order


def _primary_external_request(
    case: dict[str, Any], part_by_id: dict[str, dict[str, Any]]
) -> str | None:
    requests = [
        s["id"]
        for s in case["steps"]
        if s.get("direction") == "request" and part_by_id[s["receiver"]]["kind"] == "system"
    ]
    return requests[0] if len(requests) == 1 else None


def _find_validation_action(
    case: dict[str, Any], request_id: str, field_id: str | None = None
) -> str | None:
    for step in case["steps"]:
        if step["kind"] == "action" and step.get("request_id") == request_id:
            fids = step.get("field_ids") or []
            if field_id and field_id in fids:
                return step["id"]
    for step in case["steps"]:
        if step["kind"] == "action" and step.get("request_id") == request_id:
            if any(k in step["operation"] for k in ("校验", "检查", "验证")):
                return step["id"]
    return None


# ---------------------------------------------------------------------------
# Stage 01: Positive Facts Extraction (Algorithm-first + optional ecnu-max)
# ---------------------------------------------------------------------------
def stage_facts(
    project: dict[str, Any],
    case: dict[str, Any],
    *,
    run_id: str,
    llm: EcnuJsonRunner | None = None,
) -> dict[str, Any]:
    if case.get("version") == v2.VERSION:
        return v2.facts(project, case, run_id, llm)
    part_by_id = {p["id"]: p for p in project["participants"]}
    step_by_id, _ = _step_index(case)
    primary_req = _primary_external_request(case, part_by_id)
    facts: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    seen_keys: set[tuple[Any, ...]] = set()

    def add_fact(
        *,
        step_id: str,
        request_id: str | None,
        subject: str,
        field_id: str | None,
        kind: str,
        predicate: str,
        operator: str,
        value: Any,
        origin: str,
        method: str,
        source_ids: list[str],
        meta: dict[str, Any] | None = None,
    ) -> None:
        bkey = (
            step_id,
            request_id,
            subject,
            field_id,
            kind,
            operator,
            json.dumps(value, ensure_ascii=False, sort_keys=True),
        )
        if bkey in seen_keys:
            return
        seen_keys.add(bkey)
        fact = {
            "id": f"F{len(facts) + 1:02d}",
            "step_id": step_id,
            "request_id": request_id,
            "subject": subject,
            "field_id": field_id,
            "kind": kind,
            "predicate": predicate,
            "operator": operator,
            "value": value,
            "origin": origin,
            "method": method,
            "source_ids": list(dict.fromkeys(source_ids)),
        }
        if method == "model":
            fact["model_call_id"] = getattr(llm, "last_call_id", None)
        if meta:
            fact["meta"] = meta
        facts.append(fact)

    # 1. Extract interaction field constraints, authentication, external service results & timeouts
    for step in case["steps"]:
        if step["kind"] != "interaction":
            continue
        sender_kind = part_by_id.get(step["sender"], {}).get("kind")
        receiver_kind = part_by_id.get(step["receiver"], {}).get("kind")

        if step["direction"] == "request" and receiver_kind == "external_service":
            if step.get("timeout_seconds"):
                add_fact(
                    step_id=step["id"],
                    request_id=step["id"],
                    subject=part_by_id[step["receiver"]]["name"],
                    field_id=None,
                    kind="external_timeout",
                    predicate=f"调用 {part_by_id[step['receiver']]['name']} 超时阈值 {step['timeout_seconds']} 秒",
                    operator="timeout_seconds",
                    value=step["timeout_seconds"],
                    origin="explicit",
                    method="rule",
                    source_ids=step["source_ids"],
                )

        if step["direction"] == "return" and sender_kind == "external_service":
            for fld in step["data"]:
                f_sources = fld.get("source_ids") or step["source_ids"]
                terms = " ".join(fld.get("constraints", []))
                rejected = re.findall(
                    r"\b(?:FAIL(?:ED|URE)?|REJECT(?:ED)?|DENIED|DECLINED|ERROR)\b|拒绝|失败",
                    terms,
                    re.I,
                )
                if rejected:
                    add_fact(
                        step_id=step["id"],
                        request_id=step["parent_id"],
                        subject=part_by_id[step["sender"]]["name"],
                        field_id=fld["id"],
                        kind="external_result",
                        predicate=f"{part_by_id[step['sender']]['name']} 返回状态 {fld['name']} 可为失败/拒绝",
                        operator="status_failed",
                        value=" / ".join(dict.fromkeys(rejected)),
                        origin="explicit",
                        method="rule",
                        source_ids=f_sources,
                        meta={"constraints": fld.get("constraints", [])},
                    )
                elif re.search(r"格式|schema|JSON|解析", terms, re.I):
                    add_fact(
                        step_id=step["id"],
                        request_id=step["parent_id"],
                        subject=part_by_id[step["sender"]]["name"],
                        field_id=fld["id"],
                        kind="external_result",
                        predicate=f"{fld['name']} 要求 {terms}",
                        operator="format",
                        value=terms,
                        origin="explicit",
                        method="rule",
                        source_ids=f_sources,
                    )
            continue

        if step["direction"] == "request" and receiver_kind == "system":
            for fld in step["data"]:
                f_sources = fld.get("source_ids") or step["source_ids"]
                val_step = _find_validation_action(case, step["id"], fld["id"]) or step["id"]
                if fld.get("role") == "authentication":
                    add_fact(
                        step_id=val_step,
                        request_id=step["id"],
                        subject=part_by_id[step["sender"]]["name"],
                        field_id=fld["id"],
                        kind="authentication",
                        predicate=f"{fld['name']} 必须有效且未过期",
                        operator="valid_credential",
                        value=True,
                        origin="explicit",
                        method="rule",
                        source_ids=f_sources,
                        meta={"constraints": fld.get("constraints", [])},
                    )
                    continue
                if fld.get("required") is True:
                    add_fact(
                        step_id=val_step,
                        request_id=step["id"],
                        subject=fld["name"],
                        field_id=fld["id"],
                        kind="input",
                        predicate=f"{fld['name']} 必填且不能为空",
                        operator="required",
                        value=True,
                        origin="explicit",
                        method="rule",
                        source_ids=f_sources,
                    )
                if fld.get("type") in ("integer", "number"):
                    add_fact(
                        step_id=val_step,
                        request_id=step["id"],
                        subject=fld["name"],
                        field_id=fld["id"],
                        kind="input",
                        predicate=f"{fld['name']} 类型必须为 {fld['type']}",
                        operator="type",
                        value=fld["type"],
                        origin="explicit",
                        method="rule",
                        source_ids=f_sources,
                    )
                for ctext in fld.get("constraints", []):
                    op, val = _parse_constraint_string(ctext)
                    if op == "non_empty" and fld.get("required") is True:
                        continue
                    add_fact(
                        step_id=val_step,
                        request_id=step["id"],
                        subject=fld["name"],
                        field_id=fld["id"],
                        kind="input",
                        predicate=f"{fld['name']}：{ctext}",
                        operator=op,
                        value=val,
                        origin="explicit",
                        method="rule",
                        source_ids=f_sources,
                    )

    # A validation step is evidence for a failure branch even when no individual
    # field constraints are known. Do not invent fields or individual rules.
    for st in case["steps"]:
        if st["kind"] != "action" or not re.search(
            r"(校验|检查|验证).*(参数|输入|请求数据)", st["operation"]
        ):
            continue
        if not any(f["step_id"] == st["id"] and f["kind"] == "input" for f in facts):
            add_fact(
                step_id=st["id"],
                request_id=st.get("request_id") or primary_req,
                subject="输入参数",
                field_id=None,
                kind="input",
                predicate=st["operation"],
                operator="validation",
                value=True,
                origin="explicit",
                method="rule",
                source_ids=st["source_ids"],
            )

    # 2. Extract controls (loop / scheduled)
    for ctrl in case.get("controls", []):
        target_step = ctrl["step_ids"][0]
        req_id = step_by_id[target_step].get("request_id") or primary_req
        add_fact(
            step_id=target_step,
            request_id=req_id,
            subject=ctrl["id"],
            field_id=None,
            kind="control",
            predicate=ctrl["description"],
            operator=ctrl["kind"],
            value={
                "step_ids": ctrl["step_ids"],
                "item_dependency": ctrl.get("item_dependency", "unknown"),
                "atomic": ctrl.get("atomic", False),
            },
            origin="explicit",
            method="rule",
            source_ids=ctrl["source_ids"],
        )

    # 3. Extract operation preconditions & ordered effects
    sm_by_entity = {sm["entity"]: sm for sm in case.get("state_machines", [])}
    for op_spec in case.get("operation_effects", []):
        sid = op_spec["step_id"]
        step = step_by_id[sid]
        req_id = (
            step["id"]
            if step["kind"] == "interaction" and step["direction"] == "request"
            else step.get("request_id") or step.get("parent_id") or primary_req
        )
        for pre in op_spec["preconditions"]:
            meta: dict[str, Any] = {}
            if pre["kind"] == "op_state":
                for ent, sm in sm_by_entity.items():
                    if ent.lower() in pre["subject"].lower() or pre["subject"] in ent:
                        meta["all_states"] = sm["states"]
                        break
            add_fact(
                step_id=sid,
                request_id=req_id,
                subject=pre["subject"],
                field_id=pre.get("field_id"),
                kind=pre["kind"],
                predicate=pre["predicate"],
                operator=pre["operator"],
                value=pre["value"],
                origin="explicit",
                method="rule",
                source_ids=pre["source_ids"],
                meta=meta or None,
            )
        for eff in op_spec["effects"]:
            add_fact(
                step_id=sid,
                request_id=req_id,
                subject=eff["target"],
                field_id=None,
                kind="op_effect",
                predicate=eff["description"],
                operator="effect",
                value={
                    "order": eff["order"],
                    "scope": eff["scope"],
                    "reversible": eff["reversible"],
                    "can_fail": eff.get("can_fail", eff["scope"] == "local"),
                },
                origin="explicit",
                method="rule",
                source_ids=eff["source_ids"],
            )

    # 4. Extract decision tables (optional)
    for dt in case.get("decision_tables", []):
        sid = dt["step_id"]
        req_id = step_by_id[sid].get("request_id") or primary_req
        add_fact(
            step_id=sid,
            request_id=req_id,
            subject=dt["operation"],
            field_id=None,
            kind="decision_rule",
            predicate=f"优先级规则表（{len(dt['priority_chain'])} 级）",
            operator="priority_chain",
            value={
                "priority_chain": dt["priority_chain"],
                "fallback": dt.get("fallback"),
            },
            origin="explicit",
            method="rule",
            source_ids=dt["source_ids"],
        )

    # 5. Extract explicit positive handling rules & collect free-text positive rules for ecnu-max
    shared_by_id = {c["id"]: c for c in project.get("shared_context", [])}
    context_snippets = [
        shared_by_id[cid] for cid in case.get("shared_context_ids", []) if cid in shared_by_id
    ] + list(case.get("context", []))

    unstructured_rules: list[dict[str, Any]] = []
    # Explicit positive gates in the current case or specifically referenced shared context.
    for ctx in context_snippets:
        text = ctx["text"]
        gate = re.search(
            r"(?:仅(?:当|在)?|只有)(?:[\u4e00-\u9fff ]*?[（(])?([A-Z][A-Z0-9_]+)[）)]?(?:状态|时|的.*?)?(?:才)?(?:允许|可|能)(.+?)[。；，,]?$",
            text,
        )
        if gate:
            state, verb = gate.groups()
            targets = [
                st
                for st in case["steps"]
                if (
                    st["id"] == ctx.get("step_id")
                    if ctx.get("step_id")
                    else st["kind"] == "action"
                    and verb in st["operation"]
                    and re.search("检查|校验|验证", st["operation"])
                )
            ]
            if not targets and primary_req and verb in case["name"]:
                targets = [step_by_id[primary_req]]
            if len(targets) == 1:
                target = targets[0]
                add_fact(
                    step_id=target["id"],
                    request_id=target.get("request_id")
                    or target.get("parent_id")
                    or (target["id"] if target.get("direction") == "request" else primary_req),
                    subject=verb + "对象",
                    field_id=None,
                    kind="op_state",
                    predicate=text,
                    operator="equals",
                    value=state,
                    origin="explicit",
                    method="rule",
                    source_ids=ctx["source_ids"],
                )
                continue
        sid = ctx.get("step_id") or primary_req or case["steps"][0]["id"]
        req_id = step_by_id[sid].get("request_id") if sid in step_by_id else primary_req
        req_id = req_id or primary_req
        if ctx.get("kind") == "handling" or "统一处理" in ctx["text"]:
            add_fact(
                step_id=sid,
                request_id=req_id,
                subject="统一处理约定",
                field_id=None,
                kind="handling",
                predicate=ctx["text"],
                operator="handling_policy",
                value=ctx["text"],
                origin="explicit",
                method="rule",
                source_ids=ctx["source_ids"],
            )
        else:
            unstructured_rules.append(ctx)

    if llm is None:
        pending.extend(
            {
                "id": "P-CTX-" + u["id"],
                "stage": "facts",
                "ref_ids": [u["id"]],
                "reason": "正向片段尚未结构化，需核对适用条件",
            }
            for u in unstructured_rules
        )
    # 6. Optional ecnu-max semantic enrichment for unstructured positive rules ONLY
    if llm is not None and unstructured_rules:
        valid_step_ids = set(step_by_id.keys())
        valid_source_ids = {sid for u in unstructured_rules for sid in u["source_ids"]}
        allowed_kinds = {"input", "op_precondition", "op_state", "handling", "external_timeout"}
        sys_prompt = (
            "你是 RR 系统需求正向事实抽取助手。只从提供的正向规则短片段中补充规则引擎尚未结构化的正向事实。"
            "严禁编造新步骤、新参与者、未提及的权限或异常。返回严格 JSON："
            '{"additional_facts":[{"step_id":"S2","subject":"...","field_id":null,"kind":"input|op_precondition|op_state|handling|external_timeout",'
            '"predicate":"...","operator":"text|gte|equals|handling_policy|timeout_seconds","value":"...","source_ids":["..."]}]}'
        )
        payload = {
            "case_id": case["case_id"],
            "valid_step_ids": sorted(valid_step_ids),
            "existing_fact_predicates": [f["predicate"] for f in facts],
            "unstructured_positive_rules": unstructured_rules,
        }
        try:
            resp = llm.ask_json("01-facts-semantic", sys_prompt, payload, max_tokens=2048)
            for item in resp.get("additional_facts") or []:
                if not isinstance(item, dict):
                    continue
                sid = item.get("step_id")
                kind = item.get("kind")
                sids = [s for s in (item.get("source_ids") or []) if s in valid_source_ids]
                if sid not in valid_step_ids or kind not in allowed_kinds or not sids:
                    continue
                pred = str(item.get("predicate") or "").strip()
                if not pred:
                    continue
                st = step_by_id[sid]
                req_id = (
                    st["id"]
                    if st.get("direction") == "request"
                    else st.get("request_id") or st.get("parent_id") or primary_req
                )
                if item.get("field_id") and not any(
                    f["id"] == item["field_id"] for f in step_by_id.get(req_id, {}).get("data", [])
                ):
                    continue
                add_fact(
                    step_id=sid,
                    request_id=req_id,
                    subject=str(item.get("subject") or "正向规则"),
                    field_id=item.get("field_id"),
                    kind=kind,
                    predicate=pred,
                    operator=str(item.get("operator") or "text"),
                    value=item.get("value", pred),
                    origin="derived",
                    method="model",
                    source_ids=sids,
                )
        except Exception as exc:
            pending.append(
                {
                    "id": "P-FACTS-LLM",
                    "stage": "facts",
                    "ref_ids": [u["id"] for u in unstructured_rules],
                    "reason": f"ecnu-max 语义补充失败，已保留确定性规则事实：{exc}",
                }
            )

    return {
        "version": VERSION,
        "kind": "facts",
        "project_id": project["project_id"],
        "case_id": case["case_id"],
        "run_id": run_id,
        "facts": facts,
        "pending": pending,
    }


# ---------------------------------------------------------------------------
# Stage 02: Anchors (100% Pure Algorithm)
# ---------------------------------------------------------------------------
def stage_anchors(
    project: dict[str, Any],
    case: dict[str, Any],
    facts_doc: dict[str, Any],
    *,
    run_id: str,
) -> dict[str, Any]:
    if case.get("version") == v2.VERSION:
        return v2.anchors(project, case, facts_doc, run_id)
    part_by_id = {p["id"]: p for p in project["participants"]}
    step_by_id, _ = _step_index(case)
    primary_req = _primary_external_request(case, part_by_id)
    anchors: list[dict[str, Any]] = []
    anchor_by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
    pending = list(facts_doc.get("pending", []))

    def get_or_create_anchor(
        key: tuple[Any, ...],
        *,
        mode: str,
        step_id: str,
        request_id: str | None,
        phase_step_id: str,
        sender: str,
        receiver: str,
        operation: str,
        data: list[str],
        fact_id: str,
    ) -> None:
        if key in anchor_by_key:
            anchor = anchor_by_key[key]
            if fact_id not in anchor["fact_ids"]:
                anchor["fact_ids"].append(fact_id)
            return
        anchor = {
            "id": f"A{len(anchors) + 1:02d}",
            "mode": mode,
            "step_id": step_id,
            "request_id": request_id,
            "phase_step_id": phase_step_id,
            "sender": sender,
            "receiver": receiver,
            "operation": operation,
            "data": data,
            "fact_ids": [fact_id],
        }
        anchor_by_key[key] = anchor
        anchors.append(anchor)

    trigger_kinds = {
        "authentication",
        "permission",
        "input",
        "op_state",
        "op_precondition",
        "external_result",
        "external_timeout",
        "op_effect",
    }

    for fact in facts_doc["facts"]:
        if fact["kind"] not in trigger_kinds:
            continue
        if fact["kind"] == "op_effect":
            val = fact["value"] if isinstance(fact["value"], dict) else {}
            if not val.get("can_fail"):
                continue

        phase_step = step_by_id[fact["step_id"]]
        req_id = fact.get("request_id") or primary_req

        # Case 1: External service explicit return (reuse existing return interaction)
        if (
            fact["kind"] == "external_result"
            and phase_step["kind"] == "interaction"
            and phase_step["direction"] == "return"
        ):
            key = ("existing", phase_step["id"])
            get_or_create_anchor(
                key,
                mode="existing",
                step_id=phase_step["id"],
                request_id=phase_step["parent_id"],
                phase_step_id=phase_step["id"],
                sender=phase_step["sender"],
                receiver=phase_step["receiver"],
                operation=phase_step["operation"],
                data=[f["id"] for f in phase_step["data"]],
                fact_id=fact["id"],
            )
            continue

        # Case 2: External service timeout -> expected_return
        if (
            fact["kind"] == "external_timeout"
            and phase_step["kind"] == "interaction"
            and phase_step["direction"] == "request"
        ):
            key = ("expected_return", phase_step["id"])
            get_or_create_anchor(
                key,
                mode="expected_return",
                step_id=f"{phase_step['id']}_TIMEOUT",
                request_id=phase_step["id"],
                phase_step_id=phase_step["id"],
                sender=phase_step["receiver"],
                receiver=phase_step["sender"],
                operation=f"预期返回超时未响应（{phase_step['operation']}）",
                data=[],
                fact_id=fact["id"],
            )
            continue

        # Case 3: Internal action / request check failure -> derived_return reversing external actor request
        req_step = step_by_id.get(req_id) if req_id else None
        if (
            not req_step
            or req_step.get("direction") != "request"
            or part_by_id[req_step["receiver"]]["kind"] != "system"
        ):
            pending.append(
                {
                    "id": f"P-ANCHOR-{fact['id']}",
                    "stage": "anchors",
                    "ref_ids": [fact["id"]],
                    "reason": f"无法为事实 {fact['id']} 定位所属对外请求交互",
                }
            )
            continue

        sender_id, receiver_id = req_step["receiver"], req_step["sender"]
        if (
            part_by_id[sender_id]["kind"] == "internal_component"
            or part_by_id[receiver_id]["kind"] == "internal_component"
        ):
            pending.append(
                {
                    "id": f"P-BOUNDARY-{fact['id']}",
                    "stage": "anchors",
                    "ref_ids": [fact["id"]],
                    "reason": "内部组件不可作为 RR 边界交互挂载端",
                }
            )
            continue

        key = ("derived_return", req_step["id"], phase_step["id"])
        get_or_create_anchor(
            key,
            mode="derived_return",
            step_id=f"{phase_step['id']}_ERR",
            request_id=req_step["id"],
            phase_step_id=phase_step["id"],
            sender=sender_id,
            receiver=receiver_id,
            operation=f"返回异常结果（阶段：{phase_step['operation']}）",
            data=["errorMessage"],
            fact_id=fact["id"],
        )

    return {
        "version": VERSION,
        "kind": "anchors",
        "project_id": project["project_id"],
        "case_id": case["case_id"],
        "run_id": run_id,
        "anchors": anchors,
        "pending": pending,
    }


# ---------------------------------------------------------------------------
# Stage 03: Evidence-Gated Concerns + Audit Matrix (100% Pure Algorithm)
# ---------------------------------------------------------------------------
def _ordered_effects(case: dict[str, Any]) -> list[dict[str, Any]]:
    _, step_order = _step_index(case)
    rows: list[dict[str, Any]] = []
    for op in case.get("operation_effects", []):
        sid = op["step_id"]
        for eff in op["effects"]:
            rows.append(
                {
                    "step_id": sid,
                    "step_order": step_order.get(sid, 999),
                    "order": eff["order"],
                    "target": eff["target"],
                    "description": eff["description"],
                    "scope": eff["scope"],
                    "reversible": eff["reversible"],
                    "can_fail": eff.get("can_fail", eff["scope"] == "local"),
                    "source_ids": eff["source_ids"],
                }
            )
    rows.sort(key=lambda r: (r["step_order"], r["order"]))
    return rows


def _has_earlier_external_irreversible(case: dict[str, Any], fail_step_id: str) -> bool:
    _, step_order = _step_index(case)
    cur_order = step_order.get(fail_step_id, 999)
    for eff in _ordered_effects(case):
        if eff["step_order"] < cur_order and eff["scope"] == "external" and not eff["reversible"]:
            return True
    return False


def _loop_for_step(case: dict[str, Any], step_id: str) -> dict[str, Any] | None:
    for ctrl in case.get("controls", []):
        if ctrl["kind"] == "loop" and step_id in ctrl["step_ids"]:
            return ctrl
    return None


def _concern_key_for_fact(case: dict[str, Any], fact: dict[str, Any]) -> str | None:
    kind = fact["kind"]
    op = fact["operator"]
    if kind == "authentication":
        return "actor.identity.authentication"
    if kind == "permission":
        return "actor.identity.permission"
    if kind == "external_result":
        return "actor.service.response_format" if op == "format" else "actor.service.reject"
    if kind == "external_timeout":
        return "actor.service.timeout"
    if kind == "input":
        if op == "validation":
            return "data.syntax.validation"
        if op in ("required", "non_empty"):
            return "data.syntax.required"
        if op == "type":
            return "data.syntax.type"
        if op in ("range", "gte"):
            if "跨字段" in fact["predicate"] or re.search(r"使用.+时", fact["predicate"]):
                return "data.semantic.cross_field"
            return "data.syntax.range"
        if op == "length_range":
            return "data.syntax.length"
        if op == "enum":
            return "data.syntax.legality"
        if op == "unique":
            return "data.unique"
        return "data.semantic.cross_field"
    if kind == "op_state":
        if _loop_for_step(case, fact["step_id"]):
            return "operation.exec.batch_item_failure"
        return "operation.pre.state"
    if kind == "op_precondition":
        if _loop_for_step(case, fact["step_id"]):
            return "operation.exec.batch_item_failure"
        if "存在" in fact["predicate"]:
            return "operation.pre.existence"
        if "依赖" in fact["predicate"] or "配置" in fact["predicate"]:
            return "operation.pre.dependency"
        return "operation.pre.rule"
    if kind == "op_effect":
        val = fact["value"] if isinstance(fact["value"], dict) else {}
        if not val.get("can_fail"):
            return None
        if _loop_for_step(case, fact["step_id"]):
            return "operation.exec.batch_item_failure"
        if _has_earlier_external_irreversible(case, fact["step_id"]):
            return "operation.exec.partial_completion"
        return "operation.exec.internal_failure"
    return None


def stage_concerns(
    project: dict[str, Any],
    case: dict[str, Any],
    facts_doc: dict[str, Any],
    anchors_doc: dict[str, Any],
    *,
    run_id: str,
) -> dict[str, Any]:
    if case.get("version") == v2.VERSION:
        return v2.concerns(case, facts_doc, anchors_doc, run_id)
    fact_by_id = {f["id"]: f for f in facts_doc["facts"]}
    concerns: list[dict[str, Any]] = []
    by_key: dict[tuple[str, str], dict[str, Any]] = {}

    for anchor in anchors_doc["anchors"]:
        for fid in anchor["fact_ids"]:
            fact = fact_by_id.get(fid)
            if not fact:
                continue
            ckey = _concern_key_for_fact(case, fact)
            if not ckey:
                continue
            pair = (anchor["id"], ckey)
            if pair not in by_key:
                rec = {
                    "id": f"C{len(concerns) + 1:02d}",
                    "anchor_id": anchor["id"],
                    "phase_step_id": anchor["phase_step_id"],
                    "key": ckey,
                    "label": CONCERN_LABELS.get(ckey, ckey),
                    "fact_ids": [fid],
                }
                by_key[pair] = rec
                concerns.append(rec)
            elif fid not in by_key[pair]["fact_ids"]:
                by_key[pair]["fact_ids"].append(fid)

    # Build explicit activation audit matrix
    audit_matrix: list[dict[str, Any]] = []
    for family_name, prefixes in AUDIT_FAMILIES:
        matched = [c for c in concerns if any(c["key"].startswith(p) for p in prefixes)]
        if prefixes == ("relation.",):
            audit_matrix.append(
                {
                    "family": family_name,
                    "status": "reserved",
                    "concern_keys": [],
                    "fact_ids": [],
                    "reason": "v1 单用例模式预留跨交互关系槽位，当前不自动生成",
                }
            )
            continue
        if matched:
            audit_matrix.append(
                {
                    "family": family_name,
                    "status": "activated",
                    "concern_keys": sorted({c["key"] for c in matched}),
                    "fact_ids": sorted({fid for c in matched for fid in c["fact_ids"]}),
                    "reason": f"存在 {len(matched)} 项正向证据激活该维度",
                }
            )
        else:
            audit_matrix.append(
                {
                    "family": family_name,
                    "status": "skipped",
                    "concern_keys": [],
                    "fact_ids": [],
                    "reason": "原文与输入契约未声明该维度证据，按证据门控不激活（防止误报）",
                }
            )

    # Specifically note skipped permission when only authentication exists
    has_authn = any(c["key"] == "actor.identity.authentication" for c in concerns)
    has_authz = any(c["key"] == "actor.identity.permission" for c in concerns)
    if has_authn and not has_authz:
        for row in audit_matrix:
            if row["family"] == "A1 请求方身份":
                row["reason"] += "（仅声明登录凭证，未声明角色/对象权限，故不推导越权）"

    return {
        "version": VERSION,
        "kind": "concerns",
        "project_id": project["project_id"],
        "case_id": case["case_id"],
        "run_id": run_id,
        "concerns": concerns,
        "audit_matrix": audit_matrix,
        "pending": list(anchors_doc.get("pending", [])),
    }


# ---------------------------------------------------------------------------
# Stage 04: Trigger Causes + Loop Variant Expansion (100% Pure Algorithm)
# ---------------------------------------------------------------------------
def stage_causes(
    project: dict[str, Any],
    case: dict[str, Any],
    facts_doc: dict[str, Any],
    anchors_doc: dict[str, Any],
    concerns_doc: dict[str, Any],
    *,
    run_id: str,
) -> dict[str, Any]:
    if case.get("version") == v2.VERSION:
        return v2.causes(case, facts_doc, concerns_doc, run_id)
    fact_by_id = {f["id"]: f for f in facts_doc["facts"]}
    causes: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add_cause(
        *,
        concern: dict[str, Any],
        fact_ids: list[str],
        condition: str,
        origin: str = "explicit",
        variant: str | None = None,
    ) -> None:
        key = (concern["id"], _norm_text(condition))
        if key in seen:
            return
        seen.add(key)
        item = {
            "id": f"T{len(causes) + 1:02d}",
            "concern_id": concern["id"],
            "anchor_id": concern["anchor_id"],
            "phase_step_id": concern["phase_step_id"],
            "concern_key": concern["key"],
            "fact_ids": list(dict.fromkeys(fact_ids)),
            "condition": condition,
            "origin": origin,
        }
        if variant:
            item["variant"] = variant
        causes.append(item)

    for concern in concerns_doc["concerns"]:
        ckey = concern["key"]
        c_facts = [fact_by_id[fid] for fid in concern["fact_ids"] if fid in fact_by_id]

        # Special batch loop expansion: combine loop preconditions into first-item and mid-item variants
        if ckey == "operation.exec.batch_item_failure":
            loop_ctrl = _loop_for_step(case, concern["phase_step_id"])
            all_fids = [f["id"] for f in c_facts]
            pred_summary = (
                "或".join(
                    dict.fromkeys(
                        f["subject"] + "不满足（" + f["predicate"] + "）"
                        for f in c_facts
                        if f["kind"] in ("op_state", "op_precondition")
                    )
                )
                or "批次单项执行失败"
            )
            dep = loop_ctrl.get("item_dependency", "unknown") if loop_ctrl else "unknown"
            if dep == "sequential":
                add_cause(
                    concern=concern,
                    fact_ids=all_fids,
                    condition=f"循环首项失败：第 1 项即触发 {pred_summary}",
                    origin="derived",
                    variant="loop_first_item",
                )
                add_cause(
                    concern=concern,
                    fact_ids=all_fids,
                    condition=f"循环中项失败：前序项已执行后，第 k 项触发 {pred_summary}",
                    origin="derived",
                    variant="loop_middle_item",
                )
            else:
                add_cause(
                    concern=concern,
                    fact_ids=all_fids,
                    condition=f"批次单项失败：其中某项触发 {pred_summary}",
                    origin="derived",
                    variant="loop_single_item",
                )
            continue

        for fact in c_facts:
            op = fact["operator"]
            val = fact["value"]
            subj = fact["subject"]

            if ckey == "actor.identity.authentication":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"{fact['field_id'] or '登录凭证'} 缺失（未登录）",
                    origin=fact["origin"],
                )
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"{fact['field_id'] or '登录凭证'} 已过期或无效",
                    origin=fact["origin"],
                )
            elif ckey == "actor.service.reject":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"{subj} 明确拒绝（{fact['field_id']}={val}）",
                    origin=fact["origin"],
                )
            elif ckey == "actor.service.response_format":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"{subj} 返回的 {fact['field_id']} 无法按 {val} 解析",
                    origin="derived",
                )
            elif ckey == "actor.service.timeout":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"调用 {subj} 超过 {val} 秒未返回响应（结果未知）",
                    origin=fact["origin"],
                )
            elif ckey == "data.syntax.validation":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition="输入参数未通过校验（具体字段规则未声明）",
                    origin="derived",
                )
            elif ckey == "data.syntax.required":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"{subj}（{fact['field_id']}）缺失或为空",
                    origin=fact["origin"],
                )
            elif ckey == "data.syntax.type":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"{subj}（{fact['field_id']}）数据类型不是 {val}",
                    origin=fact["origin"],
                )
            elif ckey == "data.syntax.range":
                if op == "range" and isinstance(val, list) and len(val) == 2:
                    add_cause(
                        concern=concern,
                        fact_ids=[fact["id"]],
                        condition=f"{subj}（{fact['field_id']}）超出允许范围 [{val[0]}, {val[1]}]（小于 {val[0]} 或大于 {val[1]}）",
                        origin=fact["origin"],
                    )
                else:
                    add_cause(
                        concern=concern,
                        fact_ids=[fact["id"]],
                        condition=f"{subj} 不满足范围约束：{fact['predicate']}",
                        origin=fact["origin"],
                    )
            elif ckey == "data.syntax.legality" and op == "enum":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"{subj}（{fact['field_id']}）不在允许枚举 {val} 中",
                    origin=fact["origin"],
                )
            elif ckey == "data.semantic.cross_field":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"违反跨字段业务约束：{fact['predicate']}",
                    origin=fact["origin"],
                )
            elif ckey == "operation.pre.state":
                all_states = (fact.get("meta") or {}).get("all_states") or []
                disallowed = [s for s in all_states if s != val]
                detail = f"（当前为 {'/'.join(disallowed)}）" if disallowed else ""
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"{subj} 状态不等于 {val}{detail}",
                    origin=fact["origin"],
                )
            elif ckey == "operation.exec.partial_completion":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"外部不可逆操作已成功提交，但本地步骤 {fact['step_id']}（{fact['predicate']}）写入失败",
                    origin="derived",
                )
            elif ckey == "operation.exec.internal_failure":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"本地执行步骤 {fact['step_id']} 失败：{fact['predicate']}",
                    origin="derived",
                )
            else:
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"不满足条件：{fact['predicate']}",
                    origin=fact["origin"],
                )

    return {
        "version": VERSION,
        "kind": "causes",
        "project_id": project["project_id"],
        "case_id": case["case_id"],
        "run_id": run_id,
        "causes": causes,
        "pending": list(concerns_doc.get("pending", [])),
    }


# ---------------------------------------------------------------------------
# Stage 05: Failure-Site Effect Calculation + Handling Derivation
# ---------------------------------------------------------------------------
def _compute_failure_snapshot(
    case: dict[str, Any], cause: dict[str, Any]
) -> tuple[list[dict[str, Any]], str]:
    """Pure algorithm: walk ordered effects to find every effect committed BEFORE failure."""
    step_by_id, step_order = _step_index(case)
    fail_step = cause["phase_step_id"]
    fail_order = step_order.get(fail_step, 999)
    all_effects = _ordered_effects(case)

    # A rejected or unparseable result cannot confirm the paired external effect.
    excluded_steps: set[str] = set()
    fail_step_obj = step_by_id.get(fail_step, {})
    if cause["concern_key"] in (
        "actor.service.reject",
        "actor.service.response_format",
    ) and fail_step_obj.get("parent_id"):
        excluded_steps.add(fail_step_obj["parent_id"])

    committed = [
        e
        for e in all_effects
        if e["step_order"] < fail_order and e["step_id"] not in excluded_steps
    ]

    # If failure happens in the middle of a sequential loop, prior loop iterations committed local effects
    if cause.get("variant") == "loop_middle_item":
        loop_effects = [e for e in all_effects if e["step_id"] == fail_step]
        for eff in loop_effects:
            committed.append(
                {
                    **eff,
                    "description": f"前序循环项已提交：{eff['description']}",
                }
            )

    if not committed:
        return [], "clean"

    if any(e["scope"] == "external" and not e["reversible"] for e in committed):
        return committed, "external_irreversible"

    # Failure AT an external service response/timeout after local state persisted
    if cause["concern_key"].startswith("actor.service."):
        return committed, "local_persisted_waiting"

    return committed, "local_rollbackable"


def _field(value: str, origin: str, source_ids: list[str], policy_id: str | None) -> dict[str, Any]:
    return {
        "value": value,
        "origin": origin,
        "source_ids": source_ids if origin != "default_policy" else [],
        "policy_id": policy_id if origin == "default_policy" else None,
    }


def _match_explicit_handling(
    facts_doc: dict[str, Any], cause: dict[str, Any]
) -> dict[str, Any] | None:
    handling_facts = [f for f in facts_doc["facts"] if f["kind"] == "handling"]
    ckey = cause["concern_key"]
    for hf in handling_facts:
        if hf["step_id"] != cause["phase_step_id"]:
            continue
        text = hf["predicate"]
        if ckey == "actor.identity.authentication" and "认证" in text:
            return hf
        if (
            (ckey.startswith("data.") or ckey == "operation.pre.state")
            and ("前置" in text or "校验" in text)
            and "认证" not in text
        ):
            return hf
    return None


def _default_path_for_cause(
    case: dict[str, Any],
    cause: dict[str, Any],
    committed: list[dict[str, Any]],
    impact: str,
    explicit_hf: dict[str, Any] | None,
) -> dict[str, Any]:
    ckey = cause["concern_key"]

    if explicit_hf is not None and impact == "clean":
        clauses = re.split(r"[，；。]", explicit_hf["predicate"].split("：")[-1])
        buckets = {k: [] for k in ("response", "flow", "state", "recovery")}
        for part in filter(None, clauses):
            if re.fullmatch(r"在.*(?:失败|不通过)时", part):
                continue
            if "提示" in part or "报错" in part:
                key = "response"
            elif re.search("引导|重试|重新|修改", part):
                key = "recovery"
            elif re.search("状态|保留|不锁|不创建|回滚", part):
                key = "state"
            else:
                key = "flow"
            buckets[key].append(part)
        result = {
            k: _field("，".join(v), "explicit", explicit_hf["source_ids"], None) if v else None
            for k, v in buckets.items()
        }
        if not result["flow"]:
            result["flow"] = _field("停止当前操作", "default_policy", [], "stop-on-rejection")
        return {**result, "status": "ready" if result["response"] else "pending"}
    if (
        case.get("demo_profile") == "food-delivery"
        and case["project_id"] == "FOOD-DELIVERY"
        and case["case_id"] == "UC-ORDER-PAY"
    ):
        return demo_path(case, cause, committed, impact)
    if impact == "external_irreversible":
        values = (
            "提示操作部分完成",
            "停止后续步骤",
            "外部操作已提交，后续处理失败",
            "禁止重复执行，核对结果后补偿或人工处理",
        )
    elif ckey.startswith("actor.service."):
        unknown = ckey != "actor.service.reject"
        values = (
            "提示外部服务结果待确认" if unknown else "提示外部服务拒绝请求",
            "停止依赖成功结果的步骤",
            "外部结果未知" if unknown else None,
            "核实外部结果，避免重复执行" if unknown else None,
        )
    elif ckey.startswith("data."):
        values = ("提示参数校验失败", "停止当前操作", None, "返回输入步骤，允许修正后提交")
    elif ckey.startswith("operation.pre."):
        values = (
            "提示当前状态不允许操作" if ckey.endswith("state") else "提示操作前置条件不满足",
            "拒绝执行当前操作",
            None,
            None,
        )
    elif ckey.startswith("actor.identity."):
        values = ("提示身份校验失败", "拒绝本次请求", None, "核对身份后重新提交")
    else:
        values = ("提示操作未完成", "停止当前操作", None, "核实已执行步骤后处理")
    policy = "rr-default-" + ckey
    result = {
        k: _field(v, "default_policy", [], policy) if v else None
        for k, v in zip(("response", "flow", "state", "recovery"), values)
    }
    if committed and impact != "external_irreversible":
        result["state"] = _field(
            "失败前已执行：" + "、".join(e["description"] for e in committed) + "。后续状态待确认",
            "default_policy",
            [],
            policy,
        )
    return {
        **result,
        "status": "ready" if not committed or impact == "external_irreversible" else "pending",
    }


def _violates_irreversible_safety(path_obj: dict[str, Any]) -> bool:
    combined = " ".join(
        str((path_obj.get(k) or {}).get("value") or "")
        for k in ("response", "flow", "state", "recovery")
    )
    return any(
        re.search(r"回滚(?:外部|扣款|已提交)|(?:重新|再次|重复)(?:发起)?(?:支付|扣款|执行)", clause)
        and not re.search(r"禁止|避免|切勿|不得|不(?:可|能|再)|不要", clause)
        for clause in re.split(r"[，；,。; \n]", combined)
    )


def stage_paths(
    project: dict[str, Any],
    case: dict[str, Any],
    facts_doc: dict[str, Any],
    anchors_doc: dict[str, Any],
    concerns_doc: dict[str, Any],
    causes_doc: dict[str, Any],
    *,
    run_id: str,
    llm: EcnuJsonRunner | None = None,
) -> dict[str, Any]:
    if case.get("version") == v2.VERSION:
        return v2.paths(project, case, causes_doc, run_id, llm)
    paths: list[dict[str, Any]] = []
    pending = list(causes_doc.get("pending", []))
    llm_candidates: list[dict[str, Any]] = []
    snapshots: dict[str, tuple[list[dict[str, Any]], str]] = {}

    for cause in causes_doc["causes"]:
        committed, impact = _compute_failure_snapshot(case, cause)
        snapshots[cause["id"]] = (committed, impact)
        explicit_hf = _match_explicit_handling(facts_doc, cause)
        if impact != "clean":
            explicit_hf = None
        base = _default_path_for_cause(case, cause, committed, impact, explicit_hf)
        rec = {
            "id": f"P{len(paths) + 1:02d}",
            "cause_id": cause["id"],
            "anchor_id": cause["anchor_id"],
            "phase_step_id": cause["phase_step_id"],
            "failure_impact_level": impact,
            "committed_effects_before_failure": committed,
            **base,
            "derivation_method": "rule_explicit" if explicit_hf else "rule_default_policy",
        }
        paths.append(rec)
        if explicit_hf is None:
            llm_candidates.append(
                {
                    "path_id": rec["id"],
                    "cause_id": cause["id"],
                    "concern_key": cause["concern_key"],
                    "condition": cause["condition"],
                    "phase_step_id": cause["phase_step_id"],
                    "failure_impact_level": impact,
                    "committed_effects_before_failure": [
                        {
                            "step_id": e["step_id"],
                            "target": e["target"],
                            "description": e["description"],
                            "scope": e["scope"],
                            "reversible": e["reversible"],
                        }
                        for e in committed
                    ],
                    "safety_constraint": (
                        "禁止回滚或重复执行已提交的外部操作，核对结果后补偿或人工处理"
                        if impact == "external_irreversible"
                        else "须如实处理 committed_effects_before_failure 中已提交的效果"
                    ),
                }
            )

    # Scoped ecnu-max semantic derivation for non-explicit handling paths, guarded by deterministic safety checks
    if llm is not None and llm_candidates:
        sys_prompt = (
            "你是 RR 系统级异常处理推导助手。根据每个触发原因、失败步骤及该步骤之前已经提交的效果（committed_effects_before_failure），"
            "推导清晰、准确的系统级后续处理四要素（response、flow、state、recovery）。"
            "特别注意：1) 同一 failure_impact_level 与处理等价的原因应保持一致表述便于归并；"
            "2) 当 failure_impact_level 为 external_irreversible 时，禁止建议回滚外部效果或重复执行，需核对并补偿或人工处理；"
            '3) 返回严格 JSON：{"paths":[{"path_id":"P01","response":"...","flow":"...","state":"...","recovery":"..."}]}'
        )
        payload = {
            "case_name": case["name"],
            "goal": case.get("goal", ""),
            "controls": case.get("controls", []),
            "candidates": llm_candidates,
        }
        try:
            resp = llm.ask_json("05-paths-handling", sys_prompt, payload, max_tokens=4096)
            by_pid = {p["id"]: p for p in paths if p["derivation_method"] != "rule_explicit"}
            for item in resp.get("paths") or []:
                if not isinstance(item, dict):
                    continue
                pid = item.get("path_id")
                if pid not in by_pid:
                    continue
                target = by_pid[pid]
                proposed = {
                    k: _field(
                        str(item.get(k) or "").strip(), "default_policy", [], "ecnu-max-derived-v1"
                    )
                    for k in ("response", "flow", "state", "recovery")
                }
                if not all(proposed[k]["value"] for k in ("response", "flow", "state", "recovery")):
                    continue
                if target[
                    "failure_impact_level"
                ] == "external_irreversible" and _violates_irreversible_safety(proposed):
                    target["safety_override"] = (
                        "模型建议违反外部不可逆安全约束，已回退至确定性安全策略"
                    )
                    continue
                if any(
                    re.search(r"支付|扣款|订单|优惠券", v["value"]) for v in proposed.values()
                ) and not re.search(
                    r"支付|扣款|订单|优惠券|payment",
                    json.dumps([case, project["participants"]], ensure_ascii=False),
                    re.I,
                ):
                    target["safety_override"] = "模型引入未声明的业务，采用原有规则"
                    continue
                target.update(proposed)
                target["status"] = "ready"
                target["derivation_method"] = "ecnu-max"
                target["model_call_id"] = getattr(llm, "last_call_id", None)
        except Exception as exc:
            pending.append(
                {
                    "id": "P-PATHS-LLM",
                    "stage": "paths",
                    "ref_ids": [c["path_id"] for c in llm_candidates],
                    "reason": f"ecnu-max 后续处理推导失败，已回退至确定性策略：{exc}",
                }
            )

    return {
        "version": VERSION,
        "kind": "paths",
        "project_id": project["project_id"],
        "case_id": case["case_id"],
        "run_id": run_id,
        "paths": paths,
        "pending": pending,
    }


# ---------------------------------------------------------------------------
# Stage 06: Scenario Aggregation & SHA-256 Freeze (100% Pure Algorithm)
# ---------------------------------------------------------------------------
def _scenario_title(anchor, concerns, impact, participants):
    keys = {c["key"] for c in concerns}
    if impact == "external_irreversible":
        return "外部操作已完成，后续处理失败"
    if "operation.exec.batch_item_failure" in keys:
        return "批次首项执行失败" if impact == "clean" else "批次中途执行失败"
    if any(k.startswith("data.") for k in keys):
        return (
            "输入与资格校验失败"
            if any(k.startswith("operation.") for k in keys)
            else "输入数据校验失败"
        )
    if len(keys) == 1:
        key = concerns[0]["key"]
        sender = participants.get(anchor["sender"], anchor["sender"])
        return {
            "actor.service.timeout": f"{sender}响应超时",
            "actor.service.reject": f"{sender}拒绝请求",
            "actor.service.response_format": f"{sender}响应解析失败",
            "operation.exec.internal_failure": "操作执行失败",
            "operation.pre.state": "当前状态不允许执行操作",
            "actor.identity.authentication": "身份认证失败",
        }.get(key, concerns[0]["label"].split(" · ")[-1] + "异常")
    return anchor["operation"] + "失败"


def stage_generate(
    project: dict[str, Any],
    case: dict[str, Any],
    facts_doc: dict[str, Any],
    anchors_doc: dict[str, Any],
    concerns_doc: dict[str, Any],
    causes_doc: dict[str, Any],
    paths_doc: dict[str, Any],
    *,
    run_id: str,
) -> dict[str, Any]:
    anchor_by_id = {a["id"]: a for a in anchors_doc["anchors"]}
    concern_by_id = {c["id"]: c for c in concerns_doc["concerns"]}
    cause_by_id = {t["id"]: t for t in causes_doc["causes"]}
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    pending = list(paths_doc.get("pending", []))

    for path in paths_doc["paths"]:
        if path["status"] != "ready":
            pending.append(
                {
                    "id": f"P-PATH-{path['id']}",
                    "stage": "generated",
                    "ref_ids": [path["id"], path["cause_id"]],
                    "reason": "路径处理尚为 pending，不进入冻结场景",
                }
            )
            continue
        # Group strictly by (anchor_id, failure_impact_level, normalized 4-tuple handling)
        gkey = (
            path["anchor_id"],
            path["failure_impact_level"],
            _norm_text((path.get("response") or {}).get("value")),
            _norm_text((path.get("flow") or {}).get("value")),
            _norm_text((path.get("state") or {}).get("value")),
            _norm_text((path.get("recovery") or {}).get("value")),
        )
        # Isolate different effects even when their messages are identical.
        groups.setdefault(gkey, []).append(path)

    scenarios: list[dict[str, Any]] = []
    participants = {p["id"]: p["name"] for p in project["participants"]}
    for g_paths in groups.values():
        first = g_paths[0]
        anchor = anchor_by_id[first["anchor_id"]]
        cause_ids = [p["cause_id"] for p in g_paths]
        path_ids = [p["id"] for p in g_paths]
        concern_ids = list(dict.fromkeys(cause_by_id[cid]["concern_id"] for cid in cause_ids))
        c_objs = [concern_by_id[cid] for cid in concern_ids]
        impact = first["failure_impact_level"]

        # Determine L1 / L2 grade cleanly
        c_keys = {c["key"] for c in c_objs}
        level = (
            "L2"
            if impact in ("external_irreversible", "local_persisted_waiting")
            or any(
                k.startswith("actor.service.")
                or k in ("operation.exec.batch_item_failure", "operation.exec.partial_completion")
                for k in c_keys
            )
            else "L1"
        )

        expected_parts = [
            label + "：" + first[k]["value"]
            for k, label in (
                ("response", "响应"),
                ("flow", "流程"),
                ("state", "状态"),
                ("recovery", "恢复"),
            )
            if first.get(k)
        ]
        scenarios.append(
            {
                "id": f"G{len(scenarios) + 1:02d}",
                "anchor_id": anchor["id"],
                "phase_step_id": anchor["phase_step_id"],
                "level": level,
                "failure_impact_level": impact,
                "title": _scenario_title(anchor, c_objs, impact, participants),
                "concern_ids": concern_ids,
                "cause_ids": cause_ids,
                "path_ids": path_ids,
                "expected": "；".join(expected_parts),
                "handling_origin": (first.get("response") or {}).get("origin", "default_policy"),
                "derivation_method": "rule_group",
            }
        )

        if case.get("version") == v2.VERSION:
            scene = scenarios[-1]
            scene["handling"] = {k: first[k] for k in v2.HANDLING}
            scene["unresolved"] = list(
                dict.fromkeys(v for row in g_paths for v in row["unresolved"])
            )
            if any(row[k]["origin"] != "explicit" for row in g_paths for k in v2.HANDLING):
                scene["handling_origin"] = "default_policy"
            event = cause_by_id[first["cause_id"]]["event"]
            if event in ("rejected", "unparseable", "unavailable"):
                scene["title"] = (
                    participants[anchor["sender"]]
                    + {
                        "unavailable": "不可用",
                        "rejected": "返回失败",
                        "unparseable": "响应解析失败",
                    }[event]
                )
            elif v2.EXEC in c_keys:
                scene["title"] = "操作执行失败 · " + next(
                    s["operation"] for s in case["steps"] if s["id"] == anchor["phase_step_id"]
                )
            elif v2.PRE in c_keys and len(c_keys) == 1:
                scene["title"] = "操作前置条件不满足"
            elif v2.PRE in c_keys:
                scene["title"] = "输入与资格校验失败"
            variants = {cause_by_id[cid]["variant"] for cid in cause_ids}
            if len(variants) == 1:
                scene["title"] = {"first": "首项", "middle": "批次中途", "item": "单项"}.get(
                    next(iter(variants)), ""
                ) + scene["title"]
            if impact != "clean":
                scene["level"] = "L2"
    snapshot = {
        "project_sha256": sha256_bytes(canonical_json_bytes(project)),
        "case_sha256": sha256_bytes(canonical_json_bytes(case)),
        "facts_sha256": sha256_bytes(canonical_json_bytes(facts_doc)),
        "anchors_sha256": sha256_bytes(canonical_json_bytes(anchors_doc)),
        "concerns_sha256": sha256_bytes(canonical_json_bytes(concerns_doc)),
        "causes_sha256": sha256_bytes(canonical_json_bytes(causes_doc)),
        "paths_sha256": sha256_bytes(canonical_json_bytes(paths_doc)),
    }

    return {
        "version": case.get("version", VERSION),
        "kind": "generated",
        "project_id": project["project_id"],
        "case_id": case["case_id"],
        "run_id": run_id,
        "rule_version": "rr-single-rules-v2" if case.get("version") == v2.VERSION else RULE_VERSION,
        "policy_version": "rr-single-policy-v2"
        if case.get("version") == v2.VERSION
        else POLICY_VERSION,
        "scenarios": scenarios,
        "snapshot": snapshot,
        "pending": pending,
    }


# ---------------------------------------------------------------------------
# Stage 07: Frozen G vs Existing E Diff (No GT!)
# ---------------------------------------------------------------------------
def _deterministic_e_match(cause: dict[str, Any], exc: dict[str, Any]) -> tuple[str | None, str]:
    """Fast deterministic matching between a single G cause and an E exception."""
    c_text = cause["condition"]
    e_text = exc["condition"] + " " + (exc.get("expected") or "")
    same_step = exc.get("step_id") is None or exc["step_id"] == cause["phase_step_id"]
    if not same_step:
        return None, ""

    if _norm_text(c_text) == _norm_text(exc["condition"]):
        return "covered", "同一阶段的触发条件一致"
    field = re.search(r"（([^（）]+)）缺失", c_text)
    if (
        field
        and (field[1] in e_text or c_text.split("（")[0] in e_text)
        and re.search("为空|缺失|未填写|未提供", e_text)
    ):
        return "covered", "同一阶段、同一字段缺失"
    if cause["concern_key"] == "operation.pre.state" and "状态不等于" in c_text:
        state = c_text.split("状态不等于 ")[-1].split("（")[0]
        if (
            "非" + state in e_text
            or "不等于 " + state in e_text
            or ("DRAFT" == state and "不是草稿" in e_text)
        ):
            return "partial", "同一状态限制，后续处理需核对"
    if (
        cause["concern_key"] == "actor.identity.authentication"
        and "缺失" in c_text
        and c_text.split()[0] in e_text
        and re.search("未携带|缺失|未登录", e_text)
    ):
        return "covered", "同一认证字段缺失"
    if cause["concern_key"] == "actor.service.reject" and any(
        term in e_text for term in re.findall(r"[\w.]+=[\w.]+", c_text)
    ):
        return "covered", "同一外部响应字段和失败值"
    return None, ""


def stage_diff(
    generated_doc: dict[str, Any],
    causes_doc: dict[str, Any],
    existing_doc: dict[str, Any],
    *,
    generated_bytes: bytes | None = None,
    existing_bytes: bytes | None = None,
    run_id: str,
    llm: EcnuJsonRunner | None = None,
) -> dict[str, Any]:
    if generated_doc.get("version") == v2.VERSION:
        return v2.compare(
            generated_doc, causes_doc, existing_doc, generated_bytes, existing_bytes, run_id, llm
        )
    gen_sha = sha256_bytes(generated_bytes or canonical_json_bytes(generated_doc))
    ex_sha = sha256_bytes(existing_bytes or canonical_json_bytes(existing_doc))
    cause_by_id = {c["id"]: c for c in causes_doc["causes"]}
    exceptions = existing_doc.get("exceptions", [])
    exc_by_id = {e["id"]: e for e in exceptions}

    items: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    matched_e_ids: set[str] = set()

    for sc in generated_doc["scenarios"]:
        for cid in sc["cause_ids"]:
            cause = cause_by_id[cid]
            hit_e: list[str] = []
            reasons: list[str] = []
            matched_status = "covered"
            for exc in exceptions:
                status, reason = _deterministic_e_match(cause, exc)
                if status in ("covered", "partial"):
                    if status == "partial" or not exc.get("expected"):
                        matched_status = "partial"
                    hit_e.append(exc["id"])
                    reasons.append(reason)
            if hit_e:
                matched_e_ids.update(hit_e)
                items.append(
                    {
                        "scenario_id": sc["id"],
                        "cause_id": cid,
                        "exception_ids": hit_e,
                        "status": matched_status,
                        "method": "rule",
                        "reason": "；".join(reasons),
                    }
                )
            else:
                # Candidate for optional LLM semantic check only if same step has remaining E
                same_step_es = [
                    e for e in exceptions if e.get("step_id") in (None, cause["phase_step_id"])
                ]
                rec = {
                    "scenario_id": sc["id"],
                    "cause_id": cid,
                    "exception_ids": [],
                    "status": "new_candidate" if existing_doc.get("complete", True) else "pending",
                    "method": "rule",
                    "reason": "原文已有异常 E 中未覆盖该触发原因（本方法新增补全）"
                    if existing_doc.get("complete", True)
                    else "原文异常摘录不完整，标记为 pending",
                }
                items.append(rec)
                if same_step_es and llm is not None:
                    ambiguous.append(
                        {
                            "cause_id": cid,
                            "scenario_id": sc["id"],
                            "phase_step_id": cause["phase_step_id"],
                            "g_condition": cause["condition"],
                            "candidate_exceptions": [
                                {
                                    "id": e["id"],
                                    "step_id": e["step_id"],
                                    "condition": e["condition"],
                                    "expected": e.get("expected"),
                                }
                                for e in same_step_es
                            ],
                        }
                    )

    pending: list[dict[str, Any]] = []
    if llm is not None and ambiguous:
        sys_prompt = (
            "你是 RR 需求异常对照审查助手。判断每条本方法生成的触发原因（g_condition）是否已被候选原文异常（candidate_exceptions）明确覆盖。"
            "严格标准：只有当原文异常明确覆盖同一具体触发原因时才判 covered；仅同步骤但具体失败原因不同必须判 new_candidate！"
            '返回严格 JSON：{"decisions":[{"cause_id":"T01","status":"covered|partial|new_candidate","exception_ids":[],"reason":"..."}]}'
        )
        try:
            resp = llm.ask_json(
                "07-diff-semantic", sys_prompt, {"pairs": ambiguous}, max_tokens=2048
            )
            eligible = {
                a["cause_id"]: {e["id"] for e in a["candidate_exceptions"]} for a in ambiguous
            }
            item_by_cid = {it["cause_id"]: it for it in items if it["cause_id"] in eligible}
            for dec in resp.get("decisions") or []:
                if not isinstance(dec, dict):
                    continue
                cid = dec.get("cause_id")
                st = dec.get("status")
                eids = [
                    e
                    for e in (dec.get("exception_ids") or [])
                    if e in exc_by_id and e in eligible.get(cid, set())
                ]
                if cid not in item_by_cid or st not in ("covered", "partial", "new_candidate"):
                    continue
                if st in ("covered", "partial") and not eids:
                    continue
                if st == "new_candidate" and (eids or not existing_doc.get("complete")):
                    continue
                item_by_cid[cid]["status"] = st
                item_by_cid[cid]["exception_ids"] = eids
                item_by_cid[cid]["method"] = "ecnu-max"
                item_by_cid[cid]["model_call_id"] = getattr(llm, "last_call_id", None)
                item_by_cid[cid]["reason"] = str(dec.get("reason") or item_by_cid[cid]["reason"])
                matched_e_ids.update(eids)
        except Exception as exc:
            pending.append(
                {
                    "id": "P-DIFF-LLM",
                    "stage": "diff",
                    "ref_ids": [a["cause_id"] for a in ambiguous],
                    "reason": f"ecnu-max 语义对照失败，保留确定性结果：{exc}",
                }
            )

    unmatched_e = [e["id"] for e in exceptions if e["id"] not in matched_e_ids]
    counts = {
        "total_g_scenarios": len(generated_doc["scenarios"]),
        "total_g_causes": len(items),
        "covered": sum(1 for i in items if i["status"] == "covered"),
        "partial": sum(1 for i in items if i["status"] == "partial"),
        "new_candidate": sum(1 for i in items if i["status"] == "new_candidate"),
        "pending": sum(1 for i in items if i["status"] == "pending"),
        "total_existing_e": len(exceptions),
        "matched_existing_e": len(matched_e_ids),
        "unmatched_existing_e": len(unmatched_e),
    }

    return {
        "version": VERSION,
        "kind": "diff",
        "project_id": generated_doc["project_id"],
        "case_id": generated_doc["case_id"],
        "run_id": run_id,
        "generated_sha256": gen_sha,
        "existing_sha256": ex_sha,
        "items": items,
        "unmatched_exception_ids": unmatched_e,
        "summary": counts,
        "pending": pending,
    }
