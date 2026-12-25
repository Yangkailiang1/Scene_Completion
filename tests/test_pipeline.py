from shutil import copytree

import pytest
from jsonschema import Draft202012Validator

from scene_completion import engine
from scene_completion.common.io import FILES, ROOT, read, write
from scene_completion.common.model import inspect

EX = ROOT / "examples/contract"
MALL = ROOT / "datasets/mini-mall/input"


def dataset(tmp, src=EX):
    folder = tmp / "input"
    write(folder / "project.json", read(src / "project.json"))
    copytree(src / "cases", folder / "cases")
    return folder


def result(path):
    return read(path / FILES[7])["scenarios"]


def summary(path):
    return [(r["case_id"], r["rule_id"]) for r in result(path)]


def standard(tmp):
    folder = dataset(tmp)
    return folder, read(folder / "project.json")


def save_case(folder, c):
    write(folder / "cases" / (c["id"] + ".json"), c)


def execute(tmp, project, c):
    folder = tmp / "input"
    project.update(case_order=[c["id"]])
    write(folder / "project.json", project)
    save_case(folder, c)
    path = engine.run(folder, tmp / "runs")
    assert read(path / FILES[7])["complete"], read(path / "manifest.json")
    return result(path)


def single(tmp):
    p = read(EX / "project.json")
    c = read(EX / "cases/UC04.json")
    return p, c


def tags(rows):
    return [r["template_id"] for r in rows]


def select(rows, t):
    return next(r for r in rows if r["template_id"] == t)


def test_schemas():
    for f in (ROOT / "contracts").glob("*.schema.json"):
        Draft202012Validator.check_schema(read(f))


def test_examples_and_trace(tmp_path):
    path = engine.run(EX, tmp_path)
    assert engine.verify(EX, path) == 17
    expected = result(EX)
    assert sorted(r["scenario_id"] for r in result(path)) == sorted(r["scenario_id"] for r in expected)
    r = select(result(path), "no_change")
    assert (r["step_id"], r["mount_step_id"], r["slot"], r["prefix"], r["branch"]["replaces"]) == (
        "s1",
        "s2",
        "receiver",
        ["s1"],
        "s2",
    )
    assert select(result(path), "unsaved_exit")["prefix"] == []
    assert [r["validation_source"] for r in result(path) if r["template_id"] == "request_invalid"] == [
        "interface",
        "generic",
        "generic",
        "generic",
        "entity",
    ]
    assert ("UC11", "builtin.parent_missing") not in summary(path)
    assert ("UC11", "builtin.cascade") in summary(path)
    assert select(result(path), "binds")["related"] == ["Ad"]
    assert select(result(path), "mutex")["response_source"] == "constraint"


def test_mall(tmp_path):
    path = engine.run(MALL, tmp_path)
    assert engine.verify(MALL, path) == 33
    all_rows = result(path)
    cases = [[r for r in all_rows if r["case_id"] == f"UC-00{i}"] for i in range(1, 6)]
    assert list(map(len, cases)) == [5, 3, 11, 7, 7]
    for rows in cases:
        ts = tags(rows)
        assert ts.count("request_invalid") == ts.count("database_failure") == 1
        assert not {"role_denied", "auth_failed", "timeout"} & set(ts)
        assert select(rows, "request_invalid")["validation_source"] == "interface"
        assert select(rows, "database_failure")["event_id"] == "A_S4-database"
    assert [r["case_id"] for r in all_rows if r["rule_id"] == "business.version_check"] == [
        "UC-003",
        "UC-004",
        "UC-005",
    ]
    assert "empty_list" in tags(cases[1]) and "out_of_scope" not in tags(cases[1])
    assert {"out_of_scope", "no_change", "unsaved_exit", "state", "not_found"} <= set(tags(cases[2]))
    assert "confirm_action" in tags(cases[3]) and "no_change" not in tags(cases[3])
    assert {"confirm_action", "state"} <= set(tags(cases[4]))
    assert not {"out_of_scope", "not_found", "contains"} & set(tags(cases[4]))


