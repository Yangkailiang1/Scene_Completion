import runpy
from pathlib import Path

from fastapi.testclient import TestClient

from scene_completion.api.application import create_app
from scene_completion.domain.ssd.matching import same_failure_text

REPO = Path(__file__).resolve().parents[2]


def test_rr_project_uses_standard_editor_and_preserves_independent_cause_coverage(tmp_path):
    publish = runpy.run_path(str(REPO / "tools/rr_boundary_project.py"))["publish"]
    project = publish(
        tmp_path, REPO / "datasets/mini-mall/输入文件", ["UC-001", "UC-002"], "RR验证"
    )
    app = create_app(tmp_path)
    client = TestClient(app)
    prefix = f"/api/projects/{project['id']}"
    result = client.get(prefix + "/ssd-results")
    assert result.status_code == 200
    assert result.json()["version"] == "ssd-case-v1"
    assert {c["id"] for c in result.json()["cases"]} == {"UC-001", "UC-002"}
    editor = client.get(prefix + "/results/UC-002/editor?compact=true")
    assert editor.status_code == 200
    payload = editor.json()
    bundle = payload["bundle"]
    assert [s["id"] for s in bundle["steps"]] == ["RR-002-REQ", "RR-002-RES"]
    assert bundle["steps"][1]["parent_id"] == "RR-002-REQ"
    assert all(
        row["step_id"] == "RR-002-REQ"
        for channel in bundle["channels"].values()
        for rows in channel.values()
        for row in rows
    )
    assert len(bundle["channels"]["G"]["concerns"]) == 4
    assert len(bundle["channels"]["G"]["pending"]) == 9
    assert bundle["channels"]["G"]["scenarios"] == []
    e = next(s for s in bundle["channels"]["E"]["scenarios"] if s["key"] == "rr.input_data")
    gt = next(s for s in bundle["channels"]["GT"]["scenarios"] if s["key"] == "rr.input_data")
    assert len(e["rr_causes"]) == 1
    assert len(gt["rr_causes"]) == 5
    assert not same_failure_text(e, gt)
    decision = next(
        d for d in bundle["decisions"] if d["left_id"] == gt["id"] and d["right_id"] == e["id"]
    )
    assert decision["status"] == "partial"
    assert "共同原因 1 个" in decision["reason"]
    assert any(
        row["status"] == "partial" and row["cells"]["E"] and row["cells"]["GT"]
        for row in payload["comparison"]["scenarios"]
    )
    for row in [e, gt, *bundle["channels"]["G"]["pending"]]:
        for ref in row["source_refs"]:
            doc = next(d for d in bundle["documents"] if d["id"] == ref["document_id"])
            assert ref["quote"] in "\n".join(
                doc["content"].splitlines()[ref["start_line"] - 1 : ref["end_line"]]
            )
    gt_case = gt["rr_records"][0]
    assert gt_case["comparison"]["G"]["status"] == "原因命中，处理路径待定"
    registry = client.get(prefix + "/registry").json()["registry"]
    assert {
        key: row["label"] for key, row in registry["definitions"].items() if row["enabled"]
    } == {
        "rr.input.completeness": "数据完整性",
        "rr.input.type": "数据类型",
        "rr.input.format": "数据格式",
        "rr.input.length": "数据长度",
        "rr.input.size": "数据大小",
        "rr.input.range": "数据范围",
        "rr.input.legality": "数据合法性",
        "rr.field_constraint": "字段约束",
        "rr.database_availability": "数据库服务可用性",
    }
    assert registry["definitions"]["rr.input_data"]["scenario_family_only"]
    assert not registry["definitions"]["rr.input_data"]["enabled"]

    concern = bundle["channels"]["G"]["concerns"][0]
    concern["condition"] += "（人工核对）"
    saved = client.post(
        prefix + "/results/UC-002/revisions",
        json={
            "base_revision": payload["revision"],
            "bundle": bundle,
            "reason": "验证 RR 修订",
        },
    )
    assert saved.status_code == 200, saved.text
    reopened = client.get(prefix + "/results/UC-002/editor").json()
    assert reopened["bundle"]["channels"]["G"]["concerns"][0]["condition"].endswith("（人工核对）")
    assert len(reopened["bundle"]["channels"]["GT"]["scenarios"][0]["rr_records"]) >= 1
    other = app.state.workbench.create({"name": "另一个项目", "supplied_only_default": True})
    ordinary = client.get(f"/api/projects/{other['id']}/ssd-results")
    assert ordinary.json()["version"] == "ssd-case-v1"
    assert ordinary.json()["cases"] == []
    app.state.workbench.pool.shutdown(wait=False)


