import shutil
from pathlib import Path

from scene_completion.workflow.rr_boundary import rules, sources
from scene_completion.workflow.rr_boundary.pilot import _generated, _scenarios, run

MINI = Path(__file__).resolve().parents[2] / "datasets" / "mini-mall" / "输入文件"


def test_original_mini_query_preserves_what_each_source_actually_covers():
    result = run(MINI, "UC-002")
    assert [row["id"] for row in result["interactions"]] == ["RR-002-REQ"]
    assert {row["category"] for row in result["concerns"]} == {
        "数据类型",
        "数据范围",
        "数据长度",
        "数据合法性",
        "数据库服务可用性",
    }
    assert {row["interaction_id"] for row in result["concerns"] + result["scenarios"]} == {
        "RR-002-REQ"
    }
    assert result["summary"]["records"] == {"G": 9, "E": 2, "GT": 6}
    assert len(result["pending"]) == 9
    assert all(row["handling"] is None for row in result["records"]["G"])
    branches = {s["handling"]["response_status"]: s for s in result["scenarios"]}
    assert len(branches[400]["causes"]) == 5
    assert len(branches[503]["causes"]) == 1
    assert branches[503]["handling"]["actions"] == ["不执行或不重复本次业务变更"]
    assert result["records"]["E"][0]["source_refs"][0]["line_start"] == 65
    decisions = {item["test_id"]: item for item in result["comparison"]}
    assert decisions["TEST-UC-002-SIZE_HIGH"]["E"]["status"] == "匹配"
    assert decisions["TEST-UC-002-PAGE_LOW"]["E"]["status"] == "同处理路径，缺该触发原因"
    assert decisions["TEST-UC-002-SIZE_HIGH"]["G"]["status"] == "原因命中，处理路径待定"
    assert {test["id"] for test in result["excluded_tests"]} == {
        "TEST-UC-002-ALT",
        "TEST-UC-002-RESPONSE_ITEMS",
        "TEST-UC-002-SERVICE_ID",
        "TEST-UC-002-TIMEOUT-PENDING",
    }


def test_independent_rr_handling_groups_causes_and_never_uses_test_as_policy(tmp_path):
    shutil.copytree(MINI, tmp_path / "input")
    root = tmp_path / "input"
    rr = root / "系统需求_spec.md"
    # Append policy inside UC-002 after all existing source refs for the case.
    rr.write_text(
        rr.read_text().replace(
            "## UC-003 更新商品",
            "### 业务规则\n- 统一处理（输入校验）：返回 HTTP 400，error.code=INVALID_REQUEST；"
            "不执行或不重复本次业务变更。\n\n## UC-003 更新商品",
        )
    )
    result = run(root, "UC-002")
    group = next(s for s in result["scenarios"] if s["handling"]["response_status"] == 400)
    assert len(group["causes"]) == 9
    assert result["summary"]["test_matches"]["G"]["匹配"] == 5
    assert all(len(row["source_refs"]) == 2 for row in result["records"]["G"])
    assert result["summary"]["test_matches"]["G"]["未找到对应原因和处理路径"] == 1


def test_scoped_field_constraints_and_database_failures_remain_distinct():
    fields = ["body.name", "body.productType"]
    assert rules.positive("body.name", "同一服务内name不得重名") == [
        rules.negative("同一服务下名称已存在", fields)
    ]
    assert rules.negative("当前商家已有同名商品", fields)["spec"] == "merchant"
    assert rules.positive("body.productType", "不得改变") == [
        rules.negative("请求productType与原商品productType不同", fields)
    ]
    assert rules.negative("CloudMap撤回失败", fields) is None
    assert rules.negative("数据库更新失败", fields)["rule"] == "update_failed"
    assert rules.negative("数据库写入失败", fields)["rule"] == "write_failed"
    assert rules.negative("数据库不可用", fields)["rule"] == "unavailable"
    assert rules.negative("body.name为空", fields)["rule"] == "empty"


