"""Integration tests for publishing rr-single-v1 artifacts and serving via FastAPI."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from scene_completion.api.application import create_app
from scene_completion.workflow.rr_single.agent_extract import extract_from_spec
from scene_completion.workflow.rr_single.publisher import publish_to_workbench
from scene_completion.workflow.rr_single.stages import (
    canonical_json_bytes,
    stage_anchors,
    stage_causes,
    stage_concerns,
    stage_diff,
    stage_facts,
    stage_generate,
    stage_paths,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FOOD_SPEC_DIR = REPO_ROOT / "datasets" / "food-delivery" / "输入文件"


def test_publish_and_rr_single_api_endpoints(tmp_path):
    input_dir = tmp_path / "input"
    run_dir = tmp_path / "run"
    data_dir = tmp_path / "workbench"
    case_id = "UC-ORDER-PAY"

    extract_from_spec(FOOD_SPEC_DIR, case_id, input_dir, llm=None)
    project = json.loads((input_dir / "project.json").read_text(encoding="utf-8"))
    case = json.loads((input_dir / "cases" / case_id / "case.json").read_text(encoding="utf-8"))
    existing = json.loads(
        (input_dir / "cases" / case_id / "existing.json").read_text(encoding="utf-8")
    )

    out_case = run_dir / case_id
    out_case.mkdir(parents=True)
    facts = stage_facts(project, case, run_id="int-1")
    anchors = stage_anchors(project, case, facts, run_id="int-1")
    concerns = stage_concerns(project, case, facts, anchors, run_id="int-1")
    causes = stage_causes(project, case, facts, anchors, concerns, run_id="int-1")
    paths = stage_paths(project, case, facts, anchors, concerns, causes, run_id="int-1")
    generated = stage_generate(
        project, case, facts, anchors, concerns, causes, paths, run_id="int-1"
    )
    diff = stage_diff(generated, causes, existing, run_id="int-1")

    for name, doc in (
        ("01-facts.json", facts),
        ("02-anchors.json", anchors),
        ("03-concerns.json", concerns),
        ("04-causes.json", causes),
        ("05-paths.json", paths),
        ("06-generated.json", generated),
        ("07-diff.json", diff),
    ):
        (out_case / name).write_bytes(canonical_json_bytes(doc))

    published = publish_to_workbench(
        data_dir=data_dir,
        project_name="外卖点餐测试项目",
        input_dir=input_dir,
        run_dir=run_dir,
        case_id=case_id,
        model_summary={"mode": "rule-only", "model_calls": 0, "total_tokens": 0, "calls": []},
    )
    rid = published["id"]

    client = TestClient(create_app(data_dir))
    r_idx = client.get(f"/api/projects/{rid}/rr-single")
    assert r_idx.status_code == 200
    idx_data = r_idx.json()
    assert idx_data["available"] is True
    assert idx_data["cases"][0]["case_id"] == case_id

    r_case = client.get(f"/api/projects/{rid}/rr-single/{case_id}")
    assert r_case.status_code == 200
    case_data = r_case.json()
    for key in (
        "project",
        "case",
        "existing",
        "facts",
        "anchors",
        "concerns",
        "causes",
        "paths",
        "generated",
        "diff",
    ):
        assert case_data[key] is not None
    assert len(case_data["generated"]["scenarios"]) >= 5

    # Standard SSD results page must also load cleanly with E and G only (GT empty)
    r_ssd = client.get(f"/api/projects/{rid}/results/{case_id}/editor")
    assert r_ssd.status_code == 200
    bundle = r_ssd.json()["bundle"]
    assert len(bundle["channels"]["G"]["scenarios"]) >= 5
    assert len(bundle["channels"]["E"]["scenarios"]) == 3
    assert len(bundle["channels"]["GT"]["scenarios"]) == 0