@pytest.mark.parametrize(
    "operation,horizontal",
    [
        ("U", True),
        ("D", True),
        ("R.R_detail", True),
        ("R.R_list", False),
        ("Publish", False),
        ("C", False),
        ("HighRisk", False),
        ("Offline", False),
        ("Unbind", False),
    ],
)
def test_permissions(tmp_path, operation, horizontal):
    p, c = single(tmp_path)
    p["data_model"]["entities"][0]["isolated"] = True
    c["steps"][0]["operations"] = [dict(operation=operation, target="Instance")]
    p["permissions"] = [
        dict(role=x, entity="Instance", operation=operation, allowed=x == "operator")
        for x in ("operator", "guest", "viewer")
    ]
    rows = execute(tmp_path, p, c)
    assert ("out_of_scope" in tags(rows)) == horizontal
    assert {r["role"] for r in rows if r["template_id"] == "role_denied"} == {"guest", "viewer"}
    assert ("confirm_action" in tags(rows)) == (
        operation in {"HighRisk", "Publish", "Offline", "Unbind", "D"}
    )


def test_external_alt_and_sr_cut(tmp_path):
    p, c = single(tmp_path)
    for kind in ("llm", "external"):
        p["actors"].append(dict(id=kind, name=kind, kind=kind))
    c["steps"][1:1] = [
        dict(id="a", kind="request", sender="sys", receiver="llm", operations=[], text="补全文本"),
        dict(id="b", kind="response", sender="llm", receiver="sys", text="结果", reply_to="a"),
        dict(id="d", kind="request", sender="sys", receiver="external", operations=[], text="同步"),
        dict(id="e", kind="response", sender="external", receiver="sys", text="完成", reply_to="d"),
    ]
    for i, kind in enumerate(["authentication", "database", "database", "validation"]):
        c["sr_events"].append(
            dict(id=f"e{i}", request_id="s1", kind=kind, text="内部处理", after_step_id="b")
        )
    rows = execute(tmp_path, p, c)
    assert [r["prefix"] for r in rows if r["template_id"] == "timeout"] == [
        ["s1", "a"],
        ["s1", "a", "b", "d"],
    ]
    assert tags(rows).count("llm_data") == 1
    llm = select(rows, "llm_data")["steps"]
    assert llm[-2]["text"] == "收到外部模型返回的数据" and llm[-2]["text_source"] == "template"
    assert llm[-1]["receiver"]["id"] == "user"
    assert select(rows, "timeout")["steps"][-1]["receiver"]["id"] == "user"
    assert [s.get("rr_step_id") for s in select(rows, "timeout")["steps"]] == ["s1", "a", None]
    assert select(rows, "llm_data")["prefix"] == ["s1", "a", "b"]
    assert select(rows, "auth_failed")["prefix"] == ["s1", "a", "b"]
    assert tags(rows).count("database_failure") == 2
    assert (
        tags(rows).count("request_invalid") == 1 and select(rows, "request_invalid")["event_id"] == "V1"
    )


def test_shared_ancestor_multitarget(tmp_path):
    p, c = single(tmp_path)
    p.pop("permissions")
    c.pop("sr_events")
    c["steps"][0].pop("interface_id")
    p["data_model"]["relations"] += [
        dict(id="IA", type="contains", source="Instance", target="Ad"),
        dict(id="AP", type="contains", source="Ad", target="Policy"),
    ]
    c["steps"][0]["operations"] = [
        dict(operation="C", target="Policy"),
        dict(operation="D", target="Ad"),
    ]
    p["constraints"].append(
        dict(
            id="B0",
            scope="inter_entity",
            type="related_attribute",
            operations=["C"],
            targets=["Policy"],
            related_entities=["Memory"],
            exception="所属库未启用",
        )
    )
    rows = execute(tmp_path, p, c)
    parents = [r for r in rows if r["rule_id"] == "builtin.parent_missing"]
    assert len(parents) == 3 and all(r["targets"] == ["Policy"] for r in parents)
    assert len(next(r for r in parents if r["related"] == ["Instance"])["decision_ids"]) == 2
    assert tags(rows).count("request_invalid") == 1
    assert select(rows, "related_attribute")["targets"] == ["Policy"]
    assert any(r["rule_id"] == "builtin.unbind" and r["related"] == ["Slot"] for r in rows)
    assert not {"database_failure", "role_denied"} & set(tags(rows))


def test_input_priority(tmp_path):
    p, c = single(tmp_path)
    p["data_model"]["entities"][0]["field_constraints"] = [dict(path="name", max_length=15)]
    rows = execute(tmp_path, p, c)
    x = select(rows, "request_invalid")
    assert x["validation_source"] == "interface" and "Instance.name" not in str(x["checks"])
    c["steps"][0].pop("interface_id")
    assert select(execute(tmp_path, p, c), "request_invalid")["checks"] == dict(length=["Instance.name"])
    c["steps"][0]["operations"] = c["steps"][0]["operations"][1:]
    generic = select(execute(tmp_path, p, c), "request_invalid")
    assert (
        "checks" not in generic
        and generic["reason"] == "输入数据校验失败"
        and generic["candidate_id"] == x["candidate_id"]
    )


