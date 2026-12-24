from shutil import copytree

import pytest
from fastapi.testclient import TestClient

from evaluation.alignment import align, prepare_units
from evaluation.cli import evaluate, prepare
from evaluation.metrics import calculate
from scene_completion.common.io import ROOT, read, write
from workbench.api import create_app

done = dict(e_complete=True, gt_complete=True, alignment_complete=True)


def fact(i, reason, kind="independent", step="req"):
    return dict(
        id=i,
        source_id="doc-" + i,
        test_id="test-" + i,
        case_id="uc",
        step_id=step,
        kind=kind,
        refs=[i + "#L10"],
        condition=reason,
        expected="拒绝",
    )


def link(pair, x, y, status="full"):
    return dict(
        pair=pair,
        left_id=x,
        right_id=y,
        evidence_refs=[(y if pair == "G_E" else x) + "#L10"],
        status=status,
        reason="同一失败条件",
    )


def sample():
    g = [
        dict(
            scenario_id="G" + str(i),
            case_id="uc",
            step_id="req",
            template_id=tid,
            reason=tid,
            concern="same",
        )
        for i, tid in enumerate(["request_invalid", "database_failure", "no_change"], 1)
    ]
    interactions = [
        dict(case_id="uc", step_id=x, request_id="req" if x != "other" else "other")
        for x in ("req", "res", "other")
    ]
    e = [fact("e1", "名称必填", "input_validation"), fact("e4", "商品不存在")]
    gt = [
        fact("t1", "名称为空", "input_validation"),
        fact("t2", "价格超过上限", "input_validation", "res"),
        fact("t3", "数据库失败"),
        fact("t4", "商品不存在"),
        fact("t5", "无权限"),
    ]
    edges = [link("GT_G", "t3", "G2"), link("GT_E", "t4", "e4")]
    return dict(interactions=interactions, scenarios=g), e, gt, edges


def score(f, e, t, edges, cfg=done):
    units, pending = prepare_units(f, e, t, cfg)
    matched = align(units, edges, pending)
    return *calculate(units, matched, pending, cfg, True), pending


@pytest.mark.parametrize("source", ["generic", "entity", "interface", None])
def test_scenario_only(source):
    f, e, t, links = sample()
    if source:
        f["scenarios"][0]["validation_source"] = source
    rows, m, report, pending = score(f, e, t, links)
    assert not pending
    assert set(m) == {"missing_exception_miss_rate", "generation_validity"}
    miss = m["missing_exception_miss_rate"]
    assert (
        miss["value"] == 50
        and miss["numerator_ids"] == ["t5"]
        and miss["denominator_ids"] == ["G2", "t5"]
    )
    assert m["generation_validity"]["value"] == pytest.approx(200 / 3)
    assert list(map(len, report.values()))[:3] == [2, 1, 2]
    assert len(rows[0]["gt"][0]["members"]) == 2 and len(rows[0]["matches"]) == 3
    f["scenarios"][0].update(concern="different", group="irrelevant", checks={"length": ["x"]})
    assert score(f, e, t[1:], links)[1] == m
    assert score(f, e[1:], t, links)[1]["missing_exception_miss_rate"]["value"] == pytest.approx(100 / 3)


def test_different_request_and_without_g():
    f, e, t, links = sample()
    f["scenarios"] = f["scenarios"][1:]
    rows, m, _, _ = score(f, e, t, links)
    assert len([r for r in rows if r["category"] == "only_gt"]) == 3
    assert m["missing_exception_miss_rate"]["numerator"] == 1
    t[0]["step_id"] = "other"
    assert score(f, e, t, links)[1]["missing_exception_miss_rate"]["numerator"] == 2


def test_independent_business_and_pending():
    f, e, t, links = sample()
    t.extend(
        [
            fact("t6", "名称重复"),
            fact("t7", "开始时间大于结束时间"),
            fact("t8", "非草稿状态"),
            fact("t9", "提交失败", "pending") | dict(reason="不清楚"),
        ]
    )
    rows, m, _, p = score(f, e, t, links)
    assert p[0]["member"]["id"] == "t9"
    assert m["missing_exception_miss_rate"]["numerator"] == 4
    assert m["generation_validity"]["status"] == "partial"
    assert all("t9" not in r["id"] for r in rows)
    m = score(f, [], [], [], dict(e_complete=False, gt_complete=False, alignment_complete=False))[1]
    assert all(x["status"] == "unavailable" and x["value"] is None for x in m.values())


def test_gt_e_separate():
    f, e, t, links = sample()
    links.append(link("G_E", "G2", "e4"))
    rows, m, _, p = score(f, e, t, links)
    assert p[0]["pair"] == "GT_E" and m["missing_exception_miss_rate"]["denominator"] == 1
    assert (
        score(f, e, t, links + [link("GT_E", "t3", "e4", "none")])[1]["missing_exception_miss_rate"][
            "denominator"
        ]
        == 2
    )


