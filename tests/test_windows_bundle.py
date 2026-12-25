import zipfile

import pytest

from tools.build_windows_bundle import ROOT, allowed, make_zip
from tools.windows_offline import SITE, repair, sha, unpack


def test_delivery_boundary_and_prebuilt_ui():
    for name in (
        "runs/x",
        "datasets/client/input/case.json",
        "reviews/state.json",
        "datasets/mini-mall/agent_status.json",
        "telemetry/_attempts/a.json",
        "exports/rr/changes.jsonl",
        "evaluation/results/x",
        "evaluation/data/test",
        "provenance_snapshots/mall/x",
        "frontend/node_modules/pkg/a.js",
        "runtime/python/python.exe",
        "wheels/x.whl",
        "tools/.env",
        "../secrets",
    ):
        assert not allowed(name)
    for name in (
        "frontend/dist/index.html",
        "datasets/mini-mall/baseline/index.json",
        "tools/build_windows_bundle.py",
        "README_WINDOWS.txt",
        "start_workbench.bat",
        "skills/scene-evaluation/SKILL.md",
        "contracts/project.schema.json",
    ):
        assert allowed(name) and (ROOT / name).is_file()


def test_repair_checks_wheel_before_replacing_existing_directory(tmp_path):
    wheel = tmp_path / "wheels/a.whl"
    wheel.parent.mkdir()
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("lib/__init__.py", "x=1")
    (tmp_path / "requirements-windows.lock").write_text(f"a==1 --hash=sha256:{sha(wheel)}\n")
    repair(tmp_path)
    lib = tmp_path / SITE / "lib/__init__.py"
    lib.write_text("broken")
    repair(tmp_path)
    assert lib.read_text() == "x=1"
    wheel.write_bytes(b"damaged")
    with pytest.raises(ValueError, match="invalid wheels"):
        repair(tmp_path)
    assert lib.read_text() == "x=1"


def test_wheel_traversal_and_zip_portability(tmp_path):
    wheel = tmp_path / "bad.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("../bad.py", "")
    with pytest.raises(ValueError, match="Unsupported"):
        unpack([wheel], tmp_path / "site")
    root = tmp_path / "tree"
    root.mkdir()
    (root / "明文.py").write_bytes(b"print(1)")
    output = tmp_path / "delivery.zip"
    make_zip(root, output)
    with zipfile.ZipFile(output) as zipped:
        assert zipped.namelist() == ["Scene_completion_v2/明文.py"]
        assert zipped.read(zipped.namelist()[0]) == b"print(1)"
