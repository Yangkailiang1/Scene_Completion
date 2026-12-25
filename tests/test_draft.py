from shutil import copytree

import pytest

from evaluation.cli import evaluate, prepare
from provenance.maps import archive
from rr_revision.draft import draft
from rr_revision.prepare import build
from scene_completion.common.io import ROOT, read, write
from scene_completion.engine import run
from workbench.discovery import Catalog


@pytest.fixture
def current(tmp_path):
    pid = "mini-mall"
    data = copytree(ROOT / "datasets" / pid, tmp_path / "datasets" / pid)
    dest = run(data / "input", tmp_path / "runs")
    folder = prepare(tmp_path, pid, dest.name, "draft")
    (folder / "gt.jsonl").unlink()
    write(folder / "completion.json", dict(e_complete=True, gt_complete=False, alignment_complete=True))
    write(
        folder / "e.jsonl",
        [
            dict(
                id="e",
                source_id="rr",
                case_id="UC-001",
                step_id="RR-001-REQ",
                kind="input_validation",
                condition="内容有误",
                expected="拒绝",
                refs=["rr#L12"],
            )
        ],
    )
    db = Catalog(tmp_path)
    return db, db.snapshot(pid, dest.name)


def test_auto_draft_and_edits(current):
    db, s = current
    f = draft(db, s, batch="draft")
    a = read(f)
    assert len(a["suggestions"]) == 32
    assert len(a["cases"]) == 5
    assert {n["step"] for n in a["suggestions"].values()} == {"R1前", "R1后"}
    bundle = build(db, s, a, batch="draft")
    assert sum(x["state"] == "proposed" for x in bundle["items"]) == 32
    next(iter(a["suggestions"].values()))["suggested_text"] = "edited"
    write(f, a)
    assert read(draft(db, s, batch="draft")) == a
    evaluate(db.root, s.project, "draft", "score", "v1")
    published = read(draft(db, s, eval_id="v1"))
    assert len(published["suggestions"]) == 32
    assert build(db, s, published, eval_id="v1")["locations"] == bundle["locations"]


def test_draft_stale_file_and_pending(current):
    db, s = current
    folder = db.root / "evaluation/data" / s.project / "draft"
    write(
        folder / "completion.json", dict(e_complete=False, gt_complete=False, alignment_complete=False)
    )
    result = read(draft(db, s, batch="draft"))
    assert all("conflict" in n for n in result["suggestions"].values())
    (db.folders[s.project] / "source/系统需求_spec.md").write_text("changed")
    with pytest.raises(ValueError):
        draft(db, s, batch="draft")


def test_only_unknown_allows_draft(current):
    db, s = current
    data = db.folders[s.project]
    project = read(data / "input/project.json")
    project["data_model"]["entities"][0]["isolated"] = "unknown"
    write(data / "input/project.json", project)
    (data / "provenance/project.json").unlink()
    dest = run(data / "input", db.root / "runs")
    archive(db.root, data, read(dest / "manifest.json"))
    folder = prepare(db.root, s.project, dest.name, "unknown")
    write(folder / "completion.json", dict(e_complete=True, gt_complete=False, alignment_complete=True))
    db.refresh()
    s = db.snapshot(s.project, dest.name)
    assert len(read(draft(db, s, batch="unknown"))["suggestions"]) == 31


def test_archived_trace_and_published_e(current):
    from fastapi.testclient import TestClient

    from workbench.api import create_app

    db, s = current
    archive(db.root, db.folders[s.project], s.manifest)
    evaluate(db.root, s.project, "draft", "score", "v1")
    source = db.folders[s.project] / "source/系统需求_spec.md"
    source.write_text("changed")
    root = f"/api/v1/projects/mini-mall/runs/{s.id}/scenarios/"
    with TestClient(create_app(db.root)) as client:

        def get(cid, template):
            sid = next(
                x["scenario_id"]
                for x in s.scenarios
                if x["case_id"] == cid and x["template_id"] == template
            )
            return client.get(root + sid + "/trace").json()["origins"]

        orig = get("UC-003", "unique")
        assert not orig["errors"]
        assert {x["line_start"] for x in orig["locations"]} >= {83, 29}
        assert "project.json#/constraints/0" in orig["direct"]
        assert "project.json#/constraints/1" not in orig["direct"]
        assert get("UC-001", "request_invalid")["existing"]["members"][0]["condition"] == "内容有误"
        archive_file = db.root / "provenance_snapshots" / s.project / s.id / "source/系统需求_spec.md"
        archive_file.write_text("invalid")
        assert get("UC-003", "unique")["errors"]


def test_two_originals_and_unlocated_step(current):
    from hashlib import sha256

    db, s = current
    d = db.folders[s.project]
    text = (d / "source/系统需求_spec.md").read_text()
    second = d / "source/part-two.md"
    second.write_text(text.replace("Mini商城系统需求规格说明", "第二册"))
    path = d / "provenance/cases/UC-005.json"
    m = read(path)
    m["documents"]["rr"].update(
        path="source/part-two.md", sha256=sha256(second.read_bytes()).hexdigest()
    )
    m["links"]["/steps/0"] = {"gap": "ambiguous"}
    write(path, m)
    a = read(draft(db, s, batch="draft"))
    assert len(a["files"]) == 2
    assert a["cases"]["UC-005"]["file"] == "source/part-two.md"
    bundle = build(db, s, a, batch="draft")
    assert {x["state"] for x in bundle["items"] if x["case_id"] == "UC-005"} == {"blocked"}
    assert all(x["state"] == "proposed" for x in bundle["items"] if x["case_id"] == "UC-003")
