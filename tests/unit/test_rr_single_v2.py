"""Acceptance tests for the v2 upstream contract. No live model access."""

import json
from pathlib import Path

import pytest

from scene_completion.workflow.rr_single import rr_v2 as v2
from scene_completion.workflow.rr_single import stages
from scene_completion.workflow.rr_single.trace import build_trace
from scene_completion.workflow.rr_single.validate import validate_contract

ROOT = Path(__file__).resolve().parents[2] / "examples" / "rr-single-v2"


def load(folder, cid):
    root = ROOT / folder
    return tuple(
        json.loads(p.read_text(encoding="utf-8"))
        for p in (root / "project.json", root / "cases" / cid / "case.json")
    )


def run(project, case, llm=None):
    assert validate_contract(project, case)["valid"]
    docs = dict(project=project, case=case)
    for name, fn in [
        ("facts", stages.stage_facts),
        ("anchors", stages.stage_anchors),
        ("concerns", stages.stage_concerns),
        ("causes", stages.stage_causes),
        ("paths", stages.stage_paths),
        ("generated", stages.stage_generate),
    ]:
        kwargs = {"llm": llm} if name in ("facts", "paths") else {}
        docs[name] = fn(*docs.values(), run_id="unit", **kwargs)
    return docs


class Review:
    model_name = "ecnu-max"

    def __init__(self, quote="", source="", fail=False):
        self.calls = []
        self.quote = quote
        self.source = source
        self.fail = fail

    def ask_json(self, stage, task, payload):
        self.last_call_id = stage + "-1"
        self.calls.append(dict(id=self.last_call_id, stage=stage, status="success"))
        if self.fail:
            raise TimeoutError
        return {
            "answers": [
                dict(
                    id=q["id"],
                    choice=0,
                    status="supported",
                    quote=self.quote,
                    source_id=self.source,
                )
                for q in payload["questions"]
            ]
        }


@pytest.mark.parametrize(
    "path", sorted(ROOT.glob("*/cases/*/case.json")), ids=lambda p: p.parent.name
)
def test_examples_and_complete_trace(path):
    d = run(*load(path.parents[2].name, path.parent.name))
    records = build_trace(d)["records"]
    keys = [f"{r['record_type']}:{r['record_id']}" for r in records]
    assert len(set(keys)) == len(keys)
    assert all(ref in keys for r in records for ref in r["input_refs"])
    assert len(d["concerns"]["audit_matrix"]) == 13
    assert d["generated"]["scenarios"]
    if path.parent.name != "UC-ORDER-PAY":
        assert "微信支付" not in json.dumps(d, ensure_ascii=False)


def test_food_structured_negative_guards_and_effect_boundaries():
    llm = Review()
    d = run(*load("food", "UC-ORDER-PAY"), llm)
    assert not llm.calls
    causes = d["causes"]["causes"]
    assert {t["variant"] for t in causes if t["subject"] == "inventory"} == {"first", "middle"}
    assert all(
        t["guard"] for t in causes if t["subject"] in ("Coupon", "优惠券状态", "订单商品总价")
    )
    assert all(t["guard"] == "payStatus = SUCCESS" for t in causes if t["phase_step_id"] == "S7")
    assert {t["concern_key"] for t in causes if t["event"] == "unavailable"} == {v2.AVAIL}
    assert v2.PERM not in {t["concern_key"] for t in causes}
    assert any("items.quantity < 1 或 items.quantity > 99" in t["condition"] for t in causes)
    paths = d["paths"]["paths"]
    assert all(
        p["failure_impact_level"] == "external_confirmed"
        for p in paths
        if p["phase_step_id"] == "S7"
    )
    assert all(
        p["failure_impact_level"] != "external_confirmed"
        for p in paths
        if p["phase_step_id"] == "S6"
    )
    group = d["generated"]["scenarios"][1]
    assert len(group["cause_ids"]) == 17
    paths[2]["state"]["value"] = "已持久化"
    altered = stages.stage_generate(*list(d.values())[:-1], run_id="unit")
    assert len(altered["scenarios"]) == len(d["generated"]["scenarios"]) + 1


