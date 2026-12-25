from shutil import copytree

from fastapi.testclient import TestClient

from provenance.maps import archive
from scene_completion.common.io import ROOT, read, write
from scene_completion.engine import run
from workbench.api import create_app
from workbench.diff import LEGACY, compare, content_digest
from workbench.discovery import Catalog
from workbench.reviews import Book

MALL = ROOT / "datasets/mini-mall"
URL = "/api/v1/projects/mini-mall/runs/"
OLD = "20261225T045235-8a93b9e2"


def test_ssd_archive_and_counts(tmp_path):
    folder = copytree(MALL, tmp_path / "datasets/mini-mall")
    dest = run(folder / "input", tmp_path / "runs")
    archive(tmp_path, folder, read(dest / "manifest.json"))
    root = URL + dest.name
    doc = folder / "input/cases/UC-003.json"
    project = folder / "input/project.json"
    expected = read(doc)
    with TestClient(create_app(tmp_path)) as client:
        write(doc, dict(expected, name="其他版本"))
        write(project, {})
        data = client.get(root + "/cases/UC-003/ssd").json()
        assert data["case_name"] == expected["name"]
        assert data["entities"] == [dict(id="Product", name="商品")]
        assert data["actors"][0]["name"] == "商家"
        assert [x["step_label"] for x in data["interactions"]] == ["R1", "R3"]
        assert data["interactions"][0]["text"] == expected["steps"][0]["text"]
        case = client.get(root + "/progress").json()["cases"][2]
        assert (
            case["name"] == data["case_name"] and case["scenario_count"] == case["pending_count"] == 11
        )
        archived = tmp_path / "provenance_snapshots/mini-mall" / dest.name
        write(archived / "provenance/cases/UC-003.json", {})
        assert client.get(root + "/cases/UC-003/ssd").json()["interactions"][0]["step_label"] is None
        write(archived / "input/project.json", {})
        assert client.get(root + "/cases/UC-003/ssd").json()["entities"] == []
        write(doc, expected)
        write(archived / "input/cases/UC-003.json", {})
        assert client.get(root + "/cases/UC-003/ssd").json()["case_name"] == expected["name"]


def test_legacy_projection_and_inheritance(tmp_path):
    folder = copytree(MALL, tmp_path / "datasets/mini-mall")
    old = copytree(MALL / "baseline" / OLD, tmp_path / "runs" / OLD)
    dest = run(folder / "input", tmp_path / "runs")
    db = Catalog(tmp_path)
    a, b = (db.snapshot("mini-mall", r.name) for r in (old, dest))
    assert compare(a, b)["summary"]["unchanged"] == 33
    r = next(x for x in a.scenarios if x["template_id"] == "no_change")
    sid = r["scenario_id"]
    write(
        tmp_path / "reviews/mini-mall" / OLD / (sid + ".json"),
        dict(
            revision=1,
            run_id=OLD,
            status="passed",
            digest_version=LEGACY,
            content_digest=content_digest(r),
        ),
    )
    assert Book(db, b).all()[sid]["status"] == "passed"
    with TestClient(create_app(tmp_path)) as client:
        detail = client.get(URL + OLD + "/scenarios/" + sid).json()
        assert "steps" not in detail["scenario"]
        assert detail["display"] == b.by_id[sid]
        assert (
            client.get(URL + OLD + "/cases/UC-003/ssd").json()["interactions"][0]["step_label"] is None
        )
    c = folder / "input/cases/UC-003.json"
    inp = read(c)
    inp["steps"][0]["text"] = "实际修改了请求"
    write(c, inp)
    assert Book(db, b).all()[sid]["status"] == "pending"
    new = run(folder / "input", tmp_path / "runs")
    current = db.refresh().snapshot("mini-mall", new.name)
    assert any(x["scenario_id"] == sid and x["kind"] == "modified" for x in compare(b, current)["items"])


def test_partial_ssd(tmp_path):
    src = copytree(MALL / "input", tmp_path / "datasets/mini-mall/input")
    dest = run(src, tmp_path / "runs", case="UC-003", until=1)
    with TestClient(create_app(tmp_path)) as client:
        base = URL + dest.name + "/cases/"
        view = client.get(base + "UC-003/ssd").json()
        assert not view["stage_07_ready"] and len(view["interactions"]) == 2
        assert client.get(base + "UC-001/ssd").status_code == 409
        assert client.get(base + "fake/ssd").status_code == 404