def test_same_status_and_category_do_not_merge_distinct_paths():
    expected = [
        "返回 HTTP 500；系统事务回滚",
        "返回 HTTP 500；停止后续配置",
        "返回 HTTP 500",
        "提示参数校验失败，不执行查询，回到参数输入步骤",
    ]
    records = [
        {
            "id": str(index),
            "channel": "E",
            "interaction_id": "RR-REQ",
            "cause": rules.cause("数据库异常", "update_failed"),
            "trigger": "数据库更新失败",
            "handling": outcome,
            "path_verified": rules.verified_path(outcome),
        }
        for index, text in enumerate(expected)
        if (outcome := rules.handling(text))
    ]
    scenarios, pending = _scenarios(records)
    assert len(scenarios) == 3
    assert [row["record_id"] for row in pending] == ["2"]
    assert scenarios[2]["handling"]["actions"] == ["不执行查询", "回到参数输入步骤"]
    assert all("回滚" not in row["handling"]["actions"] for row in scenarios[1:])


def test_ambiguous_requests_stay_pending_until_explicitly_scoped():
    entries = [
        {"id": "R1", "api_id": "API-RR-01", "fields": ["body.name"]},
        {"id": "R2", "api_id": "API-RR-010", "fields": ["body.name"]},
    ]
    ref = {"quote": "- body.name（必填）"}
    assert _generated(entries, {"请求参数": [ref]})[0]["interaction_id"] is None
    assert sources.locate(entries, field="body.name", text="API-RR-010 条件") == "R2"


def test_explicit_ui_failure_is_eligible_without_http_status(tmp_path):
    import json

    root = tmp_path / "input"
    shutil.copytree(MINI, root)
    tests = root / "recovered_usecases.json"
    values = json.loads(tests.read_text())
    outcome = "提示参数校验失败，不执行查询，返回用户输入参数的步骤"
    values[1]["extensions"][2]["expected_result"] = outcome
    values[1]["extensions"][3]["expected_result"] = outcome
    values[1]["extensions"][3]["type"] = "undetermined"
    tests.write_text(json.dumps(values, ensure_ascii=False))
    result = run(root, "UC-002")
    groups = [row for row in result["scenarios"] if row["handling"]["response_status"] is None]
    assert len(groups) == 1
    assert groups[0]["causes"][0]["records"] == ["TEST-UC-002-PAGE_TYPE"]
    assert groups[0]["handling"]["actions"] == ["不执行查询", "返回用户输入参数的步骤"]
    assert any(row["record_id"] == "TEST-UC-002-PAGE_LOW" for row in result["pending"])


def test_detailed_concerns_merge_into_input_scene_and_keep_each_cause_link():
    from scene_completion.workflow.rr_boundary.pilot import _generation_handling, _record
    from scene_completion.workflow.rr_boundary.result_bundle import build

    result = run(MINI, "UC-001", generation_only=True)
    bundle = build(MINI, result)
    scenes = bundle["channels"]["G"]["scenarios"]
    assert len(scenes) == 1
    assert len(result["concerns"]) == len(bundle["channels"]["G"]["concerns"]) == 6
    assert set(scenes[0]["rr_concern_labels"]) == {
        "数据完整性",
        "数据类型",
        "数据长度",
        "数据合法性",
        "数据范围",
        "字段约束",
    }
    assert scenes[0]["rr_scenario_family"] == rules.INPUT_DATA
    assert {row["concern_label"] for row in scenes[0]["rr_records"]} == set(
        scenes[0]["rr_concern_labels"]
    )
    for row in scenes[0]["rr_records"]:
        assert len(row["concern_ids"]) == 1
        assert row["concern_ids"][0] in scenes[0]["concern_ids"]
    assert {row["cause"]["category"] for row in scenes[0]["rr_records"]} == {
        rules.INPUT,
        rules.FIELD,
    }
    assert {row["concern_id"] for row in result["scenarios"][0]["causes"]} == {
        row["id"] for row in result["concerns"]
    }
    assert set(scenes[0]["concern_ids"]) == {
        row["id"] for row in bundle["channels"]["G"]["concerns"]
    }
    assert len(scenes[0]["rr_causes"]) == 12

    # The same method treatment on a different interaction is another scenario.
    rows = [
        _record(
            "G",
            step,
            rules.cause("输入校验", "required", "body.name", True),
            "body.name未提供",
            "",
            [],
            handling_origin="unspecified",
        )
        for step in ("REQ1", "REQ2")
    ]
    _generation_handling(rows)
    scenarios, pending = _scenarios(rows)
    assert len(scenarios) == 2
    assert not pending


