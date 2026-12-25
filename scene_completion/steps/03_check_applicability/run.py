"""03 Apply the eligibility rules to the structural facts collected in 02."""


def evaluate(ctx, step, row):
    from scene_completion.concerns import targets
    from scene_completion.concerns.data import OBJECT_OPS
    from scene_completion.concerns.human import ISOLATED_OPS, MISUSE
    from scene_completion.concerns.relations import PARENT_OPS, ancestry

    g, c = row["group"], row["concern"]
    refs = row["sources"]

    def select(prefix):
        return [(ref, ctx.point(ref)) for ref in refs if prefix in ref]

    def decision(t, ok, explain, *, rule=None, evidence=refs, **subject):
        return dict(
            template_id=t,
            rule_id=rule or "builtin." + t,
            status="enabled" if ok else "skipped",
            explanation=explain,
            evidence=list(evidence),
            **subject,
        )

    if g == "external":
        llm = ctx.project.direction(step)[0] == "llm"
        if c == "unavailable":
            yield decision("timeout", True, "外部调用有预期返回位置")
        else:
            yield decision(
                "llm_data", llm, "收到外部 LLM 响应" if llm else "普通外部系统不启用 LLM 校验"
            )
        return
    if c == "authentication":
        known = ctx.project.raw["auth_exception_present"]
        ok = not known and step["first_human_request"]
        why = (
            "原文已有认证失败异常"
            if known
            else ("项目首个人类请求" if ok else "非已确定的全局首个人类请求")
        )
        yield decision("auth_failed", ok, why)
        return
    if c == "input":
        yield decision("request_invalid", True, "按人类请求聚合全部输入校验原因")
        return
    if c == "database":
        db = select("#/sr_events/")
        for ref, e in db:
            yield decision("database_failure", True, "SR 数据库操作 " + e["id"], evidence=[refs[0], ref])
        if not db:
            yield decision("database_failure", False, "未关联 SR 数据库操作")
        return
    pairs = targets(step)
    bind = {n for op, n in pairs if op == "Bind"}
    edges = select("#/data_model/relations/")
    if c == "vertical" and not pairs:
        yield decision("role_denied", False, "无操作目标")
    for (op, ent), ts in pairs.items():
        target = dict(operation=op, targets=[ent])
        if c == "vertical":
            permissions = [
                r for ref, r in select("#/permissions/") if r["operation"] == op and r["entity"] == ent
            ]
            if {r["allowed"] for r in permissions} != {True, False}:
                yield decision("role_denied", False, "缺少明确的角色允许与拒绝对照", **target)
            else:
                for r in permissions:
                    if not r["allowed"]:
                        yield decision(
                            "role_denied",
                            True,
                            "矩阵明确拒绝角色 " + r["role"],
                            role=r["role"],
                            **target,
                        )
        elif c == "horizontal":
            isolated = ctx.project.entities[ent]["isolated"]
            if op not in ISOLATED_OPS:
                yield decision("out_of_scope", False, "操作不在水平越权白名单", **target)
            elif isolated == "unknown":
                unknown = decision("out_of_scope", False, "缺少用户归属隔离依据", **target)
                yield unknown | {"status": "missing_input"}
            else:
                yield decision(
                    "out_of_scope",
                    isolated is True,
                    "隔离实体且命中白名单" if isolated else "共享实体",
                    **target,
                )
        elif c in ("misuse", "target_object"):
            for t, ops in (MISUSE if c == "misuse" else OBJECT_OPS).items():
                yield decision(t, op in ops, op + (" 命中 " if op in ops else " 不适用 ") + t, **target)
        elif edges:
            for parent, chain in ancestry(edges, ent):
                yield decision(
                    "contains",
                    op in PARENT_OPS,
                    "检查父依赖" if op in PARENT_OPS else "该操作不向上查父依赖",
                    rule="builtin.parent_missing",
                    related=[parent],
                    evidence=[refs[0], *chain],
                    **target,
                )
            for ref, e in edges:
                a, b = e["source"], e["target"]
                kw = dict(evidence=[refs[0], ref], **target)
                if e["type"] == "contains" and a == ent:
                    yield decision(
                        "contains",
                        op == "D",
                        "删除后查子项残留" if op == "D" else "非删除操作",
                        rule="builtin.cascade",
                        related=[b],
                        **kw,
                    )
                if e["type"] == "binds":
                    if a == ent and op == "Bind":
                        ok = b in bind
                        yield decision(
                            "binds",
                            ok,
                            "绑定端点已匹配" if ok else "未选择此绑定目标",
                            rule="builtin.bind_missing",
                            related=[b],
                            **kw,
                        )
                    if b == ent and op == "D":
                        yield decision(
                            "binds",
                            True,
                            "删除被绑定对象时检查残留绑定",
                            rule="builtin.unbind",
                            related=[a],
                            **kw,
                        )
        elif c in ("single_entity", "inter_entity"):
            for ref, r in select("#/constraints/"):
                if r["targets"][0].split(".")[0] != ent:
                    continue
                hits = [t for t in r["targets"] if t == ent or t in ts or (op == "C" and ent in ts)]
                related = r.get("related_entities", [])
                matched = op in r["operations"] and bool(hits)
                if op == "Bind" and related:
                    matched = matched and set(related) <= bind - {ent}
                yield decision(
                    r["type"],
                    matched,
                    "操作和目标匹配业务规则" if matched else "操作、目标属性或绑定端点不匹配",
                    rule="business." + r["id"],
                    operation=op,
                    targets=hits or ts,
                    evidence=[refs[0], ref],
                    **({"related": related} if related else {}),
                )


def execute(ctx, prev):
    from scene_completion.common.io import digest, index

    steps = index(prev[1], "step_id")
    for row in prev[2]:
        for d in evaluate(ctx, steps[row["step_id"]], row):
            base = {k: row[k] for k in ("case_id", "step_id", "input_id", "group", "concern")}
            if row["missing"]:
                d.update(status="missing_input", explanation="缺少 " + ",".join(row["missing"]))
            yield dict(base, decision_id="d-" + digest([row["input_id"], d]), **d)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from scene_completion.cli import main

    raise SystemExit(main(fixed_step=3))
