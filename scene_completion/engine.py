"""Seven-stage runner. Snapshot directories are immutable after publication."""

from datetime import datetime, timezone
from importlib import import_module
from uuid import uuid4

from .common.checks import check
from .common.io import FILES, META, ROOT, digest, index, load_rows, read, require, validate, write
from .common.model import inspect
from .common.paths import children, io_path, walk
from .common.rr_path import FORMAT

PACKAGE = ROOT / "scene_completion"
STEPS = {n: next(children(PACKAGE / "steps", f"{n:02}_*")) for n in range(1, 8)}
RECOVERABLE = (ValueError, KeyError, IndexError, TypeError, OSError)


def blocking_decision(row, project):
    from .concerns.human import ISOLATED_OPS

    if row["status"] != "missing_input":
        return row["status"] == "error"
    targets = row.get("targets", [])
    return not (
        (row["group"], row["concern"], row["template_id"]) == ("human", "horizontal", "out_of_scope")
        and row.get("operation") in ISOLATED_OPS
        and len(targets) == 1
        and project.entities[targets[0]]["isolated"] == "unknown"
    )


def revisions():
    versions = {i: {} for i in STEPS}
    for directory in (PACKAGE, ROOT / "contracts"):
        for path in sorted(
            p
            for p in walk(directory)
            if p.name.endswith(".py" if directory == PACKAGE else ".schema.json")
        ):
            rel = path.relative_to(ROOT).as_posix()
            stage = 1
            if "/steps/" in rel:
                stage = int(path.parent.name[:2])
            elif "/templates/responses/" in rel:
                stage = 6
            elif "/templates/exceptions/" in rel:
                stage = 4
            elif "/concerns/" in rel:
                stage = 2
            elif directory != PACKAGE and path.name[:2].isdigit():
                stage = int(path.name[:2])
            versions[stage][rel] = io_path(path).read_text(encoding="utf-8")
    return [digest(versions[i]) for i in STEPS]


def shard_filters(scope):
    """Case selection controls scheduling, not the contents of a given shard."""
    return {k: scope[k] for k in ("concern", "interaction", "template", "rule")}


def snapshots(root, project_id, scope):
    paths = (d / "manifest.json" for d in children(root) if io_path(d / "manifest.json").is_file())
    for path in sorted(paths, key=lambda p: io_path(p).stat().st_mtime_ns, reverse=True):
        try:
            m = read(path)
            validate("manifest", m)
            info = read(path.parent / "checkpoint.json")
            if (
                m["project_id"] != project_id
                or shard_filters(info["scope"]) != shard_filters(scope)
                or path.parent.name != m["run_id"]
            ):
                continue
            selected = info["scope"]["case"]
            if scope["case"] is not None and selected not in (None, scope["case"]):
                continue
            steps = info["steps"]
            if selected is not None:
                steps = {selected: steps[selected]} if selected in steps else {}
            yield path.parent, index(m["cases"], "case_id"), steps
        except RECOVERABLE:
            continue


def reusable(old, ctx, meta, keys, limit):
    # Prefer the newest snapshot of sufficient depth. Never join two prefixes.
    best_parent, best = None, {}
    cid = ctx.id
    for path, records, info in old:
        if cid not in records or cid not in info:
            continue
        depth = min(records[cid]["last_completed_step"], limit)
        if depth <= len(best):
            continue
        result = {}
        for i in range(1, depth + 1):
            try:
                stamp = info[cid][str(i)]
                require(stamp["key"] == keys[i], "输入已改变")
                rows = load_rows(path / "cases" / cid / FILES[i])
                require(digest(rows) == stamp["digest"], "分片损坏")
                if i < 7:
                    rows = [r | meta for r in rows]
                check(ctx, i, rows, result, meta)
                result[i] = rows
            except RECOVERABLE:
                break
        if len(result) > len(best):
            best_parent, best = path.name, result
            if len(best) == limit:
                break
    return best_parent, best


def generate(ctx, i, prev, meta, filters):
    module = import_module("scene_completion.steps." + STEPS[i].name + ".run")
    rows = list(module.execute(ctx, prev))
    if i == 2 and filters["interaction"]:
        rows = [r for r in rows if r["step_id"] == filters["interaction"]]
    if i == 3:
        for k, col in [("template", "template_id"), ("rule", "rule_id")]:
            if filters[k]:
                rows = [r for r in rows if r[col] == filters[k]]
    if i < 7:
        rows = [meta | r for r in rows]
    check(ctx, i, rows, prev, meta)
    return rows