@pytest.mark.parametrize("bad", ["api", "response", "event", "query", "attribute", "bind"])
def test_bad_case(tmp_path, bad):
    f = dataset(tmp_path)
    c = read(f / "cases/UC04.json")
    q, a = c["steps"]
    if bad == "api":
        q["interface_id"] = "missing"
    if bad == "response":
        a["sender"] = a["receiver"]
    if bad == "event":
        c["sr_events"][0]["after_step_id"] = "s2"
    if bad == "query":
        q["operations"][0]["operation"] = "R_list"
    if bad == "attribute":
        q["operations"][0]["target"] = "Instance.captcha"
    if bad == "bind":
        q["operations"][0]["operation"] = "Bind"
    save_case(f, c)
    path = engine.run(f, tmp_path / "runs")
    assert read(path / "manifest.json")["cases"][0]["state"] == "failed"
    assert not read(path / FILES[7])["complete"] and "auth_failed" not in tags(result(path))
    assert result(path) and not any(r["case_id"] == "UC04" for r in result(path))


def test_cycle(tmp_path):
    f, p = standard(tmp_path)
    p["data_model"]["relations"].append(
        dict(id="cycle", type="contains", source="Policy", target="Instance")
    )
    write(f / "project.json", p)
    with pytest.raises(ValueError, match="成环"):
        inspect(f)


def test_partial_and_resume(tmp_path):
    f, p = standard(tmp_path)
    runs = tmp_path / "runs"
    (f / "cases/UC04.json").unlink()
    a = engine.run(f, runs)
    assert not read(a / FILES[7])["complete"] and "auth_failed" not in tags(result(a))
    save_case(f, read(EX / "cases/UC04.json"))
    b = engine.run(f, runs)
    assert tags(result(b)).count("auth_failed") == 1
    auth = select(result(b), "auth_failed")
    assert auth["case_id"] == "UC04"
    assert read(b / "manifest.json")["cases"][1]["reused_from"] == a.name
    c = read(EX / "cases/UC04.json")
    c["name"] = "新名称"
    save_case(f, c)
    changed = engine.run(f, runs)
    assert "reused_from" not in read(changed / "manifest.json")["cases"][0]
    assert [dict(r, case_name="新名称") if r["case_id"] == "UC04" else r for r in result(b)] == result(
        changed
    )
    p["case_order"][:2] = ["UC08", "UC04"]
    write(f / "project.json", p)
    d = engine.run(f, runs)
    auth2 = select(result(d), "auth_failed")
    assert auth2["case_id"] == "UC08" and auth2["candidate_id"] == auth["candidate_id"]
    assert all("reused_from" not in r for r in read(d / "manifest.json")["cases"])


def test_corruption_and_recovery(tmp_path):
    a = engine.run(EX, tmp_path)
    file = a / "cases/UC04" / FILES[5]
    file.write_text("broken", encoding="utf8")
    with pytest.raises(ValueError):
        engine.verify(EX, a)
    b = engine.run(EX, tmp_path)
    stamps = read(b / "checkpoint.json")["steps"]
    assert stamps["UC04"]["4"]["reused"] and not stamps["UC04"]["5"]["reused"]
    assert stamps["UC20"]["7"]["reused"]
    assert result(b) == result(a)


def test_crash_resume(tmp_path, monkeypatch):
    orig = engine.generate

    def crash(ctx, i, *args):
        if i == 5:
            raise KeyboardInterrupt()
        return orig(ctx, i, *args)

    monkeypatch.setattr(engine, "generate", crash)
    with pytest.raises(KeyboardInterrupt):
        engine.run(EX, tmp_path)
    monkeypatch.setattr(engine, "generate", orig)
    b = engine.run(EX, tmp_path)
    assert read(b / "checkpoint.json")["steps"]["UC04"]["4"]["reused"]
    assert engine.verify(EX, b) == 17


def test_steps_and_filter(tmp_path):
    for step in range(1, 8):
        path = engine.run(EX, tmp_path, step=step)
        assert all(r["last_completed_step"] == step for r in read(path / "manifest.json")["cases"])
    assert len(result(path)) == 17
    b = engine.run(EX, tmp_path, case="UC04", concern="misuse", template="no_change", interaction="s1")
    assert not read(b / FILES[7])["complete"]
    assert tags(result(b)) == ["no_change"]
    assert engine.verify(EX, b) == 1
    again = engine.run(EX, tmp_path, from_step=6)
    assert result(again) == result(path)
    stamps = read(again / "checkpoint.json")["steps"]["UC04"]
    assert stamps["5"]["reused"] and not stamps["6"]["reused"]


