"""Build both delivery archives from committed source and a locked Windows wheelhouse."""

import argparse
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from email.parser import BytesParser
from pathlib import Path, PurePosixPath

if __package__:
    from .windows_offline import SITE, sha, unpack, wheel_files
else:
    from windows_offline import SITE, sha, unpack, wheel_files

ROOT = Path(__file__).resolve().parents[1]
NAME = "Scene_completion_v2"
PYTHON = "3.12.10"
RUNTIME = f"python-{PYTHON}-embed-amd64.zip"
RUNTIME_SHA = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
TARGET = [
    "--platform",
    "win_amd64",
    "--implementation",
    "cp",
    "--python-version",
    "3.12",
    "--abi",
    "cp312",
    "--only-binary=:all:",
]
DIRECTORIES = set(
    "contracts docs evaluation examples frontend observability provenance rr_revision scene_completion skills tests tools workbench".split()
)
ROOT_FILES = set(
    ".gitignore .gitattributes README.md SPEC.md pyproject.toml requirements-dev.txt requirements-workbench.txt requirements.txt requirements-windows.lock start_workbench.bat README_WINDOWS.txt".split()
)


def allowed(name):
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name or ":" in name:
        return False
    if any(
        part in {".env", ".venv", "node_modules", "__pycache__", ".DS_Store", "agent_status.json"}
        for part in p.parts
    ):
        return False
    if p.suffix.lower() in {".pyc", ".whl", ".exe", ".dll", ".pyd", ".zip"}:
        return False
    if len(p.parts) == 1:
        return name in ROOT_FILES
    if p.parts[0] == "datasets":
        return (
            name.startswith("datasets/mini-mall/")
            and len(p.parts) > 2
            and p.parts[2]
            in {"input", "baseline", "provenance", "source", "tools", "mapping_report.json"}
        )
    if p.parts[0] == "evaluation":
        return p.parts[1] not in ("results", "data")
    return p.parts[0] in DIRECTORIES


