from collections import Counter, defaultdict

from scene_completion.common.io import digest

from .storage import ensure

LEGACY = "scenario-content-v1"
VERSION = "scenario-content-v2"
FIELDS = """case_id step_id group concern template_id rule_id operation targets related role reason validation_source checks event_id mount_step_id slot branch action response_source source_id response prefix""".split()


def content(r):
    v = {k: r[k] for k in FIELDS if k in r}
    for k in ("targets", "related"):
        if isinstance(v.get(k), list):
            v[k] = sorted(set(v[k]))
    if isinstance(v.get("checks"), dict):
        v["checks"] = {k: sorted(set(x)) for k, x in v["checks"].items()}
    for key in ("case_name", "steps", "trigger", "outcomes"):
        if key in r:
            v[key] = r[key]
    return v


def comparable(s, r):
    if "steps" in r:
        return r
    from .ssd import builder

    try:
        paths = builder(s, r["case_id"])
        if paths.name and paths.actors:
            return r | paths.expand(r)
    except (ValueError, KeyError, IndexError):
        pass
    return None


def signature(s, r):
    expanded = comparable(s, r)
    return content_digest(expanded) if expanded else None


def content_digest(r):
    return digest(content(r))


def changes(a, b, p=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(a.keys() | b.keys()):
            key = p + "/" + k
            if k not in a or k not in b:
                yield dict(
                    path=key,
                    before=a.get(k),
                    after=b.get(k),
                    missing="before" if k not in a else "after",
                )
            else:
                yield from changes(a[k], b[k], key)
    elif a != b:
        yield dict(path=p, before=a, after=b)


def metadata(s):
    return dict(
        project_id=s.project,
        run_id=s.id,
        ref=s.ref,
        scope=s.scope,
        complete=s.output and s.output["complete"],
        **{k: s.manifest[k] for k in ("input_revision", "template_revision")},
    )


def explain(a, b, r):
    cid = r["case_id"]
    step = r["step_id"]

    def rows(s, i):
        return [v for v in s.rows(cid, i) if v["step_id"] == step]

    related = rows(b, 3)
    exact = [
        x
        for x in related
        if x["status"] == "skipped"
        and all(x.get(k) == r.get(k) for k in ("group", "concern", "template_id", "rule_id"))
    ]

    def clean(s):
        return [
            [
                {
                    k: v
                    for k, v in x.items()
                    if k not in ("input_revision", "template_revision", "run_id")
                }
                for x in rows(s, i)
            ]
            for i in (1, 2)
        ]

    out = dict(
        skipped=exact,
        decisions=related,
        input_changes=list(changes(clean(a), clean(b))),
        step_missing=not rows(b, 1),
        version_changed=a.manifest["input_revision"] != b.manifest["input_revision"],
    )
    from .trace import evidence

    out["source_changes"] = {}
    for ref in {v for row in rows(a, 2) + rows(b, 2) for v in row["sources"]}:
        old, new = evidence(a, cid, ref), evidence(b, cid, ref)
        if "value" in old and "value" in new and old["value"] != new["value"]:
            out["source_changes"][ref] = [old["value"], new["value"]]
        elif "error" in old or "error" in new:
            out["source_unavailable"] = True
    return out


def compare(a, b):
    ensure(a.project == b.project, "禁止跨项目比较")

    def available(s):
        return {cid for cid in s.cases if 7 in s.stages[cid]}

    whole = all(s.output and s.output["complete"] for s in (a, b))
    allcases = set(a.cases) | set(b.cases)
    cases = allcases if whole else available(a) & available(b)
    filters = {}
    for k, col in [
        ("interaction", "step_id"),
        ("concern", "concern"),
        ("template", "template_id"),
        ("rule", "rule_id"),
    ]:
        opts = {s.scope[k] for s in (a, b) if s.scope[k]}
        ensure(len(opts) < 2, "没有共同筛选范围", 409)
        if opts:
            filters[col] = opts.pop()
    ensure(cases or whole, "没有共同完整的 07 用例", 409)

    def selected(s):
        return {
            i: r
            for i, r in s.by_id.items()
            if r["case_id"] in cases and all(r.get(k) == v for k, v in filters.items())
        }

    old, new = selected(a), selected(b)
    stats = defaultdict(Counter)
    items = []
    counts = Counter(dict.fromkeys(["added", "removed", "modified", "unchanged"], 0))
    for sid in dict.fromkeys([*new, *old]):
        x, y = old.get(sid), new.get(sid)
        delta = []
        if x and y:
            left, right = comparable(a, x), comparable(b, y)
            delta = list(changes(content(left or x), content(right or y)))
            if not left or not right:
                delta.append(
                    dict(
                        path="/source_status",
                        before="complete" if left else "unavailable",
                        after="complete" if right else "unavailable",
                        reason="历史路径不可确认",
                    )
                )
        kind = "added" if not x else "removed" if not y else "modified" if delta else "unchanged"
        counts[kind] += 1
        for key, v in [("before", x), ("after", y)]:
            if v:
                counter = stats[v["group"], v["concern"]]
                counter[key] += 1
                if kind == "modified" and (x["group"], x["concern"]) != (y["group"], y["concern"]):
                    counter["transfer_in" if key == "after" else "transfer_out"] += 1
                if kind == "modified" and (
                    key == "after" or (x["group"], x["concern"]) != (y["group"], y["concern"])
                ):
                    counter[kind] += 1
        items.append(
            dict(
                scenario_id=sid,
                kind=kind,
                before=x,
                after=y,
                changes=delta,
                clues=explain(a, b, x) if not y else None,
            )
        )
    return dict(
        base=metadata(a),
        current=metadata(b),
        cases=sorted(cases),
        excluded=sorted(allcases - cases),
        filters=filters,
        summary=counts,
        by_concern=[
            dict(
                group=g,
                concern=c,
                before=v["before"],
                after=v["after"],
                delta=v["after"] - v["before"],
                modified=v["modified"],
                transfer_in=v["transfer_in"],
                transfer_out=v["transfer_out"],
            )
            for (g, c), v in stats.items()
        ],
        items=items,
    )
