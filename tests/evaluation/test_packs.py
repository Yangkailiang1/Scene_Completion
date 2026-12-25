from shutil import copytree

import pytest

from evaluation.cli import evaluate, main, prepare
from scene_completion.common.io import ROOT, load_rows, read, write

P = "mini-mall"


def evidence(i, cid, kind="independent"):
    return dict(
        id=i,
        source_id=i,
        test_id="TC-" + i,
        case_id="UC-" + cid,
        step_id="RR-" + cid + "-REQ",
        kind=kind,
        condition="业务失败",
        expected="拒绝操作",
        refs=[i + "#L1"],
    )


@pytest.fixture
def batch(tmp_path):
    copytree(ROOT / "datasets" / P / "baseline", tmp_path / "datasets" / P / "baseline")
    folder = prepare(tmp_path, P, "baseline", "trial")
    write(folder / "e.jsonl", [evidence("a", "001"), evidence("b", "002", "input_validation")])
    write(
        folder / "gt.jsonl",
        [
            evidence("c", "003") | {"failure_subtype": "timeout"},
            evidence("d", "002", "input_validation"),
        ],
    )
    write(folder / "completion.json", dict(e_complete=True, gt_complete=True, alignment_complete=False))
    return folder


def decide(folder):
    p = folder / "packs"
    manifest = read(p / "manifest.json")
    for pid, part in manifest["packs"].items():
        rows = []
        for pair, x, y in read(p / part["path"])["pairs"]:
            refs = [(y if pair == "G_E" else x) + "#L1"]
            rows.append(
                dict(
                    pair=pair,
                    left_id=x,
                    right_id=y,
                    status="none",
                    reason="范围不同",
                    evidence_refs=refs,
                )
            )
        write(p / "decisions" / (pid + ".jsonl"), rows)
    return manifest


def test_partition_and_resume(tmp_path, batch):
    def run(cmd, **kw):
        return evaluate(tmp_path, P, "trial", cmd, **kw)

    before = run("candidates")
    assert "steps" in read(batch / "frozen.json")["scenarios"][0]
    assert run("pack")["automatic"] == 3
    payload = read(batch / "packs/units.json")["G"]
    assert len(payload) == 33
    assert all(
        "reason" in x
        and "response" in x
        and not ({"trigger", "outcomes", "steps", "case_name", "scenario_format"} & x.keys())
        for x in payload.values()
    )
    assert main(["check-packs", "--project", P, "--batch", "trial"], tmp_path) == 2
    m = decide(batch)
    assert (batch / "packs/cross_case.json").exists()
    all_keys = set(map(tuple, m["automatic"]))
    for pid in m["packs"]:
        assert run("merge", pack_id=pid) == run("merge", pack_id=pid)
    merged = load_rows(batch / "matches.jsonl")
    all_keys.update((d["pair"], d["left_id"], d["right_id"]) for d in merged)
    assert all_keys == {(d["pair"], d["left_id"], d["right_id"]) for d in before["pairs"]}
    assert run("check-packs")["missing"] == 0
    write(batch / "completion.json", read(batch / "completion.json") | dict(alignment_complete=True))
    scored = run("validate")
    dst = prepare(tmp_path, P, "baseline", "other")
    for file in ("e.jsonl", "gt.jsonl", "completion.json"):
        write(dst / file, load_rows(batch / file))
    assert evaluate(tmp_path, P, "other", "pack", reuse="trial")["missing"] == 0
    assert evaluate(tmp_path, P, "other", "validate") == scored
    # Exercise the original unpacked path with exactly the same judgments.
    (batch / "packs").rename(batch / "archived")
    assert run("validate") == scored


def test_conflicts_and_stale_packets(tmp_path, batch):
    def run(cmd):
        return evaluate(tmp_path, P, "trial", cmd)

    run("pack")
    m = decide(batch)
    f = batch / "packs/decisions" / (next(iter(m["packs"])) + ".jsonl")
    rows = load_rows(f)
    write(f, rows + rows)
    with pytest.raises(ValueError):
        run("merge")
    assert not load_rows(batch / "matches.jsonl")
    write(f, rows)
    run("merge")
    saved = (batch / "matches.jsonl").read_bytes()
    rows[0]["status"] = "full"
    write(f, rows)
    with pytest.raises(ValueError):
        run("merge")
    assert saved == (batch / "matches.jsonl").read_bytes()
    write(batch / "e.jsonl", [evidence("a", "001") | {"condition": "changed"}])
    with pytest.raises(ValueError):
        run("check-packs")


def test_cannot_certify_missing_or_tampered(tmp_path, batch):
    evaluate(tmp_path, P, "trial", "pack")
    write(batch / "completion.json", read(batch / "completion.json") | dict(alignment_complete=True))
    with pytest.raises(ValueError):
        evaluate(tmp_path, P, "trial", "score", "bad")
    write(batch / "packs/cross_case.json", {})
    with pytest.raises(ValueError):
        evaluate(tmp_path, P, "trial", "check-packs")


def test_reuse_only_unchanged_and_revisit_pending(tmp_path, batch):
    args = ["--project", P, "--batch", "trial"]
    assert main(["pack", *args], tmp_path) == 0
    m = decide(batch)
    f = batch / "packs/decisions" / (next(iter(m["packs"])) + ".jsonl")
    rows = load_rows(f)
    rows[0]["status"] = "pending"
    write(f, rows)
    assert main(["merge", *args], tmp_path) == 0
    assert main(["check-packs", *args], tmp_path) == 0
    assert evaluate(tmp_path, P, "trial", "check-packs")["pending"] == 1
    dst = prepare(tmp_path, P, "baseline", "next")
    for file in ("e.jsonl", "gt.jsonl"):
        write(dst / file, load_rows(batch / file))
    assert evaluate(tmp_path, P, "next", "pack", reuse="trial")["missing"] == 1
    rows[0].update(status="none", revision=2)
    write(f, rows)
    assert main(["merge", *args], tmp_path) == 0
    assert evaluate(tmp_path, P, "trial", "check-packs")["pending"] == 0
    changed = prepare(tmp_path, P, "baseline", "changed")
    write(changed / "gt.jsonl", load_rows(batch / "gt.jsonl"))
    e = load_rows(batch / "e.jsonl")
    e[0]["condition"] = "新条件"
    write(changed / "e.jsonl", e)
    summary = evaluate(tmp_path, P, "changed", "pack", reuse="trial")
    assert 0 < summary["missing"] < summary["manual"]
    assert all(x["right_id"] != "a" for x in load_rows(changed / "matches.jsonl"))
    assert all(
        read(log)["elapsed_ns"] > 0 for log in (tmp_path / "telemetry").glob("*/*/offline/*.json")
    )
