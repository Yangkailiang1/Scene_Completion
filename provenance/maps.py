"""Validate coordinates against one immutable input revision and archive only referenced files."""

import json
from collections import Counter
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator

from scene_completion.common.io import ROOT, digest, read, write
from workbench.storage import ensure, safe

from .sources import excerpt, load, original, pointer, unique

SCHEMA = Draft202012Validator(read(ROOT / "docs/input-trace/source-map.schema.json"))


def expected(data):
    if "steps" in data:
        yield ""
        for i, row in enumerate(data["steps"]):
            base = f"/steps/{i}"
            yield base
            for k in ("operations", "input_fields"):
                for j in range(len(row.get(k, []))):
                    yield f"{base}/{k}/{j}"
        for i in range(len(data.get("sr_events", []))):
            yield f"/sr_events/{i}"
    else:
        for k in ("actors", "permissions", "constraints"):
            for i in range(len(data.get(k, []))):
                yield f"/{k}/{i}"
        model = data["data_model"]
        for i in range(len(model["relations"])):
            yield f"/data_model/relations/{i}"
        for i, row in enumerate(model["entities"]):
            yield f"/data_model/entities/{i}/isolated"
            for j in range(len(row.get("field_constraints", []))):
                yield f"/data_model/entities/{i}/field_constraints/{j}"
        for i, api in enumerate(data["interfaces"]):
            for j in range(len(api["request_fields"])):
                yield f"/interfaces/{i}/request_fields/{j}"


@lru_cache(maxsize=16)
def intermediate(raw):
    return json.loads(raw, object_pairs_hook=unique)


def check(folder, name, data, m):
    err = next(SCHEMA.iter_errors(m), None)
    ensure(not err, f"{err.json_path} 定位结构不合法" if err else "")
    ensure(m["input_file"] == name and data["project_id"] == m["project_id"], "定位表项目或文件不符")
    ensure(digest(data) == m["input_revision"], "定位表的输入版本失效")
    docs = m["documents"]
    for doc in docs.values():
        original(folder, doc)
    for ptr, link in m["links"].items():
        pointer(data, ptr)
        for ref in link.get("source_refs", []):
            doc = docs[ref["document_id"]]
            if ptr == "" and name.startswith("cases/"):
                ensure(doc["kind"] == "rr" and "heading" in ref, "用例根应指向 RR 标题")
            excerpt(folder, doc, ref)
        for via in link.get("via", []):
            doc = docs[via["document_id"]]
            ensure(doc["kind"] == "intermediate", "via 必须引用中间文件")
            pointer(intermediate(original(folder, doc)), via["pointer"])


def inspect_maps(folder, project_id, dest=None, manifest=None):
    project = load(safe(folder, "input", "project.json"))
    ensure(project["project_id"] == project_id, "项目不匹配")
    revisions = {}
    if manifest:
        revisions["project.json"] = manifest["project_revision"]
        revisions.update(
            {
                "cases/" + r["case_id"] + ".json": r["case_revision"]
                for r in manifest["cases"]
                if "case_revision" in r
            }
        )
    counts = Counter(dict(located=0, gap=0, missing=0, invalid=0))
    errors = []
    versions = {}
    missing = []
    names = ["project.json"] + ["cases/" + cid + ".json" for cid in project["case_order"]]
    paths = safe(folder, "provenance", "cases")
    ensure(not {p.stem for p in paths.glob("*.json")} - set(project["case_order"]), "清单外用例定位表")
    for name in names:
        if manifest and name not in revisions:
            continue
        try:
            parts = name.split("/")
            path = safe(folder, "input", *parts)
            if not path.exists() and not manifest:
                missing.append(name)
                counts["missing"] += 1
                continue
            data = load(path)
            ensure(
                data["project_id"] == project_id
                and (name == "project.json" or name == f"cases/{data['id']}.json"),
                "输入归属错误",
            )
            ensure(not manifest or digest(data) == revisions[name], "运行与当前输入版本不符")
            if dest:
                write(safe(dest, "input", *parts), data)
            mp = safe(folder, "provenance", *parts)
            m = load(mp) if mp.exists() else None
            if m is not None:
                check(folder, name, data, m)
                versions[name] = digest(m)
                if dest:
                    write(safe(dest, "provenance", *parts), m)
                    for doc in m["documents"].values():
                        f = safe(dest, *doc["path"].split("/"))
                        if not f.exists():
                            f.parent.mkdir(parents=True, exist_ok=True)
                            f.write_bytes(original(folder, doc))
                        original(dest, doc)
            links = m["links"] if m is not None else {}
            for ptr in sorted(set(expected(data)) | set(links)):
                if ptr not in links:
                    counts["missing"] += 1
                    missing.append(name + "#" + ptr)
                else:
                    counts["gap" if "gap" in links[ptr] else "located"] += 1
        except (KeyError, ValueError, TypeError, OSError, IndexError) as exc:
            counts["invalid"] += 1
            errors.append(f"{name}: {exc}")
    return dict(
        project_id=project_id,
        counts=dict(counts),
        total=sum(counts.values()),
        missing=missing,
        errors=errors,
        versions=versions,
    )


def archive(root, folder, manifest):
    pid, rid = manifest["project_id"], manifest["run_id"]
    if not safe(folder, "provenance").is_dir():
        return {"state": "absent"}
    dest = safe(root, "provenance_snapshots", pid, rid)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "archive"
        report = inspect_maps(folder, pid, stage, manifest)
        ensure(not report["errors"], str(report["errors"]))
        report.update(run_id=rid, input_revision=manifest["input_revision"])
        write(stage / "index.json", report)
        ensure(not dest.exists(), "运行追溯已归档")
        stage.rename(dest)
    return dict(state="archived", counts=report["counts"])
