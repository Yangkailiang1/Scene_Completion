from pathlib import Path, PureWindowsPath

import pytest

from scene_completion.common.io import read, write
from scene_completion.common.paths import io_path, staged_directory, units, walk, windows_path
from workbench.discovery import files
from workbench.storage import get, safe


def test_drive_unc_and_utf16_threshold():
    boundary = "C:\\" + "甲" * 237
    assert units(boundary) == 240
    assert windows_path(boundary) == boundary
    for path in [boundary + "乙", boundary[:-1] + "🧭"]:
        assert windows_path(path) == "\\\\?\\" + path
        assert windows_path(windows_path(path)) == windows_path(path)
    unc = "\\\\server\\share\\" + "目录\\" * 80 + "原文.md"
    assert windows_path(unc) == "\\\\?\\UNC\\" + unc[2:]
    assert windows_path(windows_path(unc)) == windows_path(unc)
    path = "C:/temp/../" + "a/" * 125 + "x"
    assert windows_path(path) == "\\\\?\\C:\\" + "a\\" * 125 + "x"
    assert windows_path("C:/tmp/" + "a/../" * 100 + "x") == "C:/tmp/" + "a/../" * 100 + "x"
    assert windows_path(r"\\.\pipe\test") == r"\\.\pipe\test"


def test_short_stage_and_atomic_recovery(tmp_path, monkeypatch):
    from scene_completion.common import io

    root = tmp_path.joinpath(*(["客户材料" * 8] * 8))
    dest = root / "snapshot"
    with staged_directory(dest) as stage:
        assert stage.parent == root and stage.name.startswith(".t-") and len(stage.name) <= 12
        write(safe(stage, "cases", "UC01.json"), {"file": "source/原文.md"})
        assert not io_path(dest).exists()
    path = safe(dest, "cases", "UC01.json")
    assert get(path)["file"] == "source/原文.md"
    assert list(files(dest)) == ["cases/UC01.json"]
    assert path in set(walk(root))
    assert units(path) > 260
    with pytest.raises(ValueError), staged_directory(root / "other") as tmp:
        write(tmp / "cases" / "invalid.json", {"bad": float("nan")})
    assert not io_path(tmp).exists()

    def fail(*args):
        raise OSError("replace")

    with monkeypatch.context() as patch:
        patch.setattr(io.os, "replace", fail)
        with pytest.raises(OSError, match="replace"):
            write(path, {})
    assert read(path)["file"] == "source/原文.md"
    assert not any(p.name.startswith(".t-") for p in walk(root))


def test_release_prefix_collision_and_legacy_download(tmp_path):
    from rr_revision.paths import download_name, short_dir

    a = "f" * 64
    b = "f" * 8 + "0" * 56
    first = short_dir(tmp_path, a, "release")
    write(first / "manifest.json", dict(release=a))
    second = short_dir(tmp_path, b, "release")
    assert second.name == b[:10]
    write(second / "manifest.json", dict(release=b))
    assert short_dir(tmp_path, a, "release") == first
    assert short_dir(tmp_path, b, "release") == second
    first.rename(tmp_path / "archive")
    assert short_dir(tmp_path, b, "release") == second
    name = download_name("accepted/" + "超长文件夹/" * 50 + "文档.md")
    assert name.startswith("accepted-") and name.endswith(".md") and units(name) <= 72
    assert PureWindowsPath(name).name == name


def test_deep_paths_across_generation_provenance_and_evaluation(tmp_path, capsys):
    from evaluation.cli import evaluate, prepare
    from observability.run import main
    from scene_completion.common.io import ROOT

    root = tmp_path.joinpath(*(["内网共享目录" * 5] * 8))
    pid = "mini-mall"
    folder = root / "datasets" / pid
    data = ROOT / "datasets" / pid
    for part in ("source", "input", "provenance"):
        for p in walk(data / part):
            if io_path(p).is_file():
                target = folder / p.relative_to(data)
                io_path(target.parent).mkdir(parents=True, exist_ok=True)
                io_path(target).write_bytes(io_path(p).read_bytes())
    runs = root / "runs" / pid
    assert main(["run", "--input", str(folder / "input"), "--runs", str(runs)], root=root) == 0
    printed = capsys.readouterr().out.splitlines()[0]
    assert printed.startswith(str(runs))
    rid = Path(printed).name
    timing = read(root / "telemetry" / pid / rid / "run.json")
    assert timing["provenance"]["state"] == "archived"
    assert read(root / "provenance_snapshots" / pid / rid / "index.json")["run_id"] == rid
    dest = prepare(root, pid, rid, "batch")
    for cmd in ("pack", "merge", "check-packs", "validate", "score"):
        evaluate(root, pid, "batch", cmd, "v1")
    assert read(root / "evaluation/results" / pid / rid / "v1" / "manifest.json")["run_id"] == rid
    assert read(dest / "packs/manifest.json")
    for p in walk(root):
        assert not p.name.startswith(".t-")
        if io_path(p).is_dir():
            assert len(p.name) != 64


def test_io_boundary_keeps_logical_and_posix_names(monkeypatch):
    import os
    from types import SimpleNamespace

    from scene_completion.common import paths

    logical = PureWindowsPath("D:/", *["客户资料"] * 52, "文档.md")
    assert units(logical) > 240
    # Simulate the platform just inside this module, without changing pytest's platform.
    with monkeypatch.context() as patch:
        patch.setattr(paths, "Path", PureWindowsPath)
        patch.setattr(paths, "os", SimpleNamespace(name="nt", fspath=os.fspath))
        assert str(paths.io_path(logical)) == "\\\\?\\" + str(logical)
        assert paths.io_path(PureWindowsPath("D:/data")) == PureWindowsPath("D:/data")
    assert not str(logical).startswith("\\\\?\\")
    if os.name != "nt":
        value = Path("/tmp", *(["a"] * 160))
        assert paths.io_path(value) == value
