"""07 Build one RR alternative per candidate."""


def execute(ctx, prev):
    from scene_completion.common.io import META, index
    from scene_completion.common.rr_path import PathBuilder

    paths = PathBuilder(prev[1], ctx.case, ctx.project.actors.values(), ctx.project.entities.values())
    attachments = index(prev[5], "candidate_id")
    responses = index(prev[6], "candidate_id")
    for c in prev[4]:
        key = c["candidate_id"]
        row = c | attachments[key] | responses[key]
        cut = row["branch"]["after_step_id"]
        prefix = ctx.order[: ctx.order.index(cut) + 1] if cut else []
        scenario = dict(
            {k: v for k, v in row.items() if k not in META}, scenario_id="s-" + key[2:], prefix=prefix
        )
        yield scenario | paths.expand(scenario)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from scene_completion.cli import main

    raise SystemExit(main(fixed_step=7))
