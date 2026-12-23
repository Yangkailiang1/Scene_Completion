"""01 关联主成功交互和 SR 切点。"""


def execute(ctx, prev):
    for pos, (key, r) in enumerate(ctx.steps.items(), 1):
        q = r.get("reply_to", key)
        yield dict(
            case_id=ctx.id,
            step_id=key,
            ordinal=pos,
            kind=r["kind"],
            sender=r["sender"],
            receiver=r["receiver"],
            request_id=q,
            response_id=ctx.replies[q],
            operations=r.get("operations", []),
            sr_event_ids=[eid for eid, e in ctx.events.items() if e["request_id"] == key],
            first_human_request=ctx.first == key,
            **{k: r[k] for k in ("interface_id", "input_fields") if k in r},
        )


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from scene_completion.cli import main

    raise SystemExit(main(fixed_step=1))
