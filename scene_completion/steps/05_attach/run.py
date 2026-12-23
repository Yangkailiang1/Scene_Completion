"""05 Anchor the alternative, without running a successful response first."""


def attach(ctx, s, c):
    t = c["template_id"]
    key = s["step_id"]
    mount = key
    branch = dict(fragment="alt", position="after", after_step_id=key)
    if "event_id" in c:
        event = ctx.events[c["event_id"]]
        branch.update(event_id=event["id"], after_step_id=event.get("after_step_id", key))
    if t == "auth_failed" or c["concern"] == "misuse":
        mount = s["response_id"]
        slot = "receiver"
        if t in ("confirm_action", "unsaved_exit"):
            i = s["ordinal"] - 1
            branch.update(position="before", after_step_id=ctx.order[i - 1] if i else None)
        else:
            branch["replaces"] = mount
    elif t == "timeout":
        slot = "sender"
        branch.update(position="replace", after_step_id=s["request_id"], replaces=key)
    elif t == "role_denied":
        slot = "sender"
    elif t == "database_failure":
        slot = "receiver"
    elif t in ("request_invalid", "llm_data"):
        slot = "data"
    else:
        slot = "data.entity"
    return dict(mount_step_id=mount, slot=slot, branch=branch)


def execute(ctx, prev):
    from scene_completion.common.io import index

    steps = index(prev[1], "step_id")
    for c in prev[4]:
        keys = {k: c[k] for k in ("case_id", "step_id", "candidate_id", "template_id")}
        yield dict(keys, **attach(ctx, steps[c["step_id"]], c))


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from scene_completion.cli import main

    raise SystemExit(main(fixed_step=5))