def run(
    folder,
    runs,
    *,
    case=None,
    concern=None,
    interaction=None,
    template=None,
    rule=None,
    step=None,
    from_step=None,
    until=7,
    fresh=False,
):
    project, contexts, errors, revs = inspect(folder)
    require(case is None or case in project.order, "未找到指定用例")
    require(
        not interaction or (case in contexts and interaction in contexts[case].steps),
        "--interaction 需配合有效 --case 和步骤 ID",
    )
    require(not step or not from_step, "--step 与 --from-step 不能同时使用")
    require(not from_step or from_step <= until, "起止步骤错误")
    require(not (fresh and step and step > 1), "单独运行 02–07 需要已有上游快照，不能搭配 --fresh")
    require(not (step and until != 7), "--step 与 --until 不能同时使用")
    scope = dict(case=case, concern=concern, interaction=interaction, template=template, rule=rule)
    partial = any(scope.values())
    old = [] if fresh else list(snapshots(runs, project.raw["project_id"], scope))
    versions = revisions()
    shared = digest(project.raw)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:8]
    dest = runs / run_id
    meta = dict(
        version="1.0",
        project_id=project.raw["project_id"],
        run_id=run_id,
        input_revision=digest([shared, revs, errors]),
        template_revision=digest(versions),
    )
    records = {cid: dict(case_id=cid, state="pending", last_completed_step=0) for cid in project.order}
    manifest = dict(meta, project_revision=shared, cases=list(records.values()))
    info = dict(scope=scope, steps={}, stage_revisions=versions, requested_until=step or until)

    def checkpoint():
        validate("manifest", manifest)
        write(dest / "checkpoint.json", info)
        write(dest / "manifest.json", manifest)

    checkpoint()
    all_scenarios = []
    clean = True
    for cid, rec in records.items():
        if case is not None and case != cid:
            continue
        if cid in errors:
            rec.update(state="failed", error=errors[cid])
            checkpoint()
            continue
        if cid not in contexts:
            continue
        ctx = contexts[cid]
        ctx.concern = concern
        rec.update(state="running", case_revision=revs[cid])
        stamps = info["steps"][cid] = {}
        keys = {
            i: digest([shared, revs[cid], ctx.first, versions[:i], shard_filters(scope)]) for i in STEPS
        }
        upto = step or until
        reuse_limit = (step or from_step or (upto + 1)) - 1
        parent, cached = reusable(old, ctx, meta, keys, min(upto, reuse_limit))
        if cached:
            rec["reused_from"] = parent
        prev = {}
        for i in range(1, upto + 1):
            try:
                if i in cached:
                    rows = cached[i]
                else:
                    if step and i < step:
                        raise ValueError(f"上游 {i:02} 无有效快照，请先运行至 {step - 1:02}")
                    rows = generate(ctx, i, prev, meta, scope)
                write(dest / "cases" / cid / FILES[i], rows)
                prev[i] = rows
                stamps[str(i)] = dict(key=keys[i], digest=digest(rows), reused=i in cached)
                rec.update(last_completed_step=i, state="done" if i == 7 else "running")
                if i == 3 and any(blocking_decision(r, project) for r in rows):
                    clean = False
                if i == 7:
                    all_scenarios.extend(rows)
            except Exception as e:
                rec.update(state="failed", error=f"{cid}/{i:02} {type(e).__name__}: {e}")
                checkpoint()
                break
            checkpoint()
    checkpoint()
    if (step or until) == 7:
        complete = clean and not partial and all(r["state"] == "done" for r in records.values())
        output = dict(meta, scenario_format=FORMAT, complete=complete, scenarios=all_scenarios)
        validate(7, output)
        index(all_scenarios, "scenario_id")
        expected = (
            sum(bool(ctx.first) for ctx in contexts.values())
            if not project.raw["auth_exception_present"]
            else 0
        )
        actual = sum(r["template_id"] == "auth_failed" for r in all_scenarios)
        require(actual <= 1 and (not complete or actual == expected), "全局身份认证数目不符")
        write(dest / FILES[7], output)
    return dest


def verify(folder, dest):
    """Verify a saved run against exactly the same inputs and implementation."""
    project, contexts, errors, revs = inspect(folder)
    m = read(dest / "manifest.json")
    validate("manifest", m)
    info = read(dest / "checkpoint.json")
    meta = {k: m[k] for k in META}
    require(
        m["run_id"] == dest.name and m["project_id"] == project.raw["project_id"], "项目或运行 ID 不符"
    )
    require(
        m["input_revision"] == digest([digest(project.raw), revs, errors])
        and m["template_revision"] == digest(revisions()),
        "输入或代码版本已变动，请重跑",
    )
    require([r["case_id"] for r in m["cases"]] == project.order, "清单顺序不符")
    require(
        m["project_revision"] == digest(project.raw) and info["stage_revisions"] == revisions(),
        "运行清单版本不符",
    )
    output = []
    clean = not any(info["scope"].values())
    selected = info["scope"]["case"]
    require(selected is None or selected in project.order, "未知用例范围")
    for rec in m["cases"]:
        cid = rec["case_id"]
        if selected not in (None, cid):
            require(
                rec == dict(case_id=cid, state="pending", last_completed_step=0)
                and cid not in info["steps"],
                f"{cid} 未选中用例状态或分片有误",
            )
            continue
        if rec["state"] != "done":
            clean = False
        if cid in contexts:
            require(rec.get("case_revision") == revs[cid], f"{cid} 用例版本不符")
            require(rec["last_completed_step"] == info["requested_until"], f"{cid} 分片不完整")
        else:
            require(rec["state"] in ("pending", "failed"), f"{cid} 用例状态错误")
        if not rec["last_completed_step"]:
            continue
        ctx = contexts[cid]
        ctx.concern = info["scope"]["concern"]
        prev = {}
        for i in range(1, rec["last_completed_step"] + 1):
            rows = load_rows(dest / "cases" / cid / FILES[i])
            require(digest(rows) == info["steps"][cid][str(i)]["digest"], f"{cid}/{i:02} 分片内容已变化")
            require(rows == generate(ctx, i, prev, meta, info["scope"]), f"{cid}/{i:02} 与重算结果不同")
            prev[i] = rows
            if i == 3 and any(blocking_decision(r, project) for r in rows):
                clean = False
        output.extend(prev.get(7, []))
    if info["requested_until"] == 7:
        data = read(dest / FILES[7])
        validate(7, data)
        index(data["scenarios"], "scenario_id")
        require(
            data == dict(meta, scenario_format=FORMAT, complete=clean, scenarios=output),
            "07 汇总与用例分片不一致",
        )
    require(
        not any(selected in (None, cid) for cid in errors)
        and all(r["state"] != "failed" for r in m["cases"]),
        "存在失败用例",
    )
    return len(output)
