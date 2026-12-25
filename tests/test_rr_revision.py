from hashlib import sha256
from shutil import copytree

import pytest
from fastapi.testclient import TestClient

from evaluation.cli import evaluate, prepare
from rr_revision.markdown import locate, render
from rr_revision.prepare import build
from rr_revision.store import Editions
from scene_completion.common.io import ROOT, load_rows, read, write
from scene_completion.engine import run
from workbench.api import create_app
from workbench.discovery import Catalog
from workbench.storage import Error


@pytest.fixture
def example(tmp_path):
    d = tmp_path / "datasets" / "mini-mall"
    inp = copytree(ROOT / "datasets/mini-mall/input", d / "input")
    dest = run(inp, tmp_path / "runs")
    f = prepare(tmp_path, "mini-mall", dest.name, "test")
    g = read(f / "frozen.json")["scenarios"]
    write(f / "completion.json", dict(e_complete=True, gt_complete=False, alignment_complete=True))
    (f / "gt.jsonl").unlink()
    r = next(x for x in g if x["template_id"] == "request_invalid")
    write(
        f / "e.jsonl",
        [
            dict(
                id="e",
                source_id="s",
                case_id=r["case_id"],
                step_id=r["step_id"],
                kind="input_validation",
                condition="参数错误",
                expected="失败",
                refs=["spec#L1"],
            )
        ],
    )
    a = {"files": {}, "cases": {}, "suggestions": {}}
    for n, doc in enumerate(
        [
            "## UC-001\n### 异常流\n* 已有\n\n### 后文\n## UC-002\n原文\n## 附录\n",
            "## UC-003\n### 异常场景\n1. 原文\n## UC-004\n## UC-005\n",
        ]
    ):
        rel = f"source/{n}.md"
        path = d / rel
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(doc.replace("\n", "\r\n").encode())
        a["files"][rel] = sha256(path.read_bytes()).hexdigest()
    for x in g:
        cid = x["case_id"]
        a["cases"][cid] = dict(file="source/" + ("0" if cid < "UC-003" else "1") + ".md", heading=cid)
        a["suggestions"][x["scenario_id"]] = dict(step="R1", suggested_text="R1 " + x["reason"])
        if x["template_id"] == "empty_list":
            a["suggestions"][x["scenario_id"]]["conflict"] = "空列表为正常结果"
    db = Catalog(tmp_path)
    s = db.snapshot("mini-mall", dest.name)
    return Editions(db, s), a, f


def proposed(ed, a):
    return build(ed.db, ed.s, a, batch="test")


def test_e_only_and_published(example):
    ed, a, f = example
    b = proposed(ed, a)
    assert sum(x["state"] == "covered" for x in b["items"]) == 1
    assert sum(x["state"] == "blocked" for x in b["items"]) == 1
    write(f / "gt.jsonl", [])
    evaluate(ed.db.root, "mini-mall", "test", "score", "pub")
    published = build(ed.db, ed.s, a, eval_id="pub")
    assert published["items"] == b["items"]
    write(f / "completion.json", dict(e_complete=True, gt_complete=False, alignment_complete=False))
    assert all(x["state"] != "proposed" for x in proposed(ed, a)["items"])
    write(f / "frozen.json", {})
    with pytest.raises(Error):
        proposed(ed, a)


def test_edit_decisions_and_download(example):
    ed, a, f = example
    before = (ed.s.path / "07_scenarios.json").read_bytes()
    b = proposed(ed, a)
    v, r = ed.publish(b)
    assert ed.publish(b) == (v, r)
    p, _ = ed.release(v)
    for key, checksum in a["files"].items():
        assert sha256((p / "accepted" / key).read_bytes()).hexdigest() == checksum
    assert "建议新增" in (p / "review/source/0.md").read_text()
    with TestClient(create_app(ed.db.root)) as client:
        base = f"/api/v1/projects/mini-mall/runs/{ed.s.id}/rr-revisions"
        assert client.get(base).json()["latest"]["counts"]["covered"] == 1
        base += "/" + v
        for n in range(1, 4):
            cid = f"UC-00{n}"
            details = client.get(base + "/cases/" + cid).json()
            row = next(x for x in details["items"] if x["status"] == "pending")
            url = base + "/suggestions/" + row["suggestion_id"]
            body = dict(
                status="accepted",
                revision=0,
                suggestion_digest=row["suggestion_digest"],
                edited_text=f"修改{n}",
            )
            assert client.put(url, json=body | dict(edited_text=" ")).status_code == 422
            assert client.put(url, json=body).status_code == 200
            assert client.put(url, json=body).status_code == 409
        p, m = ed.release(v)
        text = (p / "accepted/source/0.md").read_text()
        assert "* 修改1" in text and text.index("### 补充异常分支\n- 修改2") < text.index("## 附录")
        assert ">" not in text and "建议新增" not in text
        assert (p / "accepted/source/1.md").read_bytes().count(b"\r\n2. ") == 1
        changes = load_rows(p / "changes.jsonl")
        assert (
            next(x for x in changes if x["final_text"] == "修改3")["suggested_text"]
            == row["suggested_text"]
        )
        assert (
            client.get(
                base + "/exports", params=dict(release=m["release"], file="accepted/source/0.md")
            ).content
            == (p / "accepted/source/0.md").read_bytes()
        )
        assert (
            client.get(
                base + "/exports", params=dict(release=m["release"], file="../bundle.json")
            ).status_code
            == 404
        )
        assert client.put(url, json=body | dict(status="rejected", revision=1)).is_success
        assert client.put(
            url, json=body | dict(status="pending", revision=2, edited_text=None)
        ).is_success
        assert "修改3" not in (ed.release(v)[0] / "accepted/source/1.md").read_text()
        assert len(ed.ledger(v)[row["suggestion_id"]]) == 3
        assert (ed.s.path / "07_scenarios.json").read_bytes() == before
        (ed.db.folders["mini-mall"] / "source/1.md").write_text("变化")
        assert client.put(url, json=body | dict(revision=3)).status_code == 409


