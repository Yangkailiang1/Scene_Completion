"""Unit tests for frozen rr-single-v1 contract, algorithmic stages, safety guard, and E-G diff."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from scene_completion.workflow.rr_single.agent_extract import extract_from_spec
from scene_completion.workflow.rr_single.stages import (
    canonical_json_bytes,
    sha256_bytes,
    stage_anchors,
    stage_causes,
    stage_concerns,
    stage_diff,
    stage_facts,
    stage_generate,
    stage_paths,
)
from scene_completion.workflow.rr_single.validate import validate_contract, validate_input_dir

REPO_ROOT = Path(__file__).resolve().parents[2]
FOOD_SPEC_DIR = REPO_ROOT / "datasets" / "food-delivery" / "输入文件"


class _UnsafeMockLlm:
    """Simulates a model returning an unsafe 'retry payment' suggestion for external_irreversible."""

    def ask_json(self, stage, system_prompt, user_payload, max_tokens=None):
        if stage == "05-paths-handling":
            return {
                "paths": [
                    {
                        "path_id": item["path_id"],
                        "response": "系统繁忙，请重新支付",
                        "flow": "回滚扣款并重新发起支付",
                        "state": "订单已回滚",
                        "recovery": "重新支付即可",
                    }
                    for item in user_payload["candidates"]
                ]
            }
        return {}


def test_food_delivery_frozen_contract_and_negative_validation(tmp_path):
    meta = extract_from_spec(FOOD_SPEC_DIR, "UC-ORDER-PAY", tmp_path, llm=None)
    assert meta["validation"]["valid"] is True
    assert validate_input_dir(tmp_path, "UC-ORDER-PAY")["valid"] is True

    # Negative check: internal_component cannot appear as RR interaction party
    project = json.loads((tmp_path / "project.json").read_text(encoding="utf-8"))
    case = json.loads(
        (tmp_path / "cases" / "UC-ORDER-PAY" / "case.json").read_text(encoding="utf-8")
    )
    bad_case = copy.deepcopy(case)
    bad_case["steps"][0]["receiver"] = "OrderDB"
    res = validate_contract(project, bad_case)
    assert res["valid"] is False
    assert any("internal_component" in e["message"] for e in res["errors"])


def test_algorithmic_pipeline_evidence_gating_failure_site_and_e_isolation(tmp_path):
    extract_from_spec(FOOD_SPEC_DIR, "UC-ORDER-PAY", tmp_path, llm=None)
    project = json.loads((tmp_path / "project.json").read_text(encoding="utf-8"))
    case = json.loads(
        (tmp_path / "cases" / "UC-ORDER-PAY" / "case.json").read_text(encoding="utf-8")
    )
    existing = json.loads(
        (tmp_path / "cases" / "UC-ORDER-PAY" / "existing.json").read_text(encoding="utf-8")
    )

    facts = stage_facts(project, case, run_id="test-r1")
    anchors = stage_anchors(project, case, facts, run_id="test-r1")
    concerns = stage_concerns(project, case, facts, anchors, run_id="test-r1")
    causes = stage_causes(project, case, facts, anchors, concerns, run_id="test-r1")
    paths = stage_paths(project, case, facts, anchors, concerns, causes, run_id="test-r1")
    generated = stage_generate(
        project, case, facts, anchors, concerns, causes, paths, run_id="test-r1"
    )

    # 1. Evidence gating: authentication is activated, permission is NOT activated
    concern_keys = {c["key"] for c in concerns["concerns"]}
    assert "actor.identity.authentication" in concern_keys
    assert "actor.identity.permission" not in concern_keys
    assert len(concerns["audit_matrix"]) == 6

    # 2. Loop sequential expansion generates both first-item and middle-item variants
    variants = {c.get("variant") for c in causes["causes"]}
    assert {"loop_first_item", "loop_middle_item"} <= variants

    # 3. Failure-site ordered effects: S6 reject MUST be local_persisted_waiting (funds NOT taken),
    # while S7 local write failure MUST be external_irreversible (funds ALREADY taken)
    s6_paths = [p for p in paths["paths"] if p["phase_step_id"] == "S6"]
    assert len(s6_paths) == 1
    assert s6_paths[0]["failure_impact_level"] == "local_persisted_waiting"
    s7_paths = [p for p in paths["paths"] if p["phase_step_id"] == "S7"]
    assert len(s7_paths) == 1
    assert s7_paths[0]["failure_impact_level"] == "external_irreversible"
    assert any(
        e["scope"] == "external" and not e["reversible"]
        for e in s7_paths[0]["committed_effects_before_failure"]
    )
    s7_scenarios = [s for s in generated["scenarios"] if s["phase_step_id"] == "S7"]
    s4_scenarios = [s for s in generated["scenarios"] if s["phase_step_id"] == "S4"]
    assert len(s7_scenarios) == 1 and len(s4_scenarios) == 1
    assert s7_scenarios[0]["id"] != s4_scenarios[0]["id"]
    assert s7_scenarios[0]["level"] == "L2"

    # 4. Safety guard blocks unsafe LLM suggestion on external_irreversible path
    guarded_paths = stage_paths(
        project,
        case,
        facts,
        anchors,
        concerns,
        causes,
        run_id="test-r1",
        llm=_UnsafeMockLlm(),
    )
    s7_guarded = [p for p in guarded_paths["paths"] if p["phase_step_id"] == "S7"][0]
    assert "safety_override" in s7_guarded
    assert "禁止重复扣款" in s7_guarded["recovery"]["value"]

    # 5. Stage 07 E vs G diff (no GT) + G freeze invariance when E changes
    gen_sha_before = sha256_bytes(canonical_json_bytes(generated))
    diff1 = stage_diff(generated, causes, existing, run_id="test-r1")
    assert diff1["summary"]["covered"] >= 3
    assert diff1["summary"]["new_candidate"] >= 5
    assert diff1["unmatched_exception_ids"] == []

    # Mutate E and verify G bytes/SHA-256 remain completely unaffected
    modified_existing = copy.deepcopy(existing)
    modified_existing["exceptions"] = modified_existing["exceptions"][:1]
    diff2 = stage_diff(generated, causes, modified_existing, run_id="test-r1")
    assert sha256_bytes(canonical_json_bytes(generated)) == gen_sha_before
    assert diff2["generated_sha256"] == diff1["generated_sha256"]
    assert diff2["summary"]["covered"] < diff1["summary"]["covered"]
