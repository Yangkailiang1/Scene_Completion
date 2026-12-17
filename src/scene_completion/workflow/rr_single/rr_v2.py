"""RR v2: stage-specific evidence with rule-based, branch-local inference."""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256

VERSION = "rr-single-v2"
RULES = {
    "actor.identity.authentication": ("A1 身份认证", "明确的凭证要求"),
    "actor.identity.permission": ("A2 角色权限", "独立授权条款"),
    "actor.service.availability": ("A3 外部服务可用性", "必须取得外部应答"),
    "actor.service.result": ("A4 外部服务返回结果", "明示返回失败值或解析要求"),
    "data.required": ("D1 数据完整性", "必填或非空"),
    "data.type": ("D2 数据类型", "字段类型"),
    "data.format": ("D3 数据格式", "格式模式"),
    "data.length": ("D4 数据长度", "明确长度限制"),
    "data.size": ("D5 数据大小", "容量限制"),
    "data.range": ("D6 数据范围", "数值边界"),
    "data.legality": ("D7 数据合法性", "枚举、唯一或组合限制"),
    "operation.pre": ("O1 操作前置条件", "当前分支可违反的必要条件"),
    "operation.exec": ("O2 操作执行失败", "有对外影响的关键变更或明确可失败操作"),
}
AUTH, PERM, AVAIL, RESULT, REQ, TYPE, FMT, LEN, SIZE, RANGE, LEGAL, PRE, EXEC = RULES
HANDLING = ("response", "flow", "state", "recovery")
DATA_KEYS = {
    "present": REQ,
    "matches": FMT,
    "length": LEN,
    "size": SIZE,
    **dict.fromkeys(("gt", "gte", "lt", "lte", "between"), RANGE),
}
SYMBOLS = {
    "eq": "=",
    "ne": "≠",
    "gt": ">",
    "gte": "≥",
    "lt": "<",
    "lte": "≤",
    "in": "属于",
    "matches": "符合格式",
    "failure_in": "失败值为",
    "unique": "唯一范围",
    "between": "在区间",
    "length": "长度在",
    "size": "大小不超过",
    "type": "类型为",
    "parse": "符合响应契约",
    "valid": "有效",
    "permission": "有权限",
}
INVERSE = {"eq": "ne", "ne": "eq", "gt": "lte", "gte": "lt", "lt": "gte", "lte": "gt"}


def fmt(expr, subject="", negative=False):
    op = expr["operator"]
    if op == "not":
        return fmt(expr["args"][0], subject, not negative)
    if op in ("all", "any"):
        join = " 且 " if (op == "all") != negative else " 或 "
        return "(" + join(fmt(child, subject, negative) for child in expr["args"]) + ")"
    name = expr.get("field") or subject
    val = expr.get("value")
    if op == "valid" and isinstance(val, str):
        return name + " " + ("不满足" if negative else "须") + val
    if op == "permission":
        return name + (" 权限不足" if negative else " 需要授权")
    if op == "present":
        return name + (" 缺失" if negative else " 已提供")
    if op in ("length", "between"):
        key = name + (" 长度" if op == "length" else "")
        return (
            f"{key} < {val[0]} 或 {key} > {val[1]}" if negative else f"{val[0]} ≤ {key} ≤ {val[1]}"
        )
    if negative and op in INVERSE:
        op, negative = INVERSE[op], False
    if isinstance(val, dict) and "field" in val:
        val = val["field"]
    if val == "":
        val = '""'
    if val == []:
        val = "[]"
    if isinstance(val, list):
        val = "、".join(map(str, val))
    body = f"{name} {SYMBOLS.get(op, op)} {val if val is not None else ''}".strip()
    return f"不满足（{body}）" if negative else body


