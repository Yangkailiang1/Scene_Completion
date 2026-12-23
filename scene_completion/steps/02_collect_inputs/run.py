"""02 Collect relevant source locations; leave eligibility to step 03."""


def input_sources(step, p):
    """Use only fields carried by this request. Keep field-level provenance."""
    from scene_completion.concerns import targets

    allowed = set(step["input_fields"]) if "input_fields" in step else None
    for i, api in enumerate(p["interfaces"]):
        if api["id"] != step.get("interface_id"):
            continue
        selected = [
            f"project.json#/interfaces/{i}/request_fields/{j}"
            for j, f in enumerate(api["request_fields"])
            if allowed is None or f["path"] in allowed
        ]
        if selected:
            return selected
        break
    # Entity fallback is limited to explicit operation targets, not inferred form paths.
    explicit = {t for ts in targets(step).values() for t in ts}
    return [
        f"project.json#/data_model/entities/{i}/field_constraints/{j}"
        for i, ent in enumerate(p["data_model"]["entities"])
        for j, f in enumerate(ent.get("field_constraints", []))
        if ent["id"] in explicit or ent["id"] + "." + f["path"] in explicit
    ]


def execute(ctx, prev):
    from scene_completion.common.io import digest
    from scene_completion.concerns import ROUTES, targets

    p = ctx.project.raw
    root = f"cases/{ctx.id}.json#/"
    for step in prev[1]:
        a, b = ctx.project.direction(step)
        human = (a, b) == ("human", "system")
        if not human and not (a in ("llm", "external") and b == "system"):
            continue
        refs = [root + "steps/" + str(step["ordinal"] - 1)]
        refs += [
            "project.json#/actors/" + str(i)
            for i, x in enumerate(p["actors"])
            if x["id"] in (step["sender"], step["receiver"])
        ]
        names = {ent for op, ent in targets(step)}
        fields = [
            "project.json#/data_model/entities/" + str(i)
            for i, e in enumerate(p["data_model"]["entities"])
            if e["id"] in names
        ]

        def events(kind, event_ids=step["sr_event_ids"]):
            return [
                root + "sr_events/" + str(i)
                for i, e in enumerate(ctx.events.values())
                if e["id"] in event_ids and e["kind"] == kind
            ]

        groups = ["human", "data", "relations", "internal"] if human else ["external"]
        for group in groups:
            for concern in ROUTES[group]:
                if ctx.concern and concern != ctx.concern:
                    continue
                extra = []
                if group == "external":
                    extra = [root + "steps/" + str(ctx.order.index(step["request_id"]))]
                elif concern == "authentication":
                    extra = [
                        "project.json#/auth_exception_present",
                        "project.json#/case_order",
                    ] + events("authentication")
                elif concern == "vertical":
                    extra = [
                        "project.json#/permissions/" + str(i)
                        for i, r in enumerate(p.get("permissions", []))
                        if (r["operation"], r["entity"]) in targets(step)
                    ]
                    if not extra and "permissions" in p:
                        extra = ["project.json#/permissions"]
                elif concern == "horizontal":
                    extra = fields
                elif concern == "database":
                    extra = events("database")
                elif concern == "input":
                    extra = input_sources(step, p) + events("validation")
                elif concern in ("single_entity", "inter_entity"):
                    extra = [
                        "project.json#/constraints/" + str(i)
                        for i, r in enumerate(p["constraints"])
                        if r["scope"] == concern and r["targets"][0].split(".")[0] in names
                    ]
                buckets = [("base", extra)]
                if concern == "inter_entity":
                    # Include upstream edges and alternatives for auditing rejected paths.
                    ancestors = set(names)
                    edges = p["data_model"]["relations"]
                    while True:
                        old = len(ancestors)
                        ancestors.update(
                            e["source"]
                            for e in edges
                            if e["type"] == "contains" and e["target"] in ancestors
                        )
                        if len(ancestors) == old:
                            break
                    links = [
                        "project.json#/data_model/relations/" + str(i)
                        for i, e in enumerate(edges)
                        if e["source"] in names
                        or e["target"] in names
                        or (e["type"] == "contains" and e["target"] in ancestors)
                    ]
                    if links:
                        buckets.insert(0, ("edges", links))
                for source, more in buckets:
                    key = [ctx.id, step["step_id"], group, concern, source]
                    yield dict(
                        case_id=ctx.id,
                        step_id=step["step_id"],
                        input_id="i-" + digest(key),
                        group=group,
                        concern=concern,
                        sources=refs + more,
                        missing=[],
                    )


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from scene_completion.cli import main

    raise SystemExit(main(fixed_step=2))
