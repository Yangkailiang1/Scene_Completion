"""Stable identifiers, atomic snapshot writes and offline contracts."""

import hashlib
import json
import os
import tempfile
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
FILES = [
    "",
    "01_interactions.jsonl",
    "02_inputs.jsonl",
    "03_decisions.jsonl",
    "04_candidates.jsonl",
    "05_attachments.jsonl",
    "06_responses.jsonl",
    "07_scenarios.json",
]
META = ("version", "project_id", "run_id", "input_revision", "template_revision")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(value, **kw):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), **kw)


def digest(value):
    return hashlib.sha256(encode(value, sort_keys=True).encode()).hexdigest()


def candidate_id(project_id, r):
    if r["template_id"] == "auth_failed":
        return "c-" + digest([project_id, "auth_failed"])
    key = [
        project_id,
        r["case_id"],
        r["step_id"],
        r["group"],
        r["concern"],
        r["template_id"],
        r.get("operation", ""),
        r.get("targets", [""])[0].split(".")[0],
        sorted(r.get("related", [])),
        r["rule_id"],
        r.get("role", ""),
        r.get("event_id", "") if r["template_id"] == "database_failure" else "",
    ]
    return "c-" + digest(key)


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ValueError(f"{path}: {e}") from e


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            if path.suffix == ".jsonl":
                for row in obj:
                    tmp.write(encode(row) + "\n")
            else:
                json.dump(obj, tmp, indent=2, ensure_ascii=False, allow_nan=False)
                tmp.write("\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            name.unlink(missing_ok=True)
            raise
    os.replace(name, path)


def load_rows(path):
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return read(path)


@cache
def validator(name):
    stem = Path(FILES[name]).stem if isinstance(name, int) else name
    schema = read(ROOT / "contracts" / f"{stem}.schema.json")
    return Draft202012Validator(schema)


def validate(name, value, where=""):
    error = next(validator(name).iter_errors(value), None)
    if error:
        leaf = next(
            (
                e
                for e in error.context
                if e.absolute_path and len(e.absolute_path) > len(error.absolute_path)
            ),
            error,
        )
        raise ValueError(f"{where or name} {leaf.json_path}: {leaf.message[:380]}")


def index(rows, key="id"):
    result = {}
    for row in rows:
        require(row[key] not in result, f"重复 {key}={row[key]}")
        result[row[key]] = row
    return result