def test_rr_business_inputs(tmp_path):
    expected = [
        ["body.name", "body.productType", "body.price"],
        ["query.page", "query.pageSize", "query.keyword", "query.productType"],
        ["path.productId", "body.name", "body.price", "body.productType"],
        ["path.productId"],
        ["path.productId"],
    ]
    rows = result(engine.run(MALL, tmp_path))
    inputs = [r for r in rows if r["template_id"] == "request_invalid"]
    apis = {api["id"]: api["request_fields"] for api in read(MALL / "project.json")["interfaces"]}
    assert len(inputs) == 5
    for r, fields in zip(inputs, expected, strict=True):
        step = read(MALL / "cases" / (r["case_id"] + ".json"))["steps"][0]
        assert step["input_fields"] == fields
        constraints = apis[step["interface_id"]]
        assert {f["path"] for f in constraints} == set(fields)
        assert {p for ps in r["checks"].values() for p in ps} == set(fields)
        assert all(f.get("min_length") != 0 for f in constraints)
        for path in ("header.Authorization", "header.Idempotency-Key", "body.version"):
            assert path not in r["reason"] and path not in step["text"]
    assert "长度大于 30" in inputs[1]["reason"] and "长度小于 0" not in inputs[1]["reason"]


def test_input_fields_per_request(tmp_path):
    from scene_completion.common.io import load_rows

    p, c = single(tmp_path)
    p["data_model"]["entities"][0]["field_constraints"] = [dict(path="name", max_length=15)]
    q, a = c["steps"]
    c["steps"] = []
    for n, fields in enumerate(
        [["body.displayName", "body.other"], ["body.captcha"], ["body.other"], [], None], 1
    ):
        req = dict(q, id=f"q{n}")
        if fields is not None:
            req["input_fields"] = fields
        c["steps"].extend([req, dict(a, id=f"a{n}", reply_to=req["id"])])
    c.pop("sr_events")
    c["steps"][6]["operations"] = q["operations"][1:]
    rows = [r for r in execute(tmp_path, p, c) if r["template_id"] == "request_invalid"]
    assert [r["validation_source"] for r in rows] == [
        "interface",
        "interface",
        "entity",
        "generic",
        "interface",
    ]
    assert [{x for paths in r.get("checks", {}).values() for x in paths} for r in rows] == [
        {"body.displayName"},
        {"body.captcha"},
        {"Instance.name"},
        set(),
        {"body.displayName", "body.captcha"},
    ]
    path = next((tmp_path / "runs").iterdir())
    engine.verify(tmp_path / "input", path)
    sources = [
        r["sources"] for r in load_rows(path / "cases/UC04" / FILES[2]) if r["concern"] == "input"
    ]
    api = "project.json#/interfaces/0/request_fields/"
    assert [s for s in sources[0] if s.startswith(api)] == [api + "0"]
    assert [s for s in sources[1] if s.startswith(api)] == [api + "1"]
    assert "project.json#/data_model/entities/0/field_constraints/0" in sources[2]


def test_effective_field_bounds():
    from scene_completion.concerns.data import checks
    from scene_completion.templates.exceptions import input_reason

    field = Draft202012Validator(read(ROOT / "contracts/project.schema.json")["$defs"]["field"])
    for bounds in [dict(min_length=0), dict(max_bytes=0), dict(min_length=0, max_bytes=0)]:
        assert not field.is_valid(dict(path="a", required=False, **bounds))
    for bounds in [dict(minimum=0), dict(max_length=0), dict(max_bytes=1), dict(min_length=1)]:
        assert field.is_valid(dict(path="a", **bounds))
    f = dict(path="a", min_length=0, type="string")
    assert field.is_valid(f) and checks([f]) == {"type": ["a"]}
    assert "长度" not in input_reason([f])
    f["max_length"] = 30
    assert checks([f])["length"] == ["a"]
    assert "长度大于 30" in input_reason([f]) and "长度小于 0" not in input_reason([f])


def test_input_schema_mirrors():
    spec = (ROOT / "SPEC.md").read_bytes()
    for name in ("project", "case"):
        assert (ROOT / "contracts" / f"{name}.schema.json").read_bytes() in spec
