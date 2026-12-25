from copy import deepcopy

import pytest

from scene_completion import engine
from scene_completion.common.io import FILES, ROOT, digest, read, validate, validator, write
from scene_completion.common.rr_path import FORMAT

MALL = ROOT / "datasets/mini-mall"
OLD = MALL / "baseline/20261225T045235-8a93b9e2"
NEW = {"scenario_format", "case_name", "trigger", "steps", "outcomes"}


def test_rr_paths(tmp_path):
    path = engine.run(MALL / "input", tmp_path)
    data = read(path / FILES[7])
    assert data["scenario_format"] == FORMAT
    rows = data["scenarios"]
    old = read(OLD / FILES[7])
    validate(7, old)
    assert [{k: v for k, v in r.items() if k not in NEW} for r in rows] == old["scenarios"]
    for r in rows:
        assert r["scenario_format"] == FORMAT
        steps = r["steps"]
        assert [s["rr_step_id"] for s in steps[:-1]] == r["prefix"]
        assert r["trigger"] == dict(condition=r["reason"], before_step_no=len(steps))
        assert steps[-1]["text"] == r["response"]
        assert steps[-1]["receiver"]["name"] == "商家"
        if r["template_id"] in ("confirm_action", "unsaved_exit"):
            assert len(steps) == 1 and len(r["outcomes"]) == 2
        if r["template_id"] == "empty_list":
            assert r["outcomes"] == [dict(result="empty_list")]
    mixed = [old["scenarios"][0], rows[1]]
    assert not validator(7).evolve(schema={"$ref": "#/$defs/shard"}).is_valid(mixed)
    with pytest.raises(ValueError):
        validate(7, dict(data, scenarios=mixed))
    with pytest.raises(ValueError):
        validate(7, dict(old, scenarios=rows))


def test_corrupt_path_even_with_valid_checkpoint(tmp_path):
    folder = MALL / "input"
    run = engine.run(folder, tmp_path, case="UC-003")
    shard = run / "cases/UC-003" / FILES[7]
    original = read(shard)
    for key, value in (("no", 10), ("receiver", dict(id="other", name="他人")), ("text", "操作成功")):
        rows = deepcopy(original)
        rows[0]["steps"][-1][key] = value
        write(shard, rows)
        cp = read(run / "checkpoint.json")
        cp["steps"]["UC-003"]["7"]["digest"] = digest(rows)
        write(run / "checkpoint.json", cp)
        with pytest.raises(ValueError, match="重算"):
            engine.verify(folder, run)


def test_ambiguous_feedback(tmp_path):
    src = ROOT / "examples/contract"
    p = read(src / "project.json")
    c = read(src / "cases/UC04.json")
    p["actors"].append(dict(id="model2", kind="llm", name="模型"))
    p["permissions"] = [
        dict(role=k, entity="Instance", operation="U", allowed=k == "operator")
        for k in ("operator", "guest")
    ]
    q, r = c["steps"]
    c["steps"] = [
        q,
        dict(q, id="other"),
        dict(id="ask", kind="request", text="调用", sender="sys", receiver="model2", operations=[]),
        dict(id="reply", kind="response", text="收到", reply_to="ask", sender="model2", receiver="sys"),
        dict(r, id="end", reply_to="other"),
        r,
    ]
    write(tmp_path / "project.json", dict(p, case_order=["UC04"]))
    write(tmp_path / "cases/UC04.json", c)
    rows = read(engine.run(tmp_path, tmp_path / "runs") / FILES[7])["scenarios"]
    ext = [x["steps"][-1] for x in rows if x["group"] == "external"]
    assert len(ext) == 2 and all(
        x["receiver"] is None and x["recipient_status"] == "unresolved" for x in ext
    )
    v = next(x for x in rows if x["template_id"] == "role_denied")
    assert all(step["acting_role"] == v["role"] for step in v["steps"])
