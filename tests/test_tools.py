import subprocess
import sys
from pathlib import Path
from shutil import copytree

import pytest

from scene_completion.common.io import FILES, ROOT, read, write
from scene_completion.engine import STEPS, run, verify

DATA = ROOT / "datasets/mini-mall"
MAPPER = DATA / "tools/map_input.py"
SKILL = ROOT / "skills/scene-input-mapping/scripts"


def launch(*args, code=0):
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", *args], cwd=ROOT, capture_output=True, encoding="utf-8"
    )
    assert proc.returncode == code, (proc.stdout, proc.stderr)
    return proc.stdout


def test_skill_and_mapping(tmp_path):
    out = tmp_path / "input"
    source = tmp_path / "source"
    copytree(DATA / "source", source)
    (source / "recovered_usecases.json").write_text("must not be parsed")
    listing = launch(SKILL / "inventory.py", source)
    assert "recovered_usecases" not in listing and "api_extraction.json" in listing
    args = [MAPPER, "--source", source, "--out", out]
    launch(*args, "--case", "UC-001")
    assert "UC-002 pending" in launch(SKILL / "validate_input.py", out, code=2)
    first = out / "cases/UC-001.json"
    original = first.stat().st_mtime_ns
    launch(*args, "--part", "cases")
    assert original == first.stat().st_mtime_ns
    for part in ("model", "actors", "interfaces", "constraints"):
        launch(*args, "--part", part)
    assert "UC-005 ok" in launch(SKILL / "validate_input.py", out, "--repo", ROOT)
    for file in (DATA / "input").rglob("*.json"):
        assert read(file) == read(out / file.relative_to(DATA / "input"))
    assert read(tmp_path / "mapping_report.json")["complete"]
    first.write_text("{")
    launch(SKILL / "validate_input.py", out, code=1)
    launch(*args, "--case", "UC-001")
    assert read(first) == read(DATA / "input/cases/UC-001.json")
    broken = source / "行为模型/Product/发布商品/SSD.json"
    broken.write_text("{}")
    launch(*args, "--case", "UC-005", code=1)
    assert "UC-005" in read(tmp_path / "mapping_report.json")["errors"]
    assert len(list((out / "cases").glob("*.json"))) == 4


def test_step_cli(tmp_path):
    for i, script in STEPS.items():
        path = Path(launch(script / "run.py", "--runs", tmp_path).splitlines()[0])
        assert (path / "cases/UC-001" / FILES[i]).exists()
    assert verify(DATA / "input", path) == 33
    assert "33" in launch("-m", "scene_completion.cli", "verify", "--snapshot", path)
    data = read(path / FILES[7])
    data["scenarios"].pop()
    write(path / FILES[7], data)
    with pytest.raises(ValueError):
        verify(DATA / "input", path)


def test_fresh_matches_resume(tmp_path):
    paths = [run(DATA / "input", tmp_path, fresh=fresh) for fresh in (True, False, True)]
    a, b, c = [read(p / FILES[7])["scenarios"] for p in paths]
    assert a == b == c
    assert all(r.get("reused_from") == paths[0].name for r in read(paths[1] / "manifest.json")["cases"])


def test_template_change_rebuilds_only_tail(tmp_path, monkeypatch):
    from scene_completion import engine

    a = run(DATA / "input", tmp_path)
    rev = engine.revisions()
    rev[5] = "new-template"
    monkeypatch.setattr(engine, "revisions", lambda: rev)
    b = run(DATA / "input", tmp_path)
    assert read(a / FILES[7])["scenarios"] == read(b / FILES[7])["scenarios"]
    for stamps in read(b / "checkpoint.json")["steps"].values():
        assert [s["reused"] for s in stamps.values()] == [True] * 5 + [False] * 2


def test_case_step_after_full_snapshot(tmp_path):
    folder = DATA / "input"
    full = run(folder, tmp_path)
    args = ["--case", "UC-003", "--runs", tmp_path]
    single = Path(launch(STEPS[4] / "run.py", *args).splitlines()[0])
    again = Path(launch("-m", "scene_completion.cli", "run", *args, "--step", "4").splitlines()[0])
    for path in (single, again):
        assert verify(folder, path) == 0
        records = read(path / "manifest.json")["cases"]
        assert records[2]["last_completed_step"] == 4
        assert records[2]["reused_from"] in {full.name, single.name}
        for r in records:
            if r["case_id"] != "UC-003":
                assert r == dict(case_id=r["case_id"], state="pending", last_completed_step=0)
    assert read(single / "manifest.json")["cases"][2]["reused_from"] == full.name
    bad = read(single / "manifest.json")
    bad["cases"][0].update(state="running", case_revision="wrong")
    write(single / "manifest.json", bad)
    with pytest.raises(ValueError):
        verify(folder, single)


def test_shallow_and_damaged_snapshots_do_not_hide_full_history(tmp_path):
    folder = DATA / "input"
    full = run(folder, tmp_path)
    broken = run(folder, tmp_path, fresh=True)
    (broken / "cases/UC-003" / FILES[3]).write_text("broken")
    for step in (2, 4, 6):
        path = run(folder, tmp_path, step=step)
        assert verify(folder, path) == 0
        if step > 2:
            assert read(path / "manifest.json")["cases"][2]["reused_from"] == full.name
        for stamps in read(path / "checkpoint.json")["steps"].values():
            assert [s["reused"] for s in stamps.values()] == [True] * (step - 1) + [False]


def test_full_run_can_resume_case_but_not_different_filters(tmp_path):
    folder = DATA / "input"
    selected = run(folder, tmp_path, case="UC-003")
    assert verify(folder, selected) == 11
    assert not read(selected / FILES[7])["complete"]
    for scope in (
        dict(concern="input"),
        dict(template="request_invalid"),
        dict(rule="builtin.request_invalid"),
        dict(interaction="RR-003-REQ"),
    ):
        filtered = run(folder, tmp_path, case="UC-003", **scope)
        assert "reused_from" not in read(filtered / "manifest.json")["cases"][2]
    resumed = run(folder, tmp_path)
    assert verify(folder, resumed) == 33
    assert [r.get("reused_from") for r in read(resumed / "manifest.json")["cases"]] == [
        None,
        None,
        selected.name,
        None,
        None,
    ]


def test_token_header_is_not_business_input(tmp_path):
    source = tmp_path / "source"
    copytree(DATA / "source", source)
    for f in [source / "api_extraction.json", *source.rglob("IR/main_success.json")]:
        f.write_text(f.read_text().replace("header.Authorization", "header.Token"))
    out = tmp_path / "input"
    launch(MAPPER, "--source", source, "--out", out)
    for f in (DATA / "input").rglob("*.json"):
        assert read(f) == read(out / f.relative_to(DATA / "input"))
