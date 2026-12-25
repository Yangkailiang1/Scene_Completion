"""Bounded discovery. No customer directory name is treated as a project ID."""

from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256

from scene_completion.common.io import ROOT, digest, validate
from scene_completion.common.model import inspect
from scene_completion.common.paths import children, io_path, is_link, resolved, walk

from .snapshots import load
from .storage import Error, ensure, get, safe, segment, stamp

INVALID = (OSError, ValueError, KeyError, TypeError, AttributeError)


def dirs(p):
    return (
        sorted(
            d
            for d in children(p)
            if not is_link(d) and io_path(d).is_dir() and not d.name.startswith((".", "tmp-"))
        )
        if io_path(p).is_dir()
        else []
    )


@lru_cache(maxsize=4096)
def checksum(path, stat):
    return sha256(io_path(path).read_bytes()).hexdigest()


def files(path):
    result = {}
    for f in walk(path):
        ensure(not is_link(f), "快照存在符号链接")
        if io_path(f).is_file() and f.suffix in (".json", ".jsonl"):
            result[f.relative_to(path).as_posix()] = checksum(f, stamp(f))
    return result


def heartbeat(folder, pid, ids):
    d = get(safe(folder, "agent_status.json"))
    if not d:
        return None
    ensure(d["project_id"] == pid and d["task_id"] and d.get("run_id") in [None, *ids], "自报归属无效")
    ensure(
        d["phase"] in "mapping generation analysis extract_e extract_gt alignment scoring".split()
        and d["state"] in "active waiting failed done".split(),
        "自报状态无效",
    )
    t = datetime.fromisoformat(d["updated_at"])
    ensure(t.utcoffset() == timezone.utc.utcoffset(None), "非 UTC 时间")
    return {
        k: v
        for k, v in d.items()
        if k in "task_id phase state updated_at case_id run_id message".split() and isinstance(v, str)
    } | dict(expired=d["state"] == "active" and (datetime.now(timezone.utc) - t).total_seconds() > 120)


