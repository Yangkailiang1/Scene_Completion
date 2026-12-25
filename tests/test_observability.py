import pytest
from fastapi.testclient import TestClient

from observability.run import main
from scene_completion.common.io import ROOT, read
from workbench.api import create_app


def execute(root, *flags):
    runs = root / "runs"
    before = set(runs.glob("*"))
    assert main(["run", "--runs", str(runs), *flags], root) == 0
    (dest,) = set(runs.glob("*")) - before
    return dest


def test_timing_chain(tmp_path):
    a = execute(tmp_path, "--fresh")
    b = execute(tmp_path)
    c = execute(tmp_path, "--case", "UC-003", "--step", "4")
    with TestClient(create_app(tmp_path)) as app:

        def info(d):
            return app.get(f"/api/v1/projects/mini-mall/runs/{d.name}/timing").json()

        first = info(a)
        assert first["run"]["elapsed_ns"] > 0 and first["other_ns"] >= 0
        assert len(first["cells"]) == 35 and all(
            s["executed"] == 5 and s["mean_ns"] > 0 for s in first["stages"]
        )
        assert info(b)["reuse_ratio"] == 1
        data = info(c)
        assert data["reuse_ratio"] == 0.75
        r = [r for r in data["cells"] if r["state"] != "excluded"]
        assert len(r) == 4 and r[3]["elapsed_ns"] > 0 and r[0]["original"]["run_id"] == a.name
        assert r[0]["reused_from"] == b.name and "elapsed_ns" not in r[0]
        assert info(b)["stages"][0]["mean_ns"] is None
        bases = ROOT / "datasets/mini-mall/baseline"
        baseline = bases / read(bases / "index.json")["default_run_id"]
        assert (
            read(a / "07_scenarios.json")["scenarios"]
            == read(baseline / "07_scenarios.json")["scenarios"]
        )


def test_unbound_and_failed_step(tmp_path):
    assert main(["--input", str(tmp_path / "absent")], tmp_path) == 1
    with pytest.raises(SystemExit):
        main(["--invalid-option"], tmp_path)
    directory = tmp_path / "telemetry"
    assert len(list((directory / "_attempts").glob("*.json"))) == 2
    assert len(list(directory.iterdir())) == 1
    assert main(["--runs", str(tmp_path / "runs"), "--step", "4", "--case", "UC-001"], tmp_path) == 1
    dest = next((tmp_path / "runs").iterdir())
    with TestClient(create_app(tmp_path)) as api:
        t = api.get(f"/api/v1/projects/mini-mall/runs/{dest.name}/timing").json()
        assert t["run"]["state"] == "failed" and t["cells"][0]["state"] == "failed"


def test_old_and_interrupted(tmp_path):
    from observability.summary import timing
    from scene_completion.common.io import write
    from scene_completion.engine import run
    from workbench.discovery import Catalog

    folder = run(ROOT / "datasets/mini-mall/input", tmp_path / "runs")
    db = Catalog(tmp_path)
    s = db.snapshot("mini-mall", folder.name)
    assert timing(db, s)["coverage"] == "unmeasured"
    record = dict(
        run_id=s.id, project_id=s.project, state="running", started_at="2020-01-01T00:00:00+00:00"
    )
    root = tmp_path / "telemetry" / s.project / s.id
    write(root / "run.json", record)
    write(root / "cases/UC-001/1.json", record | dict(case_id="UC-001", step_no=1))
    s.cases["UC-001"]["last_completed_step"] = 0
    report = timing(db, s)
    assert report["run"]["state"] == report["cells"][0]["state"] == "interrupted"
    assert report["coverage"] == "partial"


def test_measurement_does_not_change_exit(tmp_path, monkeypatch):
    import observability.run as runner

    def unavailable(*args):
        raise OSError("telemetry full")

    monkeypatch.setattr(runner.Recorder, "flush", lambda self: None)
    from observability import run

    original = run.write

    def write(path, value):
        if "telemetry" in path.parts:
            unavailable()
        return original(path, value)

    monkeypatch.setattr(run, "write", write)
    assert (
        main(["run", "--runs", str(tmp_path / "runs"), "--case", "UC-003", "--until", "3"], tmp_path)
        == 0
    )