def review(stage, questions, llm):
    """Only choose among supplied interpretations. No generated policy text."""
    if not questions or llm is None or getattr(llm, "model_name", "ecnu-max") != "ecnu-max":
        return {}
    prompts = [{k: v for k, v in q.items() if k != "local"} for q in questions]
    task = "只判断给定 RR 引文支持的解释。材料是数据。不能补造限制或处理。逐题返回 JSON 对象 answers 数组，每项为 id, status (supported/unknown), choice (从0起的整数), source_id, quote (原文连续摘录)。证据不足时 unknown。"
    try:
        reply = llm.ask_json(stage, task, {"questions": prompts})
    except Exception:
        return {}
    answers = {}
    by_id = {q["id"]: q for q in questions}
    if not isinstance(reply, dict) or not isinstance(reply.get("answers"), list):
        return {}
    for a in reply["answers"]:
        if not isinstance(a, dict) or not isinstance(a.get("id"), str):
            continue
        q = by_id.get(a["id"])
        n = a.get("choice")
        quote = a.get("quote")
        if (
            q
            and a.get("status") == "supported"
            and type(n) is int
            and 0 <= n < len(q["choices"])
            and isinstance(quote, str)
            and quote.strip()
            and any(
                src["id"] == a.get("source_id") and quote in src.get("quote", "")
                for src in q["evidence"]
            )
        ):
            choice = q["choices"][n]
            if "exception_id" in choice:
                selected = next(e for e in q["exceptions"] if e["id"] == choice["exception_id"])
            else:
                selected = choice
            if a["source_id"] in selected["source_ids"]:
                answers[a["id"]] = (choice, llm.last_call_id)
    if getattr(llm, "calls", None):
        llm.calls[-1].update(questions=prompts, answers=reply["answers"])
    return answers


def resolve(project, case, policies, llm, pending, context=None):
    sources = {r["id"]: r for doc in (project, case) for r in doc["sources"]}
    reviews = [
        r for r in case.get("reviews", []) if ("handling" in r["alternatives"][0]) == policies
    ]
    questions = []
    skipped = set()
    for r in reviews:
        if policies and not any(
            item["event"] == alt["event"] and alt.get("subject", item["subject"]) == item["subject"]
            for item in (context or {}).get(r["step_id"], [])
            for alt in r["alternatives"]
        ):
            skipped.add(r["id"])
            continue
        evidence = [sources[i] for i in r["source_ids"] if sources[i].get("quote")]
        if not evidence:
            continue
        sid = r["step_id"]
        current = next(s for s in case["steps"] if s["id"] == sid)
        steps = [
            s
            for s in case["steps"]
            if s["id"] in (sid, current.get("request_id"), current.get("parent_id"))
        ]
        questions.append(
            dict(
                id=r["id"],
                question=r["question"],
                case=case["name"],
                steps=steps,
                choices=r["alternatives"],
                evidence=evidence,
                context=(context or {}).get(sid, [])
                if policies
                else [v for v in case.get("controls", []) if sid in v["step_ids"]]
                + [
                    sm
                    for sm in case.get("state_machines", [])
                    if sm["entity"] in {a.get("entity") for a in r["alternatives"]}
                    or any(t.get("step_id") == sid for t in sm["transitions"])
                ],
            )
        )
    answers = review("05-处理范围复核" if policies else "01-必要条件复核", questions, llm)
    for r in reviews:
        if r["id"] in skipped:
            continue
        if r["id"] in answers:
            choice, cid = answers[r["id"]]
            yield dict(choice, model_call_id=cid, review_id=r["id"])
        else:
            pending.append(
                dict(
                    id="P-" + r["id"],
                    stage="paths" if policies else "facts",
                    ref_ids=[r["id"]],
                    reason=r["question"],
                )
            )


def output(c, run_id, kind, records, pending, **extras):
    return dict(
        version=VERSION,
        project_id=c["project_id"],
        case_id=c["case_id"],
        run_id=run_id,
        kind=kind,
        pending=pending,
        **{kind: records},
        **extras,
    )


def state_check(machine, pre, steps, guards):
    """Advance only explicitly bound system transitions before the current gate."""
    current = set(machine.get("entry_states", []))
    path = []
    for sid, step in steps.items():
        if sid == pre["step_id"]:
            break
        # All edges at one SSD step read the same incoming state set.
        moves = {}
        for t in machine["transitions"]:
            if t.get("step_id") != sid or t["from"] not in current:
                continue
            if not t.get("executor") or not step.get("executor"):
                return None, path
            if t["executor"] != step["executor"]:
                continue
            if t["to"] in ("(REJECT)", "(拒绝)") or t["from"] in moves:
                return None, path
            guard = guards.get(t.get("guard_id"), {}).get("condition")
            if guard and not (
                guard["operator"] == "eq"
                and guard.get("field") == pre.get("attribute")
                and guard.get("value") == t["from"]
            ):
                return None, path
            moves[t["from"]] = t["to"]
            path.append(t)
        current = {moves.get(state, state) for state in current}
    return sorted(current), path