def test_duplicate_and_fences():
    doc = "## One\n~~~\n## One\n### 异常流\n~~~\n## Other"
    loc = locate(doc, {"heading": "One", "file": "x.md"})
    assert loc["insert"] == 5
    assert "### 补充异常分支\n- 测试\n## Other" in render(
        doc, [(loc, [dict(status="accepted", suggested_text="测试", edited_text=None)])], False
    )
    with pytest.raises(Error):
        locate(doc + "\n## One", {"heading": "One", "file": "x.md"})


def test_new_run_inherits_only_same_text(example):
    ed, a, f = example
    b = proposed(ed, a)
    v, _ = ed.publish(b)
    row = next(x for x in b["items"] if x["state"] == "proposed")
    key = row["suggestion_id"]
    ed.save(
        v,
        key,
        dict(
            status="accepted", revision=0, edited_text="采纳", suggestion_digest=row["suggestion_digest"]
        ),
    )
    root = ed.db.root
    d = run(root / "datasets/mini-mall/input", root / "runs")
    prepare(root, "mini-mall", d.name, "second")
    folder = f.parent / "second"
    for name in ["completion.json", "e.jsonl"]:
        write(folder / name, load_rows(f / name))
    other = Editions(ed.db, ed.db.refresh().snapshot("mini-mall", d.name))
    v2, _ = other.publish(build(ed.db, other.s, a, batch="second"))
    assert other.ledger(v2)[key][-1]["edited_text"] == "采纳"
    a["suggestions"][row["scenario_ids"][0]]["suggested_text"] = "新文"
    v3, _ = other.publish(build(ed.db, other.s, a, batch="second"))
    assert key not in other.ledger(v3)
    with pytest.raises(Error):
        other.save(
            v2, key, dict(status="rejected", revision=0, suggestion_digest=row["suggestion_digest"])
        )


