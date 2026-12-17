"""Algorithm-first 7-stage pipeline for rr-single-v1 (G generation + E diff, zero GT)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from scene_completion.workflow.rr_single.llm_helper import EcnuJsonRunner

VERSION = "rr-single-v1"
RULE_VERSION = "rr-single-rules-v1.0"
POLICY_VERSION = "rr-single-policy-v1.0"

CONCERN_LABELS = {
    "actor.identity.authentication": "A1 请求方身份 · 认证",
    "actor.identity.permission": "A1 请求方身份 · 授权",
    "actor.service.reject": "A2 外部服务响应 · 明确拒绝",
    "actor.service.timeout": "A2 外部服务响应 · 超时无响应",
    "actor.service.response_format": "A2 外部服务响应 · 响应格式异常",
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
    return re.sub(r"[\s，。；、：:;,.\-—（）()]+", "", text).lower()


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
    for step in case["steps"]:
        if step["kind"] == "interaction" and step["direction"] == "request":
            sender = part_by_id.get(step["sender"], {})
            if sender.get("kind") == "external_actor":
                return step["id"]
    for step in case["steps"]:
        if step["kind"] == "interaction" and step["direction"] == "request":
            return step["id"]
    return None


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
                if fld.get("role") == "external_status" or any(
                    "FAILED" in c or "REJECT" in c for c in fld.get("constraints", [])
                ):
                    add_fact(
                        step_id=step["id"],
                        request_id=step["parent_id"],
                        subject=part_by_id[step["sender"]]["name"],
                        field_id=fld["id"],
                        kind="external_result",
                        predicate=f"{part_by_id[step['sender']]['name']} 返回状态 {fld['name']} 可为失败/拒绝",
                        operator="status_failed",
                        value="FAILED",
                        origin="explicit",
                        method="rule",
                        source_ids=f_sources,
                        meta={"constraints": fld.get("constraints", [])},
                    )
            continue

        if step["direction"] == "request" and sender_kind == "external_actor":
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
    for ctx in context_snippets:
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

    # 6. Optional ecnu-max semantic enrichment for unstructured positive rules ONLY
    if llm is not None and unstructured_rules:
        valid_step_ids = set(step_by_id.keys())
        valid_source_ids = {s["id"] for s in project["sources"]} | {
            s["id"] for s in case["sources"]
        }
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
                req_id = step_by_id[sid].get("request_id") or primary_req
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
        if not req_step or req_step["kind"] != "interaction":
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
        return "actor.service.reject"
    if kind == "external_timeout":
        return "actor.service.timeout"
    if kind == "input":
        if op in ("required", "non_empty"):
            return "data.syntax.required"
        if op == "type":
            return "data.syntax.type"
        if op in ("range", "gte"):
            if (
                "总价" in fact["predicate"]
                or "满减" in fact["predicate"]
                or "跨字段" in fact["predicate"]
            ):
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
                    condition=f"循环中项失败：前序商品（如第 1 项）已锁库存后，第 k 项触发 {pred_summary}",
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
                    condition=f"{subj} 返回失败状态（payStatus=FAILED，如余额不足或支付被拒绝）",
                    origin=fact["origin"],
                )
            elif ckey == "actor.service.timeout":
                add_cause(
                    concern=concern,
                    fact_ids=[fact["id"]],
                    condition=f"调用 {subj} 超过 {val} 秒未返回响应（支付结果未知）",
                    origin=fact["origin"],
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

    # If an external service explicitly rejected the request at return step S6,
    # its paired request S5 did NOT succeed, so exclude S5's external effect.
    excluded_steps: set[str] = set()
    fail_step_obj = step_by_id.get(fail_step, {})
    if cause["concern_key"] == "actor.service.reject" and fail_step_obj.get("parent_id"):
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

    if explicit_hf is not None:
        sids = explicit_hf["source_ids"]
        if ckey == "actor.identity.authentication":
            return {
                "response": _field("提示登录状态失效或未登录", "explicit", sids, None),
                "flow": _field("中止下单流程，引导顾客重新登录", "explicit", sids, None),
                "state": _field("无库存锁定，无订单创建", "explicit", sids, None),
                "recovery": _field("重新登录后再次提交订单", "explicit", sids, None),
                "status": "ready",
            }
        return {
            "response": _field("提示具体前置校验失败原因", "explicit", sids, None),
            "flow": _field("中止本次下单，返回订单确认页", "explicit", sids, None),
            "state": _field("不锁定库存、不核销优惠券、不创建订单", "explicit", sids, None),
            "recovery": _field("顾客修改订单信息或更换优惠券后重新提交", "explicit", sids, None),
            "status": "ready",
        }

    # Algorithmically grounded default policies based strictly on failure_impact_level
    if impact == "external_irreversible":
        return {
            "response": _field(
                "提示支付结果同步中/系统处理异常，切勿重复支付",
                "default_policy",
                [],
                "rr-policy-external-irreversible-v1",
            ),
            "flow": _field(
                "中止正常成功返回，转入异步对账补偿任务",
                "default_policy",
                [],
                "rr-policy-external-irreversible-v1",
            ),
            "state": _field(
                "外部微信支付已扣款（不可回滚），本地订单标记为 PAYMENT_SYNC_PENDING",
                "default_policy",
                [],
                "rr-policy-external-irreversible-v1",
            ),
            "recovery": _field(
                "禁止重复扣款；通过异步对账补偿或人工介入核对流水号并补更新为 PAID",
                "default_policy",
                [],
                "rr-policy-external-irreversible-v1",
            ),
            "status": "ready",
        }

    if ckey == "operation.exec.batch_item_failure":
        loop_ctrl = _loop_for_step(case, cause["phase_step_id"])
        atomic = loop_ctrl.get("atomic", True) if loop_ctrl else True
        if cause.get("variant") == "loop_first_item":
            state_txt = "尚无已锁库存，不创建订单"
        elif atomic:
            state_txt = "释放前序已锁定商品库存，整单不核销优惠券、不创建订单"
        else:
            state_txt = "前序已成功项状态待确认，后续项不再执行"
        return {
            "response": _field(
                "提示具体缺货或已下架商品名称", "default_policy", [], "rr-policy-loop-sequential-v1"
            ),
            "flow": _field(
                "中止后续商品锁库存，返回购物车页面",
                "default_policy",
                [],
                "rr-policy-loop-sequential-v1",
            ),
            "state": _field(state_txt, "default_policy", [], "rr-policy-loop-sequential-v1"),
            "recovery": _field(
                "顾客调整购物车商品后重新提交订单",
                "default_policy",
                [],
                "rr-policy-loop-sequential-v1",
            ),
            "status": "ready",
        }

    if impact == "local_rollbackable":
        return {
            "response": _field(
                "提示系统下单繁忙/内部处理失败", "default_policy", [], "rr-policy-local-rollback-v1"
            ),
            "flow": _field(
                "中止下单流程，不发起外部微信支付",
                "default_policy",
                [],
                "rr-policy-local-rollback-v1",
            ),
            "state": _field(
                "本地事务回滚并释放已锁定库存，优惠券保持 UNUSED",
                "default_policy",
                [],
                "rr-policy-local-rollback-v1",
            ),
            "recovery": _field(
                "顾客可直接重试提交订单", "default_policy", [], "rr-policy-local-rollback-v1"
            ),
            "status": "ready",
        }

    if ckey == "actor.service.reject":
        return {
            "response": _field(
                "提示微信支付失败及具体失败原因",
                "default_policy",
                [],
                "rr-policy-external-payment-reject-v1",
            ),
            "flow": _field(
                "停止进入已支付流程，停留在待支付订单页",
                "default_policy",
                [],
                "rr-policy-external-payment-reject-v1",
            ),
            "state": _field(
                "订单保持 UNPAID 状态，已锁库存与已核销优惠券随待支付单保留（待确认超时释放规则）",
                "default_policy",
                [],
                "rr-policy-external-payment-reject-v1",
            ),
            "recovery": _field(
                "顾客可在有效期内重新发起支付或取消订单",
                "default_policy",
                [],
                "rr-policy-external-payment-reject-v1",
            ),
            "status": "ready",
        }

    if ckey == "actor.service.timeout":
        return {
            "response": _field(
                "提示微信支付响应超时，正在确认支付结果",
                "default_policy",
                [],
                "rr-policy-external-timeout-v1",
            ),
            "flow": _field(
                "停止即时返回成功，等待异步查单/回调确认结果",
                "default_policy",
                [],
                "rr-policy-external-timeout-v1",
            ),
            "state": _field(
                "订单暂保持 UNPAID（支付结果未知），不立即重复发起扣款",
                "default_policy",
                [],
                "rr-policy-external-timeout-v1",
            ),
            "recovery": _field(
                "系统异步查询微信支付结果；确认未扣款后再允许顾客重试支付",
                "default_policy",
                [],
                "rr-policy-external-timeout-v1",
            ),
            "status": "ready",
        }

    return {
        "response": _field("提示请求处理失败", "default_policy", [], "rr-policy-generic-v1"),
        "flow": _field("中止当前业务操作", "default_policy", [], "rr-policy-generic-v1"),
        "state": _field("保持系统原有业务状态不变", "default_policy", [], "rr-policy-generic-v1"),
        "recovery": _field("修正条件后重试", "default_policy", [], "rr-policy-generic-v1"),
        "status": "ready",
    }


def _violates_irreversible_safety(path_obj: dict[str, Any]) -> bool:
    combined = " ".join(
        str((path_obj.get(k) or {}).get("value") or "")
        for k in ("response", "flow", "state", "recovery")
    )
    if "重新支付" in combined or "重新发起支付" in combined or "重新扣款" in combined:
        if "禁止" not in combined and "切勿" not in combined and "不可" not in combined:
            return True
    return False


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
    paths: list[dict[str, Any]] = []
    pending = list(causes_doc.get("pending", []))
    llm_candidates: list[dict[str, Any]] = []
    snapshots: dict[str, tuple[list[dict[str, Any]], str]] = {}

    for cause in causes_doc["causes"]:
        committed, impact = _compute_failure_snapshot(case, cause)
        snapshots[cause["id"]] = (committed, impact)
        explicit_hf = _match_explicit_handling(facts_doc, cause)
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
                        "严禁建议本地回滚或让用户重新扣款/重新支付；必须提示禁止重复扣款并转入异步对账补偿或人工处理"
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
            "2) 当 failure_impact_level 为 external_irreversible 时，绝对禁止建议回滚外部扣款或让用户重新支付，必须走异步对账补偿/人工处理；"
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
            by_pid = {p["id"]: p for p in paths}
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
                target.update(proposed)
                target["derivation_method"] = "ecnu-max"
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
def _scenario_title(anchor: dict[str, Any], concerns: list[dict[str, Any]], impact: str) -> str:
    keys = {c["key"] for c in concerns}
    if keys == {"actor.identity.authentication"}:
        return "顾客身份认证失败，中止下单并引导登录"
    if impact == "external_irreversible":
        return "外部扣款成功后本地状态更新失败（禁止重复扣款，转入对账补偿）"
    if "operation.exec.batch_item_failure" in keys:
        return "购物车批量锁库存中途失败，释放已锁库存并返回修改"
    if keys == {"actor.service.reject"}:
        return "外部微信支付返回失败，保留待支付订单支持重试"
    if keys == {"actor.service.timeout"}:
        return "外部微信支付调用超时，暂保待支付状态并异步确认结果"
    if "operation.exec.internal_failure" in keys:
        return "本地建单与核销事务执行失败，回滚并释放库存"
    if any(k.startswith("data.") or k.startswith("operation.pre.") for k in keys):
        return "下单前置数据与优惠券资格校验失败，拦截下单并返回修改"
    return f"{anchor['operation']} 异常场景"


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
        # Note: for loop first-item vs middle-item, keep in same scenario if anchor & impact family match
        gkey = (
            path["anchor_id"],
            path["failure_impact_level"],
            _norm_text((path.get("response") or {}).get("value")),
            _norm_text((path.get("flow") or {}).get("value")),
            _norm_text((path.get("recovery") or {}).get("value")),
        )
        # Keep external_irreversible strictly isolated from any other group
        groups.setdefault(gkey, []).append(path)

    scenarios: list[dict[str, Any]] = []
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
            f"响应：{(first.get('response') or {}).get('value', '')}",
            f"流程：{(first.get('flow') or {}).get('value', '')}",
            f"状态：{(first.get('state') or {}).get('value', '')}",
            f"恢复：{(first.get('recovery') or {}).get('value', '')}",
        ]
        scenarios.append(
            {
                "id": f"G{len(scenarios) + 1:02d}",
                "anchor_id": anchor["id"],
                "phase_step_id": anchor["phase_step_id"],
                "level": level,
                "failure_impact_level": impact,
                "title": _scenario_title(anchor, c_objs, impact),
                "concern_ids": concern_ids,
                "cause_ids": cause_ids,
                "path_ids": path_ids,
                "expected": "；".join(expected_parts),
                "handling_origin": (first.get("response") or {}).get("origin", "default_policy"),
                "derivation_method": first.get("derivation_method", "rule_default_policy"),
            }
        )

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
        "version": VERSION,
        "kind": "generated",
        "project_id": project["project_id"],
        "case_id": case["case_id"],
        "run_id": run_id,
        "rule_version": RULE_VERSION,
        "policy_version": POLICY_VERSION,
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

    # Token/auth missing
    if ("authToken" in c_text or "登录凭证" in c_text) and "缺失" in c_text:
        if ("authToken" in e_text or "登录" in e_text) and (
            "未携带" in e_text or "缺失" in e_text or "未登录" in e_text
        ):
            return "covered", "同步骤认证凭证缺失规则直接对齐"
    # Address missing
    if ("addressId" in c_text or "收货地址" in c_text) and ("缺失" in c_text or "为空" in c_text):
        if ("addressId" in e_text or "收货地址" in e_text) and (
            "未填写" in e_text or "为空" in e_text or "缺失" in e_text
        ):
            return "covered", "同步骤收货地址必填校验直接对齐"
    # WeChatPay FAILED
    if cause["concern_key"] == "actor.service.reject":
        if (
            "FAILED" in e_text
            or "余额不足" in e_text
            or "支付失败" in e_text
            or "支付被拒绝" in e_text
        ):
            return "covered", "同步骤外部支付明确失败分支直接对齐"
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
            for exc in exceptions:
                status, reason = _deterministic_e_match(cause, exc)
                if status == "covered":
                    hit_e.append(exc["id"])
                    reasons.append(reason)
            if hit_e:
                matched_e_ids.update(hit_e)
                items.append(
                    {
                        "scenario_id": sc["id"],
                        "cause_id": cid,
                        "exception_ids": hit_e,
                        "status": "covered",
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
            "严格标准：只有当原文异常明确覆盖同一具体触发原因时才判 covered；仅同步骤但具体失败原因不同（例如 E 只写了地址为空，G 是数量超范围或优惠券过期；E 只写了 Token 缺失，G 是 Token 过期；E 只写了支付 FAILED，G 是支付超时）必须判 new_candidate！"
            '返回严格 JSON：{"decisions":[{"cause_id":"T01","status":"covered|partial|new_candidate","exception_ids":[],"reason":"..."}]}'
        )
        try:
            resp = llm.ask_json(
                "07-diff-semantic", sys_prompt, {"pairs": ambiguous}, max_tokens=2048
            )
            item_by_cid = {it["cause_id"]: it for it in items}
            for dec in resp.get("decisions") or []:
                if not isinstance(dec, dict):
                    continue
                cid = dec.get("cause_id")
                st = dec.get("status")
                eids = [e for e in (dec.get("exception_ids") or []) if e in exc_by_id]
                if cid not in item_by_cid or st not in ("covered", "partial", "new_candidate"):
                    continue
                if st in ("covered", "partial") and not eids:
                    continue
                item_by_cid[cid]["status"] = st
                item_by_cid[cid]["exception_ids"] = eids
                item_by_cid[cid]["method"] = "ecnu-max"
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