class Catalog:
    def __init__(self, root=ROOT):
        self.root = resolved(root)
        self.cache = {}
        self.refresh()

    def refresh(self):
        self.projects = {}
        self.warnings = []
        self.paths = {}
        self.baselines = {}
        self.conflicts = set()
        self.folders = {}
        for folder in dirs(safe(self.root, "datasets")):
            try:
                project = get(safe(folder, "input", "project.json")) or {}
                index = get(safe(folder, "baseline", "index.json")) or {}
                pid = segment(project.get("project_id") or index.get("project_id") or folder.name)
                ensure(pid not in self.folders, "重复项目")
                self.folders[pid] = folder
                self.projects.setdefault(pid, [])
                if index:
                    ensure(index["project_id"] == pid, "基线归属异常")
                    for item in index["snapshots"]:
                        rid = segment(item["run_id"])
                        path = safe(folder, "baseline", rid)
                        self.baselines[pid, rid] = (path, item, rid == index["default_run_id"])
            except INVALID:
                self.warnings.append(f"{folder.name} 项目或基线索引无效")
        for base in dirs(safe(self.root, "runs")):
            paths = [base, *(d for d in dirs(base) if d.name != "cases")]
            for path in paths:
                try:
                    f = safe(path, "manifest.json")
                    if not io_path(f).is_file():
                        continue
                    m = get(f)
                    validate("manifest", m)
                    pid, rid = segment(m["project_id"]), segment(m["run_id"])
                    ensure(path.name == rid, "目录不匹配")
                    key = (pid, rid)
                    if key in self.paths:
                        if files(path) != files(self.paths[key]):
                            self.conflicts.add(key)
                            self.warnings.append(
                                f"运行冲突 {self.paths[key].relative_to(self.root)} / {path.relative_to(self.root)}"
                            )
                        continue
                    self.paths[key] = path
                    self.projects.setdefault(pid, []).append(rid)
                except INVALID:
                    self.warnings.append(f"{path.relative_to(self.root)} 运行清单不可用")
        for pid, ids in self.projects.items():
            ids[:] = sorted(
                (rid for rid in ids if (pid, rid) not in self.conflicts),
                key=lambda rid: (rid[:15], stamp(self.paths[pid, rid] / "manifest.json")[0]),
                reverse=True,
            )
        return self

    def ids(self, pid):
        ensure(pid in self.projects, "项目不存在", 404)
        return self.projects[pid]

    def snapshot(self, pid, ref):
        self.ids(pid)
        if ref == "baseline" or ref.startswith("baseline:"):
            for (p, rid), (path, item, default) in self.baselines.items():
                if p != pid or not (ref == "baseline:" + rid or (ref == "baseline" and default)):
                    continue
                ensure(files(path) == item["sha256"], "基线文件校验失败", 409)
                snap = load(path, "baseline:" + rid, safe(path, "input"))
                ensure(
                    snap.project == pid
                    and snap.id == rid
                    and all(
                        snap.manifest[k] == item[k]
                        for k in ("input_revision", "template_revision", "project_revision")
                    ),
                    "基线版本不符",
                    409,
                )
                return snap
            raise Error("无此基线", 404)
        key = pid, ref
        ensure(key not in self.conflicts, "运行存在冲突", 409)
        ensure(key in self.paths, "运行不存在", 404)
        inp = safe(self.folders[pid], "input") if pid in self.folders else None
        archived = safe(self.root, "provenance_snapshots", pid, ref, "input")
        if io_path(archived).is_dir():
            inp = archived
        s = load(self.paths[key], ref, inp, self.cache.get(key))
        ensure(s.project == pid and s.id == ref, "项目归属已变", 409)
        if len(self.cache) > 32:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = s
        return s

    def bases(self, pid):
        self.ids(pid)
        out = []
        for (p, rid), (_, item, default) in self.baselines.items():
            if p != pid:
                continue
            try:
                self.snapshot(pid, "baseline:" + rid)
            except INVALID:
                valid = False
            else:
                valid = True
            out.append(
                dict(
                    ref="baseline:" + rid,
                    run_id=rid,
                    default=default,
                    valid=valid,
                    code_commit=item["code_commit"],
                )
            )
        return out

    def runs(self, pid):
        rows = []
        for rid in self.ids(pid):
            path = self.paths[pid, rid]
            try:
                m = get(safe(path, "manifest.json"))
                cp = get(safe(path, "checkpoint.json"))
                out = get(safe(path, "07_scenarios.json"))
                rows.append(
                    dict(
                        ref=rid,
                        run_id=rid,
                        scope=cp["scope"],
                        requested_until=cp["requested_until"],
                        complete=out and out["complete"],
                        total=len(out["scenarios"]) if out else None,
                        updated=stamp(path / "manifest.json")[0] // 1000000,
                        committed=sum(c["last_completed_step"] for c in m["cases"]),
                    )
                )
            except INVALID:
                self.warnings.append(f"{rid} 正在更新")
        return rows

    def live(self, pid):
        runs = self.runs(pid)
        result = dict(
            project_id=pid,
            runs=runs,
            latest=runs[0]["ref"] if runs else None,
            latest_complete=next((r["ref"] for r in runs if r["complete"]), None),
            agent=None,
            ready=[],
            pending=[],
            errors={},
            warnings=list(self.warnings),
            mapping=None,
        )
        if runs:
            last = runs[0]
            pending = last["complete"] is None
            idle = datetime.now(timezone.utc).timestamp() - last["updated"] / 1000
            result["unknown"] = pending and last["requested_until"] == 7 and idle > 120
        if pid not in self.folders:
            return result
        folder = self.folders[pid]
        try:
            result["agent"] = heartbeat(folder, pid, self.ids(pid))
        except INVALID:
            result["warnings"].append("Agent 自报无效")
        try:
            path = safe(folder, "input")
            if not io_path(safe(path, "project.json")).is_file():
                return result
            ensure(not any(is_link(x) for x in children(safe(path, "cases"), "*.json")), "用例链接无效")
            project, ctx, errors, revs = inspect(path)
            result.update(
                ready=list(ctx),
                pending=[c for c in project.order if c not in ctx and c not in errors],
                errors=errors,
                input_revision=digest([digest(project.raw), revs, errors]),
            )
            report = get(safe(folder, "mapping_report.json"))
            if report and report["project_id"] == pid:
                result["mapping"] = {k: report.get(k) for k in ("complete", "errors", "pending")}
        except INVALID:
            result["warnings"].append("共享模型或映射报告不可用")
        return result