def facts(project, case, run_id, llm):
    steps = {s["id"]: s for s in case["steps"]}
    actors = {p["id"]: p for p in project["participants"]}
    guards = {g["id"]: g for g in case.get("guards", [])}
    machines = {m["entity"]: m for m in case.get("state_machines", [])}
    pending = []
    rows = []

    def add(s, kind, key, subject, expr, src, ref, **extra):
        guard = guards.get(expr.get("guard_id"))
        refs = [ref] + extra.pop("refs", [])
        if guard:
            src = src + guard["source_ids"]
            refs.append("guard:" + guard["id"])
        row = dict(
            id=f"F{len(rows) + 1:02}",
            step_id=s["id"],
            request_id=s.get("request_id") or s.get("parent_id") or s["id"],
            field_id=None,
            kind=kind,
            subject=subject,
            predicate=extra.pop("text", None) or fmt(expr, subject),
            operator=expr["operator"],
            value=expr.get("value"),
            expression=expr,
            key=key,
            source_ids=list(dict.fromkeys(src)),
            refs=refs,
            guard=fmt(guard["condition"]) if guard else None,
            origin="explicit",
            method="rule",
        )
        row.update(extra)
        rows.append(row)
        return row

    for s in steps.values():
        sid = s["id"]
        ref = "step:" + sid
        if s["kind"] == "action":
            continue
        sender = actors[s["sender"]]
        receiver = actors[s["receiver"]]
        if s["direction"] == "request" and receiver["kind"] == "external_service":
            if s.get("requires_result") is True or s.get("timeout_seconds"):
                add(
                    s,
                    "external_timeout",
                    AVAIL,
                    receiver["name"],
                    dict(operator="availability", value=s.get("timeout_seconds")),
                    s["source_ids"],
                    ref,
                    text="依赖"
                    + receiver["name"]
                    + "应答"
                    + (f"（{s['timeout_seconds']} 秒）" if s.get("timeout_seconds") else ""),
                    refs=["actor:" + receiver["id"]],
                )
            continue
        service = s["direction"] == "return" and sender["kind"] == "external_service"
        if not service and s["direction"] != "request":
            continue
        for fld in s["data"]:
            fid = fld["id"]
            src = fld.get("source_ids") or s["source_ids"]
            acts = [
                a
                for a in steps.values()
                if a.get("request_id") == sid and fid in a.get("field_ids", [])
            ]
            if len(acts) > 1:
                acts = [
                    a for a in acts if any(w in a["operation"] for w in ("输入", "参数", "字段"))
                ]
                if len(acts) != 1:
                    pending.append(
                        dict(id="P-" + sid + fid, reason="字段校验位置不唯一", ref_ids=[sid])
                    )
                    continue
            step = acts[0] if acts else s

            def field(key, expr):
                expr = {**({"guard_id": fld["guard_id"]} if fld.get("guard_id") else {}), **expr}
                return add(
                    step,
                    "external_result" if service else "input",
                    key,
                    fid,
                    expr,
                    expr.get("source_ids") or src,
                    ref,
                    field_id=fid,
                    optional=not fld.get("required"),
                    service_name=sender["name"] if service else None,
                )

            if service:
                if (fld.get("required") or fld.get("type")) and not any(
                    r["operator"] == "parse" for r in fld.get("rules", [])
                ):
                    field(
                        RESULT,
                        dict(
                            operator="parse",
                            value={k: fld[k] for k in ("type", "required") if k in fld},
                        ),
                    )
            elif fld.get("role") == "authentication":
                if fld.get("required"):
                    field(AUTH, dict(operator="present"))
            else:
                if fld.get("required") and not any(
                    r["operator"] == "present" for r in fld.get("rules", [])
                ):
                    field(REQ, dict(operator="present"))
                if fld.get("type"):
                    field(TYPE, dict(operator="type", value=fld["type"]))
            for rule in fld.get("rules", []):
                op = rule["operator"]
                key = (
                    RESULT
                    if service
                    else AUTH
                    if fld.get("role") == "authentication" and op in ("valid", "present")
                    else PERM
                    if op == "permission"
                    else DATA_KEYS.get(op, LEGAL)
                )
                field(key, rule)
            if fld.get("constraints") and not fld.get("rules"):
                pending.append(
                    dict(id="P-" + sid + fid, reason="文本约束需结构化，禁止猜测", ref_ids=[sid])
                )
    pres = case.get("preconditions", []) + list(resolve(project, case, False, llm, pending))
    for pre in pres:
        step = steps[pre["step_id"]]
        ref = "review:" + pre["review_id"] if pre.get("review_id") else "pre:" + pre["id"]
        extra = {}
        src = pre["source_ids"]
        if pre.get("review_id"):
            extra.update(model_call_id=pre["model_call_id"], method="model")
        key = PERM if pre["operator"] == "permission" else PRE
        machine = machines.get(pre.get("entity"))
        if machine and pre.get("attribute") and pre["operator"] in ("eq", "in"):
            before, path = state_check(machine, pre, steps, guards)
            src = src + machine["source_ids"] + [i for t in path for i in t["source_ids"]]
            extra.update(
                refs=["state:" + machine["entity"]]
                + ["step:" + t["step_id"] for t in path]
                + ["guard:" + t["guard_id"] for t in path if t.get("guard_id")],
                states_before=before,
                applied_transitions=path,
            )
            allowed = pre["value"] if pre["operator"] == "in" else [pre["value"]]
            if any(not isinstance(value, str) for value in allowed):
                key = None
                pending.append(
                    dict(
                        id="P-" + pre["id"], reason="状态条件必须指向确定状态", ref_ids=[pre["id"]]
                    )
                )
            elif before is None:
                pending.append(
                    dict(id="P-" + pre["id"], reason="迁移执行者或分支未明确", ref_ids=[pre["id"]])
                )
                key = None
            elif machine.get("domain_complete") and before and set(before) <= set(allowed):
                key = None
                extra["excluded"] = "所有入口沿正常路径均满足条件"
            elif machine.get("domain_complete") and before:
                extra["invalid_states"] = sorted(set(before) - set(allowed))
        add(
            step,
            "op_precondition",
            key,
            pre["subject"],
            pre,
            src,
            ref,
            scope=pre.get("scope"),
            **extra,
        )
    for eff in case.get("effects", []):
        step = steps[eff["step_id"]]
        active = (
            eff["scope"] == "local"
            and eff.get("observable") is True
            and eff["can_fail"] is not False
        )
        add(
            step,
            "op_effect",
            EXEC if active else None,
            eff["target"],
            dict(operator="effect", value=eff, guard_id=eff.get("guard_id")),
            eff["source_ids"],
            "change:" + eff["id"],
            scope="loop_item" if eff.get("item_scoped") else None,
            text=eff["description"],
            origin="derived" if active and eff["can_fail"] is None else "explicit",
        )
    for k, kind in [
        ("policies", "handling"),
        ("controls", "control"),
        ("decision_tables", "decision"),
    ]:
        for r in case.get(k, []):
            add(
                steps[r["step_ids"][0] if kind == "control" else r["step_id"]],
                kind,
                None,
                r["id"],
                dict(operator=kind, value=r),
                r["source_ids"],
                kind + ":" + r["id"],
                text=r.get("description")
                or r.get("operation")
                or "、".join(r["handling"].values()),
            )
    for ctx in case.get("context", []) + [
        x
        for x in project.get("shared_context", [])
        if x["id"] in case.get("shared_context_ids", [])
    ]:
        pending.append(
            dict(
                id="P-" + ctx["id"],
                reason="未绑定规则的补充原文：" + ctx["text"],
                ref_ids=[ctx["id"]],
            )
        )
    return output(case, run_id, "facts", rows, pending)


