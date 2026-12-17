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


def test_upstream_non_payment_contract_and_trace(tmp_path):
    from scene_completion.workflow.rr_single.trace import build_trace

    project = dict(
        version="rr-single-v1",
        project_id="P",
        kind="project",
        participants=[
            dict(id=k, name=k, kind=v, source_ids=["R"])
            for k, v in [("SYS", "system"), ("DEV", "external_actor"), ("REG", "external_service")]
        ],
        sources=[dict(id="R", document="rr", layer="RR", location="L1")],
        shared_context=[dict(id="draft", text="仅草稿（DRAFT）允许发布。", source_ids=["R"])],
    )

    def request(i, a, b):
        return dict(
            id=i,
            sender=a,
            receiver=b,
            operation="发布",
            kind="interaction",
            direction="request",
            parent_id=None,
            data=[],
            source_ids=["S"],
        )

    initial = request("I", "DEV", "SYS")
    initial["data"] = [dict(id="copies", name="份数", type="integer", required=True)]
    reply = request("R", "REG", "SYS")
    reply.update(
        direction="return",
        parent_id="Q",
        data=[dict(id="result", name="受理", constraints=["ACCEPTED 或 REJECTED"])],
    )
    case = dict(
        version="rr-single-v1",
        project_id="P",
        kind="case",
        case_id="UC",
        name="提交发布申请",
        steps=[
            initial,
            dict(
                id="V",
                executor="SYS",
                kind="action",
                operation="检查参数",
                request_id="I",
                source_ids=["S"],
            ),
            dict(
                id="A",
                executor="SYS",
                kind="action",
                operation="检查发布资格",
                request_id="I",
                source_ids=["S"],
            ),
            request("Q", "SYS", "REG"),
            reply,
        ],
        shared_context_ids=["draft"],
        sources=[dict(id="S", document="rr", layer="RR", location="L2")],
    )
    assert validate_contract(project, case)["valid"]
    inputs = tmp_path / "cases" / "UC"
    inputs.mkdir(parents=True)
    (tmp_path / "project.json").write_bytes(canonical_json_bytes(project))
    (inputs / "case.json").write_bytes(canonical_json_bytes(case))
    (inputs / "existing.json").write_text("invalid", encoding="utf-8")
    assert validate_input_dir(tmp_path, "UC", include_existing=False)["valid"]
    docs = {"project": project, "case": case}
    for k, fn in [
        ("facts", stage_facts),
        ("anchors", stage_anchors),
        ("concerns", stage_concerns),
        ("causes", stage_causes),
        ("paths", stage_paths),
        ("generated", stage_generate),
    ]:
        docs[k] = fn(*docs.values(), run_id="regression")
    assert len(docs["generated"]["scenarios"]) == 3
    assert "REJECTED" in str(docs["causes"]) and "DRAFT" in str(docs["causes"])
    assert not any(w in str(docs) for w in ("支付", "payStatus", "订单", "优惠券"))
    trace = build_trace(docs)
    ids = {r["record_type"] + ":" + r["record_id"] for r in trace["records"]}
    assert all(ref in ids for r in trace["records"] for ref in r["input_refs"])
    assert any({"step:I", "step:V"} <= set(r["input_refs"]) for r in trace["records"])
    # No aggregation when only state differs.
    docs.pop("generated")
    docs["paths"]["paths"][1]["state"] = {"value": "状态待确认"}
    assert len(stage_generate(*docs.values(), run_id="regression")["scenarios"]) == 4
    initial["data"] = []
    facts = stage_facts(project, case, run_id="no-fields")
    assert any(f["operator"] == "validation" for f in facts["facts"])


def test_failure_usage_and_no_cross_project_fallback(tmp_path):
    import pytest

    from scene_completion.workflow.rr_single.llm_helper import EcnuJsonRunner

    class BrokenJson:
        def post(self, *args):
            return {"choices": [{"message": {"content": "{broken"}}], "usage": {"total_tokens": 17}}

    runner = EcnuJsonRunner(client=BrokenJson())
    with pytest.raises(ValueError):
        extract_from_spec(FOOD_SPEC_DIR, "UNKNOWN", tmp_path, llm=runner)
    assert not runner.calls
    meta = extract_from_spec(FOOD_SPEC_DIR, "UC-ORDER-PAY", tmp_path, llm=runner)
    assert meta["extraction_mode"] == "baseline-fallback"
    stats = runner.summary()
    assert stats["failed"] == stats["fallbacks"] == 1
    assert stats["total_tokens"] == 17 and stats["adopted"] == 0
