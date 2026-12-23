"""06 Resolve the action and its original business rule or response template."""


def execute(ctx, prev):
    from scene_completion.common.io import index
    from scene_completion.templates.responses import resolve

    candidates = index(prev[4], "candidate_id")
    for a in prev[5]:
        keys = {k: a[k] for k in ("case_id", "step_id", "candidate_id", "template_id")}
        yield dict(keys, **resolve(ctx, candidates[a["candidate_id"]]))


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from scene_completion.cli import main

    raise SystemExit(main(fixed_step=6))