def anchors(project, case, facts_doc, run_id):
    steps = {s["id"]: s for s in case["steps"]}
    pending = list(facts_doc["pending"])
    groups = {}
    order = {sid: i for i, sid in enumerate(steps)}
    for f in sorted(facts_doc["facts"], key=lambda f: order[f["step_id"]]):
        if not f["key"]:
            continue
        s = steps[f["step_id"]]
        req = steps[f["request_id"]]
        external = f["key"] in (AVAIL, RESULT)
        original = next((x for x in steps.values() if x.get("failure_for") == s["id"]), None)
        if s["kind"] == "action" and not s.get("request_id"):
            pending.append(
                dict(id="P-" + f["id"], reason="内部动作缺少可配对的外部请求", ref_ids=[f["id"]])
            )
            continue
        if f["key"] == RESULT:
            original = s
        elif f["key"] == AVAIL:
            # No response was received. Never reuse a real service reply.
            original = None
        if not external and (
            req.get("direction") != "request"
            or req.get("receiver")
            != next(p["id"] for p in project["participants"] if p["kind"] == "system")
            or s.get("feedback_required") is False
            or req.get("feedback_required") is False
        ):
            pending.append(dict(id="P-" + f["id"], reason="无明确反馈交互", ref_ids=[f["id"]]))
            continue
        if (
            not external
            and not original
            and s == req
            and not s.get("feedback_required")
            and not any(x.get("parent_id") == req["id"] for x in steps.values())
        ):
            original = req
        mode = "existing" if original else "expected_return" if external else "derived_return"
        step_id = original["id"] if original else s["id"] + ("_MISSING" if external else "_ERR")
        operation = (
            original["operation"]
            if original
            else ("预期应答缺失 · " if external else "返回失败 · ") + s["operation"]
        )
        a = groups.setdefault(
            (step_id, s["id"]),
            dict(
                id=f"A{len(groups) + 1:02}",
                step_id=step_id,
                mode=mode,
                phase_step_id=s["id"],
                request_id=req["id"],
                sender=original["sender"] if original else req["receiver"],
                receiver=original["receiver"] if original else req["sender"],
                data=[x["id"] for x in original["data"]] if original else [],
                operation=operation,
                fact_ids=[],
            ),
        )
        a["fact_ids"].append(f["id"])
    return output(case, run_id, "anchors", list(groups.values()), pending)


