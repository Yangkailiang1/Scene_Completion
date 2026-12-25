"""Local bootstrap. Uses only the standard library until all locked wheels are present."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
SITE = Path("runtime/python/Lib/site-packages")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wheel_files(folder, lock):
    expected = {
        line.split("--hash=sha256:")[1].strip(): line.split()[0]
        for line in lock.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    found = {sha(p): p for p in folder.glob("*.whl")}
    missing = [req for key, req in expected.items() if key not in found]
    if missing or not expected:
        raise ValueError(f"Missing or invalid wheels: {missing}")
    return [found[key] for key in expected]


def unpack(wheels, site):
    # This lock contains only flat purelib/platlib wheels. Do not generate host launchers.
    seen = set()
    for wheel in wheels:
        with zipfile.ZipFile(wheel) as archive:
            for item in archive.infolist():
                if item.is_dir():
                    continue
                name = item.filename
                path = PurePosixPath(name)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or "\\" in name
                    or ":" in name
                    or path.parts[0].endswith(".data")
                    or name.casefold() in seen
                ):
                    raise ValueError(f"Unsupported wheel member: {name}")
                seen.add(name.casefold())
                archive.extract(item, site)


def repair(root):
    wheels = wheel_files(root / "wheels", root / "requirements-windows.lock")
    site = root / SITE
    site.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".t-", dir=site.parent) as tmp:
        new = Path(tmp) / "site"
        old = Path(tmp) / "prev"
        unpack(wheels, new)
        if site.exists():
            site.rename(old)
        try:
            new.rename(site)
        except BaseException:
            if old.exists():
                old.rename(site)
            raise


def check(root):
    if (
        os.name != "nt"
        or sys.version_info[:2] != (3, 12)
        or sys.maxsize < 2**32
        or not Path(sys.executable).samefile(root / "runtime/python/python.exe")
    ):
        raise RuntimeError("Use the bundled Windows x64 runtime.")
    import fastapi
    import jsonschema
    import openpyxl
    import pytest
    import uvicorn
    from fastapi.testclient import TestClient

    from workbench.api import create_app

    for module in [fastapi, jsonschema, openpyxl, pytest, uvicorn]:
        if not Path(module.__file__).resolve().is_relative_to(root / SITE):
            raise RuntimeError("Non-portable import: " + module.__name__)

    with tempfile.TemporaryDirectory() as scratch:
        # Exercise the UI without opening private datasets or writes in the project.
        with TestClient(create_app(Path(scratch))) as client:
            if client.get("/openapi.json").status_code != 200:
                raise RuntimeError("Workbench API check failed")
    if not (root / "frontend/dist/index.html").is_file():
        raise FileNotFoundError("frontend/dist/index.html")
    print("Windows x64 offline environment OK")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repair", action="store_true")
    parser.add_argument("--verify", action="store_true", help="Verify unmodified delivery files")
    args = parser.parse_args()
    if args.repair or not (ROOT / SITE).exists():
        repair(ROOT)
    if args.verify:
        manifest = json.loads((ROOT / "PORTABLE.json").read_text(encoding="utf-8"))
        for name, value in manifest["files"].items():
            if sha(ROOT / name) != value:
                raise ValueError(f"File changed: {name}")
        print(f"Verified {len(manifest['files'])} files")
    check(ROOT)


if __name__ == "__main__":
    main()