def source_tree(stage, commit):
    data = subprocess.check_output(
        ["git", "-c", "core.autocrlf=false", "archive", "--format=zip", commit], cwd=ROOT
    )
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for item in z.infolist():
            if item.is_dir() or not allowed(item.filename):
                continue
            if (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Source link: " + item.filename)
            content = z.read(item)
            if item.filename in ("start_workbench.bat", "README_WINDOWS.txt"):
                content = content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            path = stage / item.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    for name in (
        "frontend/dist/index.html",
        "README_WINDOWS.txt",
        "start_workbench.bat",
        "datasets/mini-mall/baseline/index.json",
        "tools/windows_offline.py",
        "requirements-windows.lock",
    ):
        if not (stage / name).is_file():
            raise ValueError(f"Missing committed release file: {name}")
    import re

    dist = stage / "frontend/dist"
    refs = re.findall(
        r'(?:src|href)="(/assets/[^"]+)"', (dist / "index.html").read_text(encoding="utf-8")
    )
    if not refs or not all((dist / key[1:]).is_file() for key in refs):
        raise ValueError("Incomplete frontend/dist")


def runtime(cache, offline):
    target = cache / RUNTIME
    if not target.exists() and not offline:
        url = f"https://www.python.org/ftp/python/{PYTHON}/{RUNTIME}"
        with urllib.request.urlopen(url, timeout=120) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != RUNTIME_SHA:
            raise ValueError("Unexpected Python runtime SHA-256")
        target.write_bytes(data)
    if not target.exists() or sha(target) != RUNTIME_SHA:
        raise ValueError(f"Missing or corrupt runtime: {target}")
    return target


def verify_deps(wheels, stage):
    # Cross-platform pip evaluates some environment markers on the builder.
    # Re-evaluate the complete dependency graph for the actual target.
    try:
        from packaging.requirements import Requirement
        from packaging.specifiers import SpecifierSet
        from packaging.utils import canonicalize_name, parse_wheel_filename
    except ImportError:
        from pip._vendor.packaging.requirements import Requirement
        from pip._vendor.packaging.specifiers import SpecifierSet
        from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename
    env = dict(
        os_name="nt",
        sys_platform="win32",
        platform_system="Windows",
        platform_machine="AMD64",
        python_version="3.12",
        python_full_version=PYTHON,
        implementation_name="cpython",
        extra="",
    )
    versions = {}
    required = ["pytest", "httpx2", "PyYAML"]
    for filename in ("requirements.txt", "requirements-workbench.txt"):
        required.extend(
            x
            for x in (stage / filename).read_text().splitlines()
            if x and not x.startswith(("#", "-r "))
        )
    for path in wheels:
        name, version, _, tags = parse_wheel_filename(path.name)
        if not any(
            t.platform in ("win_amd64", "any")
            and t.interpreter in ("py3", "py312", "cp312")
            and t.abi in ("cp312", "abi3", "none")
            for t in tags
        ):
            raise ValueError(f"Incompatible wheel: {path.name}")
        with zipfile.ZipFile(path) as z:
            meta = BytesParser().parsebytes(
                z.read(next(n for n in z.namelist() if n.endswith(".dist-info/METADATA")))
            )
        if (
            name != canonicalize_name(meta["Name"])
            or str(version) != meta["Version"]
            or PYTHON not in SpecifierSet(meta.get("Requires-Python", ""))
        ):
            raise ValueError(f"Incompatible metadata: {path}")
        versions[name] = version
        required.extend(meta.get_all("Requires-Dist", []))
    for raw in required:
        req = Requirement(raw)
        if req.marker and not req.marker.evaluate(env):
            continue
        version = versions.get(canonicalize_name(req.name))
        if not version or version not in req.specifier:
            raise ValueError(f"Missing Windows dependency: {req}")


def install(stage, cache, offline):
    cache.mkdir(parents=True, exist_ok=True)
    archive = runtime(cache, offline)
    folder = cache / "wheels"
    folder.mkdir(exist_ok=True)
    lock = stage / "requirements-windows.lock"
    if not offline:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "--disable-pip-version-check",
                "download",
                *TARGET,
                "--require-hashes",
                "--no-deps",
                "--dest",
                str(folder),
                "-r",
                str(lock),
            ],
            check=True,
        )
    wheels = wheel_files(folder, lock)
    verify_deps(wheels, stage)
    target = stage / "runtime/python"
    with zipfile.ZipFile(archive) as z:
        z.extractall(target)
    (target / "python312._pth").write_bytes(
        b"python312.zip\r\n.\r\n..\\..\r\nLib\\site-packages\r\nimport site\r\n"
    )
    (stage / "wheels").mkdir()
    for path in wheels:
        shutil.copyfile(path, stage / "wheels" / path.name)
    unpack(wheels, stage / SITE)
    for binary in [target / "python.exe", target / "python312.dll", *target.rglob("*.pyd")]:
        data = binary.read_bytes()
        offset = struct.unpack_from("<I", data, 60)[0]
        if data[offset : offset + 6] != b"PE\0\0\x64\x86":
            raise ValueError(f"Not Windows x64: {binary.name}")


def members(stage):
    return {
        path.relative_to(stage).as_posix(): path for path in sorted(stage.rglob("*")) if path.is_file()
    }


def make_zip(stage, path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for key, source in members(stage).items():
            info = zipfile.ZipInfo(NAME + "/" + key)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        if bad:
            raise ValueError("Bad ZIP member: " + bad)


def build(output, cache, offline=False):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".t-", dir=output) as tmp:
        directory = Path(tmp)
        stage = directory / NAME
        source = directory / (NAME + ".zip")
        portable = directory / (NAME + "-win64-offline.zip")
        source_tree(stage, commit)
        make_zip(stage, source)
        install(stage, cache, offline)
        manifest = dict(
            source_commit=commit,
            python=PYTHON,
            platform="win_amd64",
            runtime_sha256=RUNTIME_SHA,
            files={k: sha(p) for k, p in members(stage).items()},
        )
        (stage / "PORTABLE.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        make_zip(stage, portable)
        print("Source commit", commit, "Portable manifest", sha(stage / "PORTABLE.json"))
        for filename in (source, portable):
            print(sha(filename), filename.name)
            os.replace(filename, output / filename.name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output-dir", type=Path, default=ROOT)
    p.add_argument("--cache", type=Path, default=ROOT / ".win-cache")
    p.add_argument("--offline", action="store_true", help="Require cached wheels and runtime")
    args = p.parse_args()
    build(args.output_dir.resolve(), args.cache.resolve(), args.offline)