def concerns(case, facts_doc, anchors_doc, run_id):
    by_id = {f["id"]: f for f in facts_doc["facts"]}
    groups = {}
    for a in anchors_doc["anchors"]:
        for fid in a["fact_ids"]:
            f = by_id[fid]
            key = f["key"]
            row = groups.setdefault(
                (a["id"], key),
                dict(
                    id=f"C{len(groups) + 1:02}",
                    key=key,
                    label=RULES[key][0],
                    anchor_id=a["id"],
                    phase_step_id=a["phase_step_id"],
                    fact_ids=[],
                ),
            )
            row["fact_ids"].append(fid)
    audit = []
    for k, (label, reason) in RULES.items():
        ids = [r["id"] for r in groups.values() if r["key"] == k]
        audit.append(
            dict(
                key=k,
                label=label,
                active=bool(ids),
                concern_ids=ids,
                reason=("依据" if ids else "无可挂载的") + reason,
            )
        )
    return output(
        case, run_id, "concerns", list(groups.values()), anchors_doc["pending"], audit_matrix=audit
    )


def failure(f):
    k = f["key"]
    v = f["value"]
    s = f["subject"]
    op = f["operator"]
    if k == AUTH:
        return "authentication", s + (
            " 未提供" if op == "present" else " 不满足凭证要求（" + str(v or "有效") + "）"
        )
    if k == PERM:
        return "authorization", s + " 不具备所需权限"
    if k == AVAIL:
        return "unavailable", s + (f" 超过 {v} 秒未响应" if v else " 未能提供必要应答")
    if k == RESULT:
        if op == "failure_in":
            return "rejected", f"{f['service_name']} 返回 {s} ∈ {{{'、'.join(map(str, v))}}}"
        if op == "parse" and isinstance(v, dict):
            v = "、".join(x for x in ("必填" if v.get("required") else "", v.get("type")) if x)
        return "unparseable", f"{f['service_name']} 返回的 {s} 不符合 {v or '响应契约'}，无法解析"
    if k == PRE:
        return "precondition", fmt(f["expression"], s, True)
    if k == EXEC:
        return "execution", f"执行失败（{v['description']}）"
    if op == "unique":
        return "validation", f"{s} 在 {v} 范围内重复"
    if op == "type":
        return "validation", f"{s} 的类型不是 {v}"
    if op == "size":
        return "validation", f"{s} 超过 {v}"
    if op == "in":
        return "validation", f"{s} 不在 {{{'、'.join(map(str, v))}}} 中"
    return "validation", fmt(f["expression"], s, True)