def test_generation_only_merges_causes_without_reading_inverse_tests(tmp_path):
    import shutil

    root = tmp_path / "input"
    shutil.copytree(REPO / "datasets/mini-mall/输入文件", root)
    (root / "recovered_usecases.json").unlink()
    publish = runpy.run_path(str(REPO / "tools/rr_boundary_project.py"))["publish"]
    project = publish(tmp_path / "workbench", root, ["UC-002"], "仅正向生成", generation_only=True)
    app = create_app(tmp_path / "workbench")
    client = TestClient(app)
    bundle = client.get(f"/api/projects/{project['id']}/results/UC-002/editor").json()["bundle"]
    assert bundle["analysis_mode"] == "generation_only"
    assert bundle["channels"]["E"] == {"concerns": [], "scenarios": [], "pending": []}
    assert bundle["channels"]["GT"] == {"concerns": [], "scenarios": [], "pending": []}
    assert bundle["decisions"] == []
    assert bundle["rr_comparison"] == []
    assert len(bundle["channels"]["G"]["concerns"]) == 4
    scenes = bundle["channels"]["G"]["scenarios"]
    assert len(scenes) == 1
    assert bundle["channels"]["G"]["pending"] == []
    assert all(s["step_id"] == "RR-002-REQ" for s in scenes)
    scene = scenes[0]
    assert scene["condition"] == "输入数据异常导致本次业务操作失败"
    assert len(scene["rr_causes"]) == len(scene["rr_records"]) == 9
    assert {"query.pageSize < 1", "query.pageSize > 100"} <= {
        row["trigger"] for row in scene["rr_records"]
    }
    assert scene["handling_status"] == "method_policy"
    assert scene["expected"] == "提示校验失败及具体原因；不执行本次业务操作；返回输入步骤"
    assert scene["rr_handling"]["response_status"] is None
    assert scene["rr_handling_bases"][0]["id"] == "rr-validation-reject-return-v1"
    assert set(scene["concern_ids"]) == {c["id"] for c in bundle["channels"]["G"]["concerns"]}
    assert [doc["id"] for doc in bundle["documents"]] == ["系统需求_spec.md"]
    app.state.workbench.pool.shutdown(wait=False)


def test_purchase_sequence_preserves_response_anchors_and_cause_evidence(tmp_path):
    publish = runpy.run_path(str(REPO / "tools/rr_boundary_project.py"))["publish"]
    project = publish(
        tmp_path,
        REPO / "datasets/mini-mall-purchase/输入文件",
        ["UC-006"],
        "购买商品",
        generation_only=True,
    )
    app = create_app(tmp_path)
    client = TestClient(app)
    prefix = f"/api/projects/{project['id']}"
    editor = client.get(prefix + "/results/UC-006/editor?compact=true")
    assert editor.status_code == 200
    bundle = editor.json()["bundle"]
    steps = bundle["steps"]
    assert [s["id"] for s in steps] == [f"S{i}" for i in range(1, 11)]
    assert len({step[side]["id"] for step in steps for side in ("sender", "receiver")}) == 5
    for step in steps:
        assert step["sender"]["external"] != step["receiver"]["external"]
        assert step["data"] and step["operation"]["name"] and step["source_refs"]
    assert {s["id"]: s["parent_id"] for s in steps if s["direction"] == "return"} == {
        "S3": "S2",
        "S5": "S4",
        "S6": "S1",
        "S9": "S8",
        "S10": "S7",
    }
    assert [steps[i]["sender"]["technology"] for i in (2, 4, 8)] == ["llm", "database", "payment"]
    assert bundle["analysis_mode"] == "generation_only"
    assert not bundle["decisions"] and not bundle["model_calls"]
    assert all(not any(bundle["channels"][c].values()) for c in ("GT", "E"))
    g = bundle["channels"]["G"]
    assert not g["pending"]
    assert len(g["concerns"]) == 11
    assert [
        (s["step_id"], s["rr_scenario_family"], s["target"], len(s["rr_records"]))
        for s in g["scenarios"]
    ] == [
        ("S1", "输入数据异常", "data", 4),
        ("S3", "LLM 响应解析失败", "sender", 3),
        ("S5", "外部数据库不可用", "sender", 2),
        ("S7", "输入数据异常", "data", 11),
        ("S9", "支付失败", "sender", 3),
    ]
    lines = bundle["documents"][0]["content"].splitlines()
    for scene in g["scenarios"]:
        concerns = [c for c in g["concerns"] if c["step_id"] == scene["step_id"]]
        assert set(scene["concern_ids"]) == {c["id"] for c in concerns}
        assert all(c["target"] == scene["target"] and c["status"] == "active" for c in concerns)
        assert scene["status"] == "active" and "回滚" not in scene["expected"]
        for record in scene["rr_records"]:
            assert record["source_refs"]
            assert all(lines[r["line_start"] - 1] == r["quote"] for r in record["source_refs"])
    first, llm, db, checkout, pay = g["scenarios"]
    assert "需求输入步骤" in first["expected"] and "重新描述" in llm["expected"]
    assert db["handling_status"] == "method_policy"
    assert "订单确认步骤" in checkout["expected"] and "字段约束" in checkout["rr_concern_labels"]
    assert "保留待支付订单" in pay["expected"] and "允许顾客重试支付" in pay["expected"]
    app.state.workbench.pool.shutdown(wait=False)