def test_blog_state_reachability_and_e_isolation():
    auto = run(*load("blog", "BLOG-AUTO"))
    draft = next(f for f in auto["facts"]["facts"] if f["subject"] == "博客状态")
    assert draft["states_before"] == ["DRAFT"] and not draft["key"]
    assert any(
        t["subject"] == "Blog" and t["phase_step_id"] == "S2" and t["event"] == "execution"
        for t in auto["causes"]["causes"]
    )
    manual = run(*load("blog", "BLOG-MANUAL"))
    e = json.loads((ROOT / "blog/cases/BLOG-MANUAL/existing.json").read_text(encoding="utf-8"))
    g = manual["generated"]
    frozen = v2.stable(g)

    def diff():
        return stages.stage_diff(g, manual["causes"], e, run_id="unit")

    assert diff()["summary"]["covered"] == 1
    del e["exceptions"][0]["handling"]["state"]
    assert diff()["summary"]["partial"] == 1
    e["exceptions"] = []
    assert diff()["summary"]["new_candidate"] == 6
    assert v2.stable(g) == frozen


@pytest.mark.parametrize("llm", [None, Review("捏造", "R9"), Review(fail=True)])
def test_uncertain_executor_not_silently_assumed(llm):
    d = run(*load("blog", "BLOG-UNKNOWN"), llm)
    assert d["generated"]["pending"]
    assert not any(c["key"] == v2.PRE for c in d["concerns"]["concerns"])


def test_evidence_limited_review_and_adoption():
    p, c = load("blog", "BLOG-UNKNOWN")
    c["sources"][-1]["quote"] = "作者必须自行撤回"
    llm = Review("作者必须自行撤回", "R9")
    d = run(p, c, llm)
    assert len(llm.calls) == 1
    assert any(f["method"] == "model" and f["key"] == v2.PRE for f in d["facts"]["facts"])
    assert build_trace(dict(d, run_meta={"calls": llm.calls}))["usage"]["adopted"] == 1
    c["reviews"] = [
        dict(
            id="policy",
            step_id="S3",
            question="是否适用于写入失败？",
            source_ids=["R9"],
            alternatives=[
                dict(
                    id="hold",
                    step_id="S3",
                    event="execution",
                    source_ids=["R9"],
                    handling=dict(recovery="核对版本"),
                )
            ],
        )
    ]
    c["sources"][-1]["quote"] = "写入失败请核对版本"
    model = Review("写入失败请核对版本", "R9")
    d = run(p, c, model)
    assert len(model.calls) == 1 and model.calls[0]["stage"].startswith("05")
    assert d["paths"]["paths"][-1]["recovery"]["value"] == "核对版本"


def test_contract_gates():
    p, c = load("food", "UC-ORDER-PAY")
    p["participants"][-1]["kind"] = "internal_component"
    assert not validate_contract(p, c)["valid"]
    p, c = load("food", "UC-ORDER-PAY")
    c["effects"][1]["guard_id"] = "missing"
    assert not validate_contract(p, c)["valid"]
    p, c = load("blog", "BLOG-AUTO")
    c["effects"][0]["can_fail"] = False
    assert not any(t["phase_step_id"] == "S2" for t in run(p, c)["causes"]["causes"])


def test_semantic_comparison_never_rewrites_g():
    d = run(*load("blog", "BLOG-MANUAL"))
    g = d["generated"]
    frozen = v2.stable(g)
    e = json.loads((ROOT / "blog/cases/BLOG-MANUAL/existing.json").read_text(encoding="utf-8"))
    del e["exceptions"][0]["operator"]
    model = Review("手动模式下已发布博客直接修改时", "R10")
    diff = stages.stage_diff(g, d["causes"], e, run_id="unit", llm=model)
    assert len(model.calls) == 1 and model.calls[0]["stage"].startswith("07")
    assert diff["summary"]["covered"] == 1
    assert v2.stable(g) == frozen


def test_multi_case_publish_preserves_individual_traces(tmp_path):
    from scene_completion.workflow.rr_single.publisher import publish_to_workbench

    for mode in ("AUTO", "MANUAL", "UNKNOWN"):
        cid = "BLOG-" + mode
        d = run(*load("blog", cid))
        output = tmp_path / "runs" / cid
        output.mkdir(parents=True)
        for idx, (kind, doc) in enumerate(list(d.items())[2:], 1):
            (output / f"{idx:02}-{kind}.json").write_bytes(v2.stable(doc))
        (output / "run-meta.json").write_text('{"mode":"rule-only","calls":[]}', encoding="utf-8")
    project = publish_to_workbench(
        data_dir=tmp_path / "work",
        project_name="blog",
        input_dir=ROOT / "blog",
        run_dir=tmp_path / "runs",
        case_id="all",
        model_summary={},
    )
    folder = tmp_path / "work" / project["id"] / "rr-single"
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    assert len(index["cases"]) == 3
    for row in index["cases"]:
        assert (folder / row["case_id"] / "trace.json").is_file()
        assert row["model_summary"]["calls"] == []