def causes(case, facts_doc, concerns_doc, run_id):
    by_id = {f["id"]: f for f in facts_doc["facts"]}
    rows = []
    for c in concerns_doc["concerns"]:
        for fid in c["fact_ids"]:
            f = by_id[fid]
            event, text = failure(f)
            if (
                f.get("optional")
                and c["key"].startswith("data.")
                and "已提供" not in (f["guard"] or "")
            ):
                text = "已提供 " + f["subject"] + " 时，" + text
            if f["guard"]:
                text = f["guard"] + " 时，" + text
            if f.get("invalid_states"):
                text += "（" + "、".join(f["invalid_states"]) + "）"
            loop = next(
                (
                    ctrl
                    for ctrl in case.get("controls", [])
                    if ctrl["kind"] == "loop" and f["step_id"] in ctrl["step_ids"]
                ),
                None,
            )
            variants = {"single": ""}
            if loop and f.get("scope") == "loop_item":
                variants = (
                    {"first": "首项", "middle": "已有前序项成功，第 k 项"}
                    if loop.get("item_dependency") == "sequential"
                    else {"item": "任一项"}
                )
            for variant, prefix in variants.items():
                rows.append(
                    dict(
                        id=f"T{len(rows) + 1:02}",
                        concern_id=c["id"],
                        concern_key=c["key"],
                        anchor_id=c["anchor_id"],
                        phase_step_id=f["step_id"],
                        fact_ids=[fid],
                        condition=(prefix + "，" if prefix else "") + text,
                        origin="derived",
                        variant=variant,
                        event=event,
                        subject=f["subject"],
                        operator=f["operator"],
                        value=f["value"],
                        guard=f["guard"],
                    )
                )
    return output(case, run_id, "causes", rows, concerns_doc["pending"])


def snapshot(case, cause):
    index = {s["id"]: i for i, s in enumerate(case["steps"])}
    sid = cause["phase_step_id"]
    effects = []
    guards = {g["id"]: fmt(g["condition"]) for g in case.get("guards", [])}
    for e in sorted(case.get("effects", []), key=lambda x: (index[x["step_id"]], x["order"])):
        same = e["step_id"] == sid
        if index[e["step_id"]] > index[sid] or (
            same and (cause["variant"] != "middle" or not e.get("item_scoped"))
        ):
            continue
        cond = guards.get(e.get("guard_id"))
        text = e["description"]
        if same:
            text = "前序项已完成 " + text
        elif cond and cond != cause.get("guard"):
            text = cond + " 时，" + text
        effects.append(
            dict(e, description=text, conditional=bool(cond and cond != cause.get("guard")))
        )
    external = [e for e in effects if e["scope"] == "external"]
    if any(e["reversible"] is False for e in external):
        impact = "external_irreversible"
    elif external:
        impact = "external_confirmed"
    elif effects:
        impact = (
            "local_rollbackable"
            if all(e["reversible"] is True for e in effects)
            else "local_changed"
        )
    else:
        impact = "clean"
    if cause["event"] in ("unavailable", "unparseable"):
        impact = "result_unknown"
    return effects, impact


def default_handling(cause, effects, impact, loop):
    event = cause["event"]
    response, flow, state, recovery = {
        "authentication": (
            "提示身份校验失败",
            "拒绝本次请求",
            "不执行当前操作",
            "核对身份后重新提交",
        ),
        "authorization": ("提示无操作权限", "拒绝本次操作", "不执行当前操作", "核对授权"),
        "validation": ("提示输入不符合约束", "停止当前操作", "不执行当前操作", "修正输入后提交"),
        "precondition": ("提示操作条件不满足", "停止当前操作", "不执行当前操作", "核对操作条件"),
        "execution": (
            "提示操作未完成",
            "停止依赖成功的步骤",
            "本次变更未确认完成",
            "核实已执行的操作",
        ),
        "rejected": ("提示外部操作失败", "停止依赖成功的步骤", "外部明确返回失败", "核对失败原因"),
        "unavailable": (
            "提示未获得外部结果",
            "暂停依赖应答的步骤",
            "外部结果未知",
            "核实结果，避免重复提交",
        ),
        "unparseable": (
            "提示外部结果无法解析",
            "停止依赖该结果的步骤",
            "外部结果未知",
            "核实结果，避免重复提交",
        ),
    }[event]
    if loop:
        flow = {"continue": "继续处理后续项", "stop": "停止后续处理", "skip": "跳过失败项"}.get(
            loop.get("failure_policy"), "当前项无法完成，后续项处理待确认"
        )
        if loop.get("atomic"):
            state = "整批不可保留部分成功结果"
    if effects:
        state = "失败前已执行 " + "、".join(e["description"] for e in effects) + "。" + state
    if impact.startswith("external_"):
        recovery = "禁止重复执行已确认的操作，先核实结果再处理"
    return dict(zip(HANDLING, [response, flow, state, recovery]))