def test_bad_endpoints_and_conflicts():
    f, e, t, links = sample()
    for bad in [
        links[0],
        link("GT_G", "t5", "G1"),
        link("GT_E", "missing", "e4"),
        link("GT_G", "t4", "G3") | dict(evidence_refs=["invalid"]),
    ]:
        with pytest.raises(ValueError):
            score(f, e, t, links + [bad])


def test_joint_publication_and_reader(tmp_path):
    p = "mini-mall"
    source = ROOT / "datasets" / p / "baseline"
    copytree(source, tmp_path / "datasets" / p / "baseline")
    d = prepare(tmp_path, p, "baseline", "trial")
    f = read(d / "frozen.json")
    row = next(x for x in f["scenarios"] if x["template_id"] == "request_invalid")
    for k in ["e", "gt"]:
        write(
            d / (k + ".jsonl"),
            [fact(k, "输入校验失败", "input_validation", row["step_id"]) | dict(case_id=row["case_id"])],
        )
    write(d / "completion.json", done)
    assert len(evaluate(tmp_path, p, "trial", "candidates")["pairs"]) >= 3
    validate = evaluate(tmp_path, p, "trial", "validate")
    result = evaluate(tmp_path, p, "trial", "score", "v1")
    assert result["metrics"] == validate["metrics"]
    with pytest.raises(ValueError):
        evaluate(tmp_path, p, "trial", "score", "v1")
    with TestClient(create_app(tmp_path)) as c:
        path = "/api/v1/projects/mini-mall/runs/baseline/evaluations"
        assert c.get(path).json()[0]["eval_id"] == "v1"
        assert c.get(path + "/v1/metrics").json()["generation_validity"]["denominator"] == 33
        assert c.get(path + "/v1/rows?set=V").json()["matched"] == 1
        write(tmp_path / "evaluation" / "results" / p / f["run_id"] / "v1" / "metrics.json", {})
        assert c.get(path).json() == []


def test_candidate_scope_is_wider_only_for_independent_failures():
    from evaluation.alignment import candidates

    f, e, t, _ = sample()
    f["interactions"].append(dict(case_id="second", step_id="s1", request_id="s1"))
    for kind in ("timeout", "auth_failed", "llm_data"):
        f["scenarios"].append(dict(scenario_id=kind, case_id="uc", step_id="other", template_id=kind))
    e.extend(
        [
            fact("e_local", "外调失败", step="other"),
            fact("e_remote", "另一用例") | dict(case_id="second", step_id="s1"),
            fact("e_auth", "认证") | dict(case_id="second", step_id="s1", failure_subtype="auth_failed"),
        ]
    )
    t.extend(
        [
            fact("t_remote", "其他失败") | dict(case_id="second", step_id="s1"),
            fact("t_service", "超时") | dict(case_id="second", step_id="s1", failure_subtype="timeout"),
            fact("t_input", "参数错误", "input_validation", "other"),
        ]
    )
    units, pending = prepare_units(f, e, t, done)
    pairs = list(candidates(units))
    keys = {(p["pair"], p["left_id"], p["right_id"]) for p in pairs}
    assert len(keys) == len(pairs)
    assert {
        ("G_E", "llm_data", "e4"),
        ("GT_G", "t3", "timeout"),
        ("GT_E", "t3", "e_local"),
        ("G_E", "auth_failed", "e_remote"),
        ("GT_G", "t_remote", "timeout"),
        ("GT_E", "t3", "e_auth"),
        ("GT_E", "t_service", "e4"),
        ("GT_G", "t_service", "G2"),
        ("G_E", "G2", "e_auth"),
    } <= keys
    assert (
        not {("GT_G", "t_remote", "llm_data"), ("GT_E", "t_remote", "e4"), ("G_E", "G2", "e_remote")}
        & keys
    )
    for p in pairs:
        a, b = p["pair"].split("_")
        x, y = units[a][p["left_id"]], units[b][p["right_id"]]
        assert x["kind"] == y["kind"]
        assert p["automatic"] == (x["kind"] == "input_validation")
        if p["automatic"]:
            assert x["request_step_id"] == y["request_step_id"] == "req"
            assert x["case_id"] == y["case_id"] == "uc"
    assert len(align(units, [], pending)) == sum(p["automatic"] for p in pairs) == 3


def test_service_group_minimum():
    from evaluation.alignment import check

    group = dict(identity="联运", reason="同一服务", members=["a"])
    with pytest.raises(ValueError):
        check("completion", done | dict(service_groups=[group]))
    check("completion", done | dict(service_groups=[group | dict(members=["a", "b"])]))