def test_retry_after_export_failure(example, monkeypatch):
    ed, a, f = example
    b = proposed(ed, a)
    version, _ = ed.publish(b)
    row = next(x for x in b["items"] if x["state"] == "proposed")

    def fail(*args):
        raise OSError("export unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(ed, "export", fail)
        saved = ed.save(
            version,
            row["suggestion_id"],
            dict(status="accepted", revision=0, suggestion_digest=row["suggestion_digest"]),
        )
        assert saved["export_error"]
        with pytest.raises(Error):
            ed.release(version)
    r = ed.export(version)
    assert ed.release(version)[1]["release"] == r
    assert ed.info(version)["counts"]["accepted"] == 1


def test_pending_and_unsafe_source(example):
    ed, a, f = example
    row = next(r for r in ed.s.scenarios if r["template_id"] == "unsaved_exit")
    raw = load_rows(f / "e.jsonl")
    raw.append(raw[0] | dict(id="unfinished", kind="independent", condition="退出时未保存"))
    write(f / "e.jsonl", raw)
    write(
        f / "matches.jsonl",
        [
            dict(
                pair="G_E",
                left_id=row["scenario_id"],
                right_id="unfinished",
                status="pending",
                reason="待确认",
                evidence_refs=["spec#L1"],
            )
        ],
    )
    b = proposed(ed, a)
    assert next(i["state"] for i in b["items"] if row["scenario_id"] in i["scenario_ids"]) == "blocked"
    a["files"]["../outside.md"] = "x"
    with pytest.raises(Error):
        proposed(ed, a)


def test_windows_export_budget_and_download(example, capsys):
    from pathlib import PureWindowsPath
    from urllib.parse import unquote

    from rr_revision.__main__ import main
    from scene_completion.common.paths import io_path, units, walk

    ed, a, _ = example
    original = "source/0.md"
    long = "source/" + ("业务设计/需求规格/" * 25) + "用户场景.md"
    data = (ed.db.root / "datasets/mini-mall" / original).read_bytes()
    source = ed.db.root / "datasets/mini-mall" / long
    io_path(source.parent).mkdir(parents=True)
    io_path(source).write_bytes(data)
    a["files"][long] = a["files"].pop(original)
    for item in a["cases"].values():
        if item["file"] == original:
            item["file"] = long
    v, r = ed.publish(proposed(ed, a))
    p, m = ed.release(v)
    assert (p.parent.name, p.name) == (v[:8], r[:8])
    assert len(v) == len(r) == 64
    assert read(p.parent / "bundle.json")["version"] == v
    assert (m["version"], m["release"]) == (v, r)
    old = ed.path / v / "releases" / r
    assert units(old) - units(p) > 120
    # 125 UTF-16 units before the fixed project-relative portion of every output.
    root = PureWindowsPath("C:\\" + "内网环境\\" * 24 + "V2")
    assert units(root) == 125
    files = [f.relative_to(ed.db.root) for f in walk(ed.path) if io_path(f).is_file()]
    assert max(units(root / f) for f in files) < 220
    assert {f.relative_to(p).as_posix() for f in walk(p) if io_path(f).is_file()} == set(m["sha256"]) | {
        "manifest.json"
    }
    assert (
        main(
            [
                "export",
                "--root",
                str(ed.db.root),
                "--project",
                ed.s.project,
                "--run",
                ed.s.id,
                "--version",
                v,
            ]
        )
        == 0
    )
    assert capsys.readouterr().out.strip() == str(p)
    alias = next(k for k, x in m["source_paths"].items() if x == long)
    assert "/" not in alias and alias.endswith(".md")
    assert long in m["files"]
    with TestClient(create_app(ed.db.root)) as client:
        url = f"/api/v1/projects/mini-mall/runs/{ed.s.id}/rr-revisions/{v}/exports"
        for name in m["sha256"]:
            response = client.get(url, params={"release": r, "file": name})
            assert response.status_code == 200
            assert units(unquote(response.headers["content-disposition"].split("''")[-1])) <= 72
            if name == "accepted/" + alias:
                assert response.content == data
        (p / "accepted" / alias).write_bytes(b"tampered")
        assert client.get(url, params={"release": r, "file": "accepted/" + alias}).status_code == 409


def test_legacy_release_and_digest_checks(example):
    from scene_completion.common.paths import io_path

    ed, a, _ = example
    bundle = proposed(ed, a)
    v, r = ed.publish(bundle)
    p, m = ed.release(v)
    # The previous on-disk layout used full identifiers without an embedded version.
    old = ed.path / v / "releases" / r
    io_path(old.parent).mkdir(parents=True)
    write(old.parent.parent / "bundle.json", bundle)
    io_path(p).rename(io_path(old))
    (p.parent / "bundle.json").unlink()
    p.parent.rmdir()
    assert ed.versions() == [v] and ed.read(v) == bundle
    assert ed.release(v) == (old, m) and ed.publish(bundle) == (v, r)
    write(old / "manifest.json", m | {"version": v[:8] + "0" * 56})
    with pytest.raises(Error):
        ed.release(v)


def test_bundle_short_prefix_is_not_integrity_check(example):
    ed, a, _ = example
    v, _ = ed.publish(proposed(ed, a))
    path = ed.path / v[:8] / "bundle.json"
    write(path, read(path) | {"version": v[:8] + "0" * 56})
    with pytest.raises(Error, match="建议集校验失败"):
        ed.read(v)


def test_retry_legacy_winerror_206_preserves_ledger(example):
    ed, a, _ = example
    bundle = proposed(ed, a)
    from scene_completion.common.io import digest

    version = digest(bundle)
    old = ed.path / version / "bundle.json"
    write(old, bundle)
    decision = next(x for x in bundle["items"] if x["state"] == "proposed")
    ledger = {decision["suggestion_id"]: [dict(status="accepted", edited_text="用户确认", revision=1)]}
    write(ed.history / (version + ".json"), ledger)
    assert ed.export(version) == digest(ledger)
    compact, manifest = ed.release(version)
    assert compact.parent.name == version[:8] and compact.name == digest(ledger)[:8]
    assert ed.resolve_version(compact.parent.name) == version
    assert read(old) == bundle and ed.versions() == [version]
    assert ed.ledger(version) == ledger and manifest["version"] == version
    assert any("用户确认" in f.read_text(encoding="utf-8") for f in (compact / "accepted").rglob("*.md"))