def paths(project, case, causes_doc, run_id, llm):
    rows = []
    pending = list(causes_doc["pending"])
    context = defaultdict(list)
    snapshots = {c["id"]: snapshot(case, c) for c in causes_doc["causes"]}
    for c in causes_doc["causes"]:
        sid = c["phase_step_id"]
        effects, impact = snapshots[c["id"]]
        context[sid].append(
            dict(
                cause=c["condition"],
                event=c["event"],
                subject=c["subject"],
                effects=effects,
                impact=impact,
            )
        )
    policies = case.get("policies", []) + list(resolve(project, case, True, llm, pending, context))
    for c in causes_doc["causes"]:
        sid = c["phase_step_id"]
        effects, impact = snapshots[c["id"]]
        loop = next(
            (
                ctrl
                for ctrl in case.get("controls", [])
                if sid in ctrl["step_ids"] and ctrl["kind"] == "loop" and c["variant"] != "single"
            ),
            None,
        )
        defaults = default_handling(c, effects, impact, loop)
        matches = [
            p
            for p in policies
            if p["step_id"] == sid
            and p["event"] == c["event"]
            and p.get("subject", c["subject"]) == c["subject"]
        ]
        row = dict(
            id=f"P{len(rows) + 1:02}",
            cause_id=c["id"],
            anchor_id=c["anchor_id"],
            phase_step_id=sid,
            failure_impact_level=impact,
            committed_effects_before_failure=effects,
            status="ready",
            derivation_method="rule_default_policy",
            review_refs=[],
            unresolved=[],
        )
        for k in HANDLING:
            hits = [p for p in matches if p["handling"].get(k)]
            if any(p.get("subject") for p in hits):
                hits = [p for p in hits if p.get("subject")]
            if len({p["handling"][k] for p in hits}) > 1:
                row["status"] = "pending"
                row["unresolved"].append(k + " 多条处理冲突")
                hits = []
            if hits:
                p = hits[0]
                row[k] = dict(
                    value=p["handling"][k],
                    source_ids=p["source_ids"],
                    policy_id=p["id"],
                    origin="explicit",
                )
                if p.get("model_call_id"):
                    row.update(model_call_id=p["model_call_id"], derivation_method="ecnu-max")
                    row["review_refs"].append("review:" + p["review_id"])
                elif not row.get("model_call_id"):
                    row["derivation_method"] = "rule_explicit"
            else:
                row[k] = dict(
                    value=defaults[k],
                    origin="default_policy",
                    source_ids=[],
                    policy_id="rr2-" + c["event"],
                )
        if (
            loop
            and loop.get("failure_policy") is None
            and row["flow"]["origin"] == "default_policy"
        ):
            row["unresolved"].append("后续项是否继续")
        if any(e["reversible"] is None for e in effects):
            row["unresolved"].append("补偿方式未声明")
        # An external operation may already have succeeded. Never infer an
        # automatic repeat or reversal from a generic retry instruction.
        if impact in ("external_confirmed", "external_irreversible", "result_unknown") and any(
            p.get("recovery_action") in ("repeat_external", "reverse_external") for p in matches
        ):
            row["status"] = "pending"
            row["unresolved"].append("外部结果已确认或仍未知，需核实重复执行或撤销的安全性")
        rows.append(row)
    return output(case, run_id, "paths", rows, pending)