def test_different_documented_treatments_override_defaults_and_remain_distinct(tmp_path):
    from scene_completion.workflow.rr_boundary.result_bundle import build

    root = tmp_path / "input"
    shutil.copytree(MINI, root)
    rr = root / "系统需求_spec.md"
    rr.write_text(
        rr.read_text().replace(
            "## UC-002 查询商品列表",
            "### 业务规则\n"
            "- 统一处理（输入校验）：返回 HTTP 400；不执行本次操作；返回输入步骤\n"
            "- 统一处理（字段约束）：返回 HTTP 400；不执行本次操作；停止当前用例\n\n"
            "## UC-002 查询商品列表",
        )
    )
    result = run(root, "UC-001", generation_only=True)
    scenes = build(root, result)["channels"]["G"]["scenarios"]
    assert len(scenes) == 2
    assert len({cid for row in scenes for cid in row["concern_ids"]}) == 6
    assert {row["handling_status"] for row in scenes} == {"documented"}
    assert all(row["rr_handling"]["response_status"] == 400 for row in scenes)
    assert {row["rr_handling"]["actions"][-1] for row in scenes} == {"返回输入步骤", "停止当前用例"}


def test_failure_families_stay_distinct_even_with_identical_handling():
    from scene_completion.workflow.rr_boundary.pilot import _record

    expected = "提示操作失败；停止本次业务操作"
    rows = [
        _record("G", "REQ", rules.cause(category, rule), rule, expected, [])
        for category, rule in ((rules.INPUT, "required"), (rules.DATABASE, "unavailable"))
    ]
    scenarios, pending = _scenarios(rows)
    assert not pending
    assert len(scenarios) == 2
    assert {row["family"] for row in scenarios} == {rules.INPUT_DATA, rules.DATABASE_FAILURE}


def test_detailed_concern_mapping_covers_each_input_dimension_and_database():
    assert {
        rules.concern_category(rules.cause(rules.INPUT, rule)) for rule in rules.RULE_CONCERNS
    } == {"数据完整性", "数据类型", "数据格式", "数据长度", "数据大小", "数据范围", "数据合法性"}
    assert rules.concern_category(rules.cause(rules.FIELD, "unique")) == "字段约束"
    assert rules.concern_category(rules.cause(rules.DATABASE, "unavailable")) == "数据库服务可用性"


def test_positive_database_rule_generates_second_family_without_assumed_rollback(tmp_path):
    from scene_completion.workflow.rr_boundary.result_bundle import build

    root = tmp_path / "input"
    shutil.copytree(MINI, root)
    rr = root / "系统需求_spec.md"
    rr.write_text(
        rr.read_text().replace(
            "## UC-002 查询商品列表",
            "### 业务规则\n- 数据库必须可用\n\n## UC-002 查询商品列表",
        )
    )
    result = run(root, "UC-001", generation_only=True)
    generated = build(root, result)["channels"]["G"]
    assert len(generated["concerns"]) == 7
    assert len(generated["scenarios"]) == 2
    scene = next(
        s for s in generated["scenarios"] if s["rr_scenario_family"] == rules.DATABASE_FAILURE
    )
    assert scene["rr_concern_labels"] == ["数据库服务可用性"]
    assert scene["rr_causes"] == [rules.cause(rules.DATABASE, "unavailable")]
    assert scene["expected"] == "提示数据库访问异常；停止本次业务操作"
    assert scene["rr_handling"]["response_status"] is None
    assert not any("回滚" in action for action in scene["rr_handling"]["actions"])


def test_external_failures_require_corresponding_return_contracts():
    assert not list(rules.service_causes("payment", "支付状态 PENDING，等待结果"))
    assert not list(rules.service_causes("llm", "返回纯文本"))
    assert not list(rules.service_causes("payment", "返回 JSON，必填字段为订单号"))
    assert not list(rules.service_causes("database", "支付状态 FAILED"))
    assert [item["rule"] for item in rules.service_causes("llm", "返回 JSON")] == ["invalid_json"]
    assert [item["rule"] for item in rules.service_causes("payment", "支付状态 FAILED")] == [
        "payment_failed"
    ]


def test_purchase_rejects_unrelated_response_parent(tmp_path):
    import json

    import pytest

    root = tmp_path / "input"
    shutil.copytree(MINI.parents[1] / "mini-mall-purchase" / "输入文件", root)
    path = next(root.rglob("SSD.json"))
    ssd = json.loads(path.read_text())
    ssd["scenarios"]["SC_MAIN"]["interaction"][2]["parent_id"] = "S1"
    path.write_text(json.dumps(ssd, ensure_ascii=False))
    with pytest.raises(ValueError, match="S3 无法唯一对应"):
        run(root, "UC-006", generation_only=True)
