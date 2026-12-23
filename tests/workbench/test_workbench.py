from shutil import copytree
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from scene_completion.common.io import FILES, ROOT, read, write
from scene_completion.engine import run
from workbench.api import create_app
from workbench.cli import main
from workbench.diff import compare, content_digest
from workbench.discovery import Catalog, files
from workbench.reviews import Book, Review
from workbench.storage import Error

PROJECT = "mini-mall"
URL = "/api/v1/projects/" + PROJECT


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "datasets" / PROJECT
    for name in ("input", "baseline"):
        copytree(ROOT / "datasets" / PROJECT / name, folder / name)
    dest = run(folder / "input", tmp_path / "runs")
    return tmp_path, folder / "input", dest


def test_live_progress_trace_and_cli(data, tmp_path):
    root, inp, dest = data
    with TestClient(create_app(root)) as c:
        live = c.get(URL + "/live")
        assert live.json()["latest_complete"] == dest.name and len(live.json()["ready"]) == 5
        assert c.get(URL + "/live", headers={"If-None-Match": live.headers["etag"]}).status_code == 304
        assert c.get(URL + "/baselines").json()[0]["valid"]
        r = URL + "/runs/" + dest.name
        assert c.get(r + "/progress").json()["committed"] == 35
        stats = c.get(r + "/stats").json()
        assert [f["count"] for f in stats["funnel"]] == [10, 45, 90, 33, 33, 33, 33]
        assert stats["validation_source"]["interface"]["count"] == 5
        assert c.get(r + "/diff").json()["summary"]["unchanged"] == 33
        a = c.get(r + "/scenarios?case_id=UC-003&template_id=request_invalid").json()
        assert a["matched"] == 1
        path = r + "/scenarios/" + a["items"][0]["scenario_id"]
        t = c.get(path + "/trace").json()
        assert not t["absent"] and t["evidence"] and all("value" in v for v in t["evidence"].values())
        write(inp / "project.json", {})
        assert any("error" in v for v in c.get(path + "/trace").json()["evidence"].values())
        assert c.get(r + "/evaluations").json() == []
    for cmd in ("diff", "stats", "review_digest"):
        out = root / "exports" / (cmd + ".json")
        assert main([cmd, "--project", PROJECT, "--run", dest.name, "--out", str(out)], root) == 0
        assert read(out)


def test_write_review_and_missed(data):
    root, inp, dest = data
    before = files(dest)
    with TestClient(create_app(root)) as c:
        r = URL + "/runs/" + dest.name
        sid = c.get(r + "/scenarios").json()["items"][0]["scenario_id"]
        path = "/scenarios/" + sid + "/review"
        body = dict(status="false_positive", revision=0, note="复查", issue_category="mapping")
        assert c.put(URL + "/runs/baseline" + path, json=body).status_code == 403
        assert c.put(r + path, json=body, headers={"origin": "https://example.com"}).status_code == 403
        assert c.put(r + path, json=body).json()["revision"] == 1
        assert c.put(r + path, json=body | dict(note="冲突")).status_code == 409
        d = c.get(r + "/cases/UC-003/stages/03?status=skipped").json()["items"][0]
        missed = dict(
            revision=0,
            expected_concern="权限",
            expected_exception="漏报",
            **{k: d[k] for k in ("case_id", "step_id", "decision_id")},
        )
        url = r + "/missing/" + str(uuid4())
        assert c.put(url, json=missed | dict(case_id="UC-004")).status_code == 422
        for _ in range(2):
            assert c.put(url, json=missed).json()["revision"] == 1
        assert c.get(r + "/issues").json()["total"] == 2
        digest = c.get(r + "/review_digest").json()
        assert len(digest["items"]) == 2 and digest["evidence"]
        assert digest["items"][1]["absent"] == ["4", "5", "6", "7"]
        assert c.put(url, json=missed | dict(revision=1, status="withdrawn")).status_code == 200
        assert c.get(r + "/stats").json()["reviews"]["missing"] == 0
        assert files(dest) == before


def test_partial_and_stale(data):
    root, inp, dest = data
    p = run(inp, root / "runs" / "customer", case="UC-003", until=4)
    db = Catalog(root)
    assert db.live(PROJECT)["latest_complete"] == dest.name
    part = db.snapshot(PROJECT, p.name)
    assert part.progress()["committed"] == part.progress()["planned"] == 4
    assert part.progress()["cases"][0]["state"] == "excluded"
    with pytest.raises(Error):
        compare(db.snapshot(PROJECT, dest.name), part)
    new = run(inp, root / "runs", case="UC-003")
    assert compare(db.snapshot(PROJECT, dest.name), db.refresh().snapshot(PROJECT, new.name))[
        "summary"
    ] == dict(added=0, removed=0, modified=0, unchanged=11)
    write(p / "cases" / "UC-003" / FILES[3], [])
    assert db.snapshot(PROJECT, p.name).stale


def test_diff_inheritance(data):
    root, inp, dest = data
    db = Catalog(root)
    a = db.snapshot(PROJECT, dest.name)
    first, second, third = list(a.by_id)[:3]
    old = Book(db, a)
    for key in (first, second):
        old.save(key, Review(status="passed", revision=0))
    new = run(inp, root / "runs")
    b = db.refresh().snapshot(PROJECT, new.name)
    book = Book(db, b)
    assert book.all()[first]["origin"] == "inherited"
    book.save(second, Review(status="pending", revision=0))
    old.save(first, Review(status="uncertain", revision=1))
    assert book.all()[first]["status"] == "passed" and book.all()[second]["status"] == "pending"
    b.by_id[second] = b.by_id[second] | dict(response="变更")
    b.by_id["new"] = b.by_id.pop(third) | dict(scenario_id="new")
    assert compare(a, b)["summary"] == dict(added=1, removed=1, modified=1, unchanged=31)
    r = a.by_id[first]
    assert content_digest(r) == content_digest(r | dict(decision_ids=[]))


def test_conflict_and_links(data):
    root, inp, dest = data
    other = copytree(dest, root / "runs" / "x" / dest.name)
    assert len(Catalog(root).ids(PROJECT)) == 1
    write(other / "checkpoint.json", {})
    db = Catalog(root)
    assert not db.ids(PROJECT) and db.warnings
    (root / "reviews").symlink_to(inp, target_is_directory=True)
    with pytest.raises(Error):
        Book(db, db.snapshot(PROJECT, "baseline"))
