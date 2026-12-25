"""Cross-file constraints that JSON Schema alone cannot enforce."""

from .io import META, candidate_id, index, require, validate
from .rr_path import FORMAT


def same(a, b, keys):
    for k in keys:
        require(a.get(k) == b.get(k), f"{k} 不一致 {a.get(k)} / {b.get(k)}")


def check(ctx, n, rows, prev, meta):
    if n == 7:
        validate(7, dict(meta, scenario_format=FORMAT, complete=False, scenarios=rows), ctx.id)
    for j, r in enumerate(rows, 1):
        if n != 7:
            validate(n, r, f"{ctx.id}/{n:02} 第 {j} 行")
            same(meta, r, META)
        require(r["case_id"] == ctx.id and r["step_id"] in ctx.steps, "步骤或用例不存在")
    if n == 1:
        require([r["step_id"] for r in rows] == ctx.order, "主路径不完整")
        for i, r in enumerate(rows, 1):
            k = r["step_id"]
            s = ctx.steps[k]
            same(r, s, ("sender", "receiver", "kind", "interface_id", "input_fields"))
            q = s.get("reply_to", k)
            expected = dict(
                ordinal=i,
                first_human_request=k == ctx.first,
                request_id=q,
                response_id=ctx.replies[q],
                operations=s.get("operations", []),
                sr_event_ids=[e for e, v in ctx.events.items() if v["request_id"] == k],
            )
            same(r, expected, expected)
    if n == 2:
        index(rows, "input_id")
        for r in rows:
            for ref in r["sources"]:
                ctx.point(ref)
    if n == 3:
        inp = index(prev[2], "input_id")
        index(rows, "decision_id")
        for r in rows:
            base = inp[r["input_id"]]
            same(r, base, ("step_id", "group", "concern"))
            require(set(r["evidence"]) <= set(base["sources"]), "判定证据不在取数结果中")
            if r["rule_id"].startswith("business."):
                require(
                    any(
                        "/constraints/" in x and ctx.point(x)["id"] == r["rule_id"].split(".")[1]
                        for x in r["evidence"]
                    ),
                    "规则引用不一致",
                )
    if n == 4:
        decisions = {d["decision_id"]: d for d in prev[3] if d["status"] == "enabled"}
        index(rows, "candidate_id")
        for r in rows:
            require(r["candidate_id"] == candidate_id(meta["project_id"], r), "候选 ID 错误")
            for did in r["decision_ids"]:
                d = decisions.pop(did)
                same(
                    r,
                    d,
                    (
                        "step_id",
                        "template_id",
                        "group",
                        "concern",
                        "rule_id",
                        "operation",
                        "role",
                        "related",
                    ),
                )
                if "event_id" in r:
                    eid = r["event_id"]
                    e = ctx.events[eid]
                    typ = {
                        "database_failure": "database",
                        "auth_failed": "authentication",
                        "request_invalid": "validation",
                    }[r["template_id"]]
                    require(
                        e["kind"] == typ
                        and e["request_id"] == r["step_id"]
                        and any(
                            "#/sr_events/" in x and ctx.point(x)["id"] == eid for x in d["evidence"]
                        ),
                        f"{eid} 事件不对应",
                    )
        require(not decisions, "启用记录没有进入候选")
    if n < 5:
        return
    cand = index(prev[4], "candidate_id")
    require(index(rows, "candidate_id").keys() == cand.keys(), "候选集合不一致")
    if n == 7:
        attachments = index(prev[5], "candidate_id")
        responses = index(prev[6], "candidate_id")
        index(rows, "scenario_id")
    for r in rows:
        k = r["candidate_id"]
        c = cand[k]
        q = r["step_id"]
        same(r, c, ("case_id", "step_id", "template_id"))
        t = c["template_id"]
        if n == 5:
            b = r["branch"]
            same(c, b, ["event_id"])
            mount = q
            cut = q
            if "event_id" in b:
                cut = ctx.events[b["event_id"]].get("after_step_id", q)
            if c["concern"] in ("authentication", "misuse"):
                mount = ctx.replies[q]
                require(
                    ctx.project.direction(ctx.steps[mount]) == ("system", "human"),
                    "应挂到系统返回人类的交互",
                )
            if b["position"] == "before":
                i = ctx.order.index(q)
                cut = ctx.order[i - 1] if i else None
            if t == "timeout":
                cut = ctx.steps[q]["reply_to"]
            require(
                r["mount_step_id"] == mount
                and b["after_step_id"] == cut
                and b.get("replaces", mount) == mount,
                "挂载步骤或切点错误",
            )
        elif n == 6:
            if r["response_source"] == "constraint":
                require(
                    c["rule_id"] == "business." + r["source_id"]
                    and r["response"] == ctx.project.rules[r["source_id"]]["response"],
                    "业务处理来源不一致",
                )
        else:
            for source in (c, attachments[k], responses[k]):
                same(r, source, set(source) - set(META))
            cut = r["branch"]["after_step_id"]
            require(
                r["prefix"] == (ctx.order[: ctx.order.index(cut) + 1] if cut else [])
                and r["branch"].get("replaces") not in r["prefix"],
                "alt 前缀错误",
            )
            steps = r["steps"]
            require(
                r["trigger"] == dict(condition=c["reason"], before_step_no=len(r["prefix"]) + 1)
                and [x["no"] for x in steps] == list(range(1, len(steps) + 1))
                and [x.get("rr_step_id") for x in steps[:-1]] == r["prefix"]
                and steps[-1]["kind"] == "handling"
                and steps[-1]["text"] == r["response"],
                "异常条件或步骤不一致",
            )
            require(r["scenario_id"] == "s-" + k[2:], "场景 ID 错误")
