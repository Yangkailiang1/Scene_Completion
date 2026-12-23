"""Read published evaluations without importing the offline scoring package."""

from scene_completion.common.io import digest

from .discovery import INVALID, dirs, files
from .storage import ensure, get, safe


def publications(db, s, eid=None):
    out = []
    for folder in dirs(safe(db.root, "evaluation", "results", s.project, s.id)):
        if eid and folder.name != eid:
            continue
        try:
            m = get(safe(folder, "manifest.json"))
            ensure(
                m
                and m["eval_id"] == folder.name
                and m["project_id"] == s.project
                and m["run_id"] == s.id
                and m["g_revision"] == digest(s.output)
                and m["evaluation_scope"] == "rr-scenario-only-v1",
                "评测版本不一致",
            )
            sums = files(folder)
            sums.pop("manifest.json")
            ensure(m["sha256"] == sums, "评审文件校验失败")
            if eid:
                return {
                    k: get(safe(folder, k + ext))
                    for k, ext in [
                        ("metrics", ".json"),
                        ("rows", ".jsonl"),
                        ("pending", ".jsonl"),
                        ("report", ".json"),
                    ]
                } | dict(manifest=m)
            out.append(m)
        except INVALID:
            if eid:
                ensure(False, "评审版本不可用", 409)
    ensure(not eid, "无此评审", 404)
    return sorted(out, key=lambda m: m["created_at"], reverse=True)
