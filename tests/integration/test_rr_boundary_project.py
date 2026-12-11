import runpy
from pathlib import Path

from fastapi.testclient import TestClient

from scene_completion.api.application import create_app

REPO = Path(__file__).resolve().parents[2]


def test_rr_project_results_are_persisted_and_isolated_from_other_projects(tmp_path):
    publish = runpy.run_path(str(REPO / "tools/rr_boundary_project.py"))["publish"]
    project = publish(
        tmp_path, REPO / "datasets/mini-mall/输入文件", ["UC-001", "UC-002"], "RR验证"
    )
    app = create_app(tmp_path)
    client = TestClient(app)
    result = client.get(f"/api/projects/{project['id']}/ssd-results")
    assert result.status_code == 200
    assert result.json()["version"] == "rr-boundary-project-v1"
    assert [c["case"]["id"] for c in result.json()["cases"]] == ["UC-001", "UC-002"]
    other = app.state.workbench.create({"name": "另一个项目", "supplied_only_default": True})
    ordinary = client.get(f"/api/projects/{other['id']}/ssd-results")
    assert ordinary.status_code == 200
    assert ordinary.json()["version"] == "ssd-case-v1"
    assert ordinary.json()["cases"] == []
    app.state.workbench.pool.shutdown(wait=False)