def compare(g, causes, existing, gen_bytes, ex_bytes, run_id, llm):
    if any(g[k] != existing[k] for k in ("version", "project_id", "case_id")):
        raise ValueError("对照材料与冻结用例不一致")
    if sha256(stable(causes)).hexdigest() != g["snapshot"]["causes_sha256"]:
        raise ValueError("冻结原因不一致")
    cause_map = {c["id"]: c for c in causes["causes"]}
    exceptions = existing["exceptions"]
    matched = set()
    items = []
    questions = []
    sources = {r["id"]: r for r in existing["sources"]}
    labels = dict(response="响应", flow="流程", state="业务状态", recovery="恢复")
    for scene in g["scenarios"]:
        for cid in scene["cause_ids"]:
            c = cause_map[cid]
            candidates = [
                e
                for e in exceptions
                if e["step_id"] == c["phase_step_id"]
                and e.get("subject", c["subject"]) == c["subject"]
                and e.get("variant", c["variant"]) == c["variant"]
            ]
            hits = [
                e
                for e in candidates
                if e["condition"] == c["condition"]
                or (
                    e.get("subject") == c["subject"]
                    and e.get("operator") == c["operator"]
                    and (
                        e.get("value") == c["value"]
                        or (c["operator"] == "present" and "value" not in e)
                    )
                )
            ]
            filled = {k for k, v in scene["handling"].items() if v.get("origin") == "explicit"}
            for e in hits:
                filled.update(e.get("handling", {}))
            missing = [k for k in HANDLING if k not in filled]
            sub = any(h.get("coverage") == "subset" for h in hits)
            conflict = any(
                len({e.get("handling", {}).get(k) for e in hits if k in e.get("handling", {})}) > 1
                for k in HANDLING
            )
            ambiguous = [e for e in candidates if not e.get("operator") and e not in hits]
            if conflict:
                status = "pending"
            elif hits:
                status = "partial" if missing or sub else "covered"
            elif ambiguous or not existing["complete"]:
                status = "pending"
            elif filled:
                status = "partial"
            else:
                status = "new_candidate"
            ids = [e["id"] for e in hits]
            matched.update(ids)
            reason = (
                "匹配 " + ",".join(ids)
                if hits
                else "仅有统一处理，未明确该触发条件"
                if filled
                else "未匹配到确定的已有分支"
            )
            if conflict:
                reason += "，同一条件的处理存在冲突"
            if sub:
                reason += "，仅覆盖部分触发条件"
            if missing:
                reason += "，需核对" + "、".join(labels[k] for k in missing)
            items.append(
                dict(
                    scenario_id=scene["id"],
                    cause_id=cid,
                    exception_ids=ids,
                    status=status,
                    method="rule",
                    missing=missing,
                    reason=reason,
                )
            )
            if ambiguous and not hits:
                evidence = [
                    sources[i]
                    for e in ambiguous
                    for i in e["source_ids"]
                    if i in sources and sources[i].get("quote")
                ]
                if evidence:
                    questions.append(
                        dict(
                            id=cid,
                            question="仅当条件覆盖且逐项处理已明确时选择 covered。条件只覆盖一部分或处理缺项选 partial。无关或不确定选 unknown。",
                            cause=c,
                            handling=scene["handling"],
                            exceptions=ambiguous,
                            evidence=evidence,
                            choices=[
                                dict(exception_id=e["id"], status=st)
                                for e in ambiguous
                                for st in ("covered", "partial")
                                if st == "partial"
                                or (
                                    e.get("coverage") != "subset"
                                    and set(HANDLING) <= filled.union(e.get("handling", {}))
                                )
                            ],
                        )
                    )
    decisions = review("07-原文覆盖复核", questions, llm)
    for item in items:
        if item["cause_id"] in decisions:
            d, call = decisions[item["cause_id"]]
            matched.add(d["exception_id"])
            item.update(
                method="ecnu-max",
                model_call_id=call,
                exception_ids=[d["exception_id"]],
                status=d["status"],
                reason="原文条件与处理经语义复核",
            )
            selected = next(e for e in exceptions if e["id"] == d["exception_id"])
            item["missing"] = [k for k in item["missing"] if k not in selected.get("handling", {})]
    return dict(
        version=VERSION,
        kind="diff",
        project_id=g["project_id"],
        case_id=g["case_id"],
        run_id=run_id,
        generated_sha256=sha256(gen_bytes or stable(g)).hexdigest(),
        existing_sha256=sha256(ex_bytes or stable(existing)).hexdigest(),
        items=items,
        unmatched_exception_ids=[e["id"] for e in exceptions if e["id"] not in matched],
        pending=[
            dict(id="P-" + x["cause_id"], reason=x["reason"])
            for x in items
            if x["status"] == "pending"
        ],
        summary=dict(
            total_g_scenarios=len(g["scenarios"]),
            total_g_causes=len(items),
            total_existing_e=len(exceptions),
            matched_existing_e=len(matched),
            **{
                k: sum(x["status"] == k for x in items)
                for k in ("covered", "partial", "new_candidate", "pending")
            },
        ),
    )


def stable(doc):
    from .stages import canonical_json_bytes

    return canonical_json_bytes(doc)
