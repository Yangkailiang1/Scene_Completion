"""The published baseline remains verifiable independently of local runs."""

from hashlib import sha256

from scene_completion import engine
from scene_completion.common.io import FILES, ROOT, digest, read


def test_locked_mini_mall_baseline():
    directory = ROOT / "datasets/mini-mall/baseline"
    index = read(directory / "index.json")
    assert index["project_id"] == "mini-mall"
    assert index["default_run_id"] in {s["run_id"] for s in index["snapshots"]}
    for snapshot in index["snapshots"]:
        root = directory / snapshot["run_id"]
        manifest = read(root / "manifest.json")
        assert manifest["project_id"] == index["project_id"]
        for key in ("run_id", "input_revision", "project_revision", "template_revision"):
            assert manifest[key] == snapshot[key]
        source = root / "input"
        project = read(source / "project.json")
        assert digest(project) == manifest["project_revision"]
        paths = {"input/project.json", "manifest.json", "checkpoint.json", FILES[7]}
        for case in project["case_order"]:
            paths.add(f"input/cases/{case}.json")
            paths.update(f"cases/{case}/{file}" for file in FILES[1:])
        assert {p: sha256((root / p).read_bytes()).hexdigest() for p in paths} == snapshot["sha256"]
        output = read(root / FILES[7])
        assert output["complete"] and output["run_id"] == root.name
        # A historical snapshot must only be recomputed by its own engine version.
        if digest(engine.revisions()) == manifest["template_revision"]:
            assert engine.verify(source, root) == len(output["scenarios"])
