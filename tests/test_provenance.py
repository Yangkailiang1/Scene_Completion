from hashlib import sha256
from shutil import copytree

import pytest
from openpyxl import Workbook

from evaluation.cli import prepare
from observability.run import main
from provenance.maps import SCHEMA, inspect_maps
from provenance.sources import excerpt
from scene_completion.common.io import FILES, ROOT, load_rows, read, write
from scene_completion.engine import run, verify
from workbench.discovery import Catalog

MALL = ROOT / "datasets/mini-mall"


def test_unknown_is_non_blocking(tmp_path):
    folder = copytree(MALL / "input", tmp_path / "datasets/mini-mall/input")
    p = read(folder / "project.json")
    p["data_model"]["entities"][0]["isolated"] = "unknown"
    write(folder / "project.json", p)
    dest = run(folder, tmp_path / "runs")
    assert verify(folder, dest) == 31
    s = Catalog(tmp_path).snapshot("mini-mall", dest.name)
    assert s.output["complete"]
    assert [x["operation"] for x in s.isolation_gaps] == ["U", "D"]
    assert not any(x["concern"] == "horizontal" for x in s.scenarios)
    assert all(
        d["status"] == "skipped"
        for cid in ("UC-001", "UC-002", "UC-005")
        for d in s.rows(cid, 3)
        if d["concern"] == "horizontal"
    )
    assert read(prepare(tmp_path, "mini-mall", dest.name, "trial") / "frozen.json")["complete"]
    old = read(MALL / "baseline" / read(MALL / "baseline/index.json")["default_run_id"] / FILES[7])
    assert s.scenarios == [x for x in old["scenarios"] if x["concern"] != "horizontal"]


def test_multiple_bind_targets(tmp_path):
    folder = copytree(ROOT / "examples/contract", tmp_path / "input")
    p = read(folder / "project.json")
    for e in p["data_model"]["entities"]:
        e["isolated"] = "unknown"
    write(folder / "project.json", p)
    dest = run(folder, tmp_path / "runs")
    assert read(dest / FILES[7])["complete"]
    gaps = [
        v
        for f in dest.glob("cases/*/03*.jsonl")
        for v in load_rows(f)
        if v["status"] == "missing_input" and v["operation"] == "Bind"
    ]
    assert len(gaps) == 2


def test_maps_and_archive(tmp_path):
    d = copytree(MALL, tmp_path / "datasets/mini-mall")
    r = inspect_maps(d, "mini-mall")
    assert r["counts"] == dict(located=74, gap=0, missing=0, invalid=0)
    assert main(["run", "--input", str(d / "input"), "--runs", str(tmp_path / "runs")], tmp_path) == 0
    archive = next((tmp_path / "provenance_snapshots/mini-mall").iterdir())
    (d / "source/系统需求_spec.md").write_text("changed")
    assert inspect_maps(d, "mini-mall")["errors"]
    assert inspect_maps(archive, "mini-mall") == r


@pytest.mark.parametrize("bad", ["pointer", "version", "line", "path", "via", "duplicate"])
def test_invalid_ref(tmp_path, bad):
    d = tmp_path / "dataset"
    for name in ["input", "source", "provenance"]:
        copytree(MALL / name, d / name)
    f = d / "provenance/cases/UC-003.json"
    m = read(f)
    link = m["links"]["/steps/0"]
    if bad == "pointer":
        m["links"]["/steps/100"] = link
    elif bad == "version":
        m["input_revision"] = "0" * 64
    elif bad == "line":
        link["source_refs"][0]["line_start"] = 501
    elif bad == "path":
        m["documents"]["rr"]["path"] = "source/../project.json"
    elif bad == "via":
        link["via"][0]["pointer"] = "/missing"
    write(f, m)
    if bad == "duplicate":
        f.write_text('{"version":"1.0",' + f.read_text()[1:])
    assert inspect_maps(d, "mini-mall")["counts"]["invalid"] == 1


def test_xlsx(tmp_path):
    f = tmp_path / "source/matrix.xlsx"
    f.parent.mkdir()
    w = Workbook()
    w.active.title = "权限"
    w.active.append(["角色", "发布"])
    w.active.append(["商家", "允许"])
    w.save(f)
    m = read(ROOT / "docs/input-trace/examples/project.json")
    doc = m["documents"]["rr"] = dict(
        path="source/matrix.xlsx", kind="permission", sha256=sha256(f.read_bytes()).hexdigest()
    )
    ref = dict(document_id="rr", sheet="权限", cell_range="A2:B2", row_key="商家")
    m["links"] = {"/permissions/0": dict(source_refs=[ref])}
    SCHEMA.validate(m)
    assert "商家 | 允许" == excerpt(tmp_path, doc, ref)
    for change in [dict(line_start=1, line_end=2), dict(locator="x"), dict(cell_range="A0")]:
        m["links"]["/permissions/0"]["source_refs"] = [ref | change]
        assert not SCHEMA.is_valid(m)
    for change in [dict(sheet="X"), dict(cell_range="A3"), dict(cell_range="B2:A1")]:
        with pytest.raises(ValueError):
            excerpt(tmp_path, doc, ref | change)


def test_schema_and_gap_reporting(tmp_path):
    from scene_completion.common.io import validator

    folder = copytree(MALL, tmp_path / "mini")
    project = read(folder / "input/project.json")
    for v in (None, 0, 1, "true", "internal"):
        project["data_model"]["entities"][0]["isolated"] = v
        assert not validator("project").is_valid(project)
    assert (ROOT / "contracts/project.schema.json").read_bytes() in (ROOT / "SPEC.md").read_bytes()
    source = folder / "provenance/project.json"
    data = read(source)
    data["links"].pop("/actors/0")
    data["links"]["/actors/1"] = {"gap": "ambiguous"}
    write(source, data)
    assert inspect_maps(folder, "mini-mall")["counts"] == dict(located=72, gap=1, missing=1, invalid=0)


def test_unknown_detail_and_shared_in_same_step(tmp_path):
    path = tmp_path / "input"
    project = read(MALL / "input/project.json")
    project["case_order"] = ["UC-003"]
    product = project["data_model"]["entities"][0]
    product["isolated"] = "unknown"
    project["data_model"]["entities"].extend(
        [dict(product, id="Order", isolated=True), dict(product, id="Tag", isolated=False)]
    )
    case = read(MALL / "input/cases/UC-003.json")
    case["steps"][0]["operations"] = [
        dict(operation="R.R_detail", target=k) for k in ["Product", "Order", "Tag"]
    ]
    write(path / "project.json", project)
    write(path / "cases/UC-003.json", case)
    dest = run(path, tmp_path / "runs")
    rows = load_rows(dest / "cases/UC-003/03_decisions.jsonl")
    assert {d["targets"][0]: d["status"] for d in rows if d["concern"] == "horizontal"} == {
        "Product": "missing_input",
        "Order": "enabled",
        "Tag": "skipped",
    }
    assert read(dest / FILES[7])["complete"]
    verify(path, dest)
