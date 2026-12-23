"""04 Instantiate exceptions, collapse evidence paths and aggregate field checks."""


def enrich(ctx, d, r):
    from scene_completion.concerns.data import checks
    from scene_completion.templates.exceptions import input_reason

    t = d["template_id"]
    if t in ("auth_failed", "database_failure", "request_invalid"):
        events = [ctx.point(x) for x in d["evidence"] if "#/sr_events/" in x]
        if events:
            r["event_id"] = events[0]["id"]
    if t == "request_invalid":
        fields = []
        source = "generic"
        for ref in d["evidence"]:
            if "/request_fields/" in ref:
                fields.append(ctx.point(ref))
                source = "interface"
            elif "/field_constraints/" in ref:
                entity = ctx.point(ref.split("/field_constraints/")[0])
                f = ctx.point(ref)
                fields.append(dict(f, path=entity["id"] + "." + f["path"]))
                source = "entity"
        r["reason"] = input_reason(fields)
        r["validation_source"] = source
        if fields:
            r["checks"] = checks(fields)


def execute(ctx, prev):
    from scene_completion.common.io import candidate_id
    from scene_completion.templates.exceptions import reason

    candidates = {}
    for d in prev[3]:
        if d["status"] != "enabled":
            continue
        r = {
            k: d[k]
            for k in (
                "case_id",
                "step_id",
                "group",
                "concern",
                "template_id",
                "rule_id",
                "operation",
                "targets",
                "related",
                "role",
            )
            if k in d
        }
        enrich(ctx, d, r)
        key = candidate_id(ctx.project.raw["project_id"], r)
        obj = candidates.setdefault(key, dict(r, candidate_id=key, decision_ids=[]))
        obj["decision_ids"].append(d["decision_id"])
        if "targets" in r:
            obj["targets"] = list(dict.fromkeys(obj["targets"] + r["targets"]))
    for c in candidates.values():
        message = c.get("reason") or reason(ctx, c)
        yield dict(c, reason=message)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from scene_completion.cli import main

    raise SystemExit(main(fixed_step=4))
