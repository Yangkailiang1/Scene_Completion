"""Lossless case partitions. All coverage decisions still go through alignment.align."""

from collections import defaultdict
from contextlib import contextmanager

from scene_completion.common.io import digest, encode, load_rows, read, require, write
from scene_completion.common.paths import children, io_path, staged_directory
from workbench.storage import safe, segment

from .alignment import align, candidates, check, prepare_units

POLICY = "rr-scenario-only-v1/pack-1"


def key(x):
    return (x["pair"], x["left_id"], x["right_id"])


def rows_by_key(rows):
    result = {}
    for row in rows:
        check("edge", row)
        k = key(row)
        require(k not in result, "重复对应 " + str(k))
        result[k] = row
    return result


def compact(units):
    # Keep all evidence and the actual failure. Repeated IDs and internal generation metadata
    # do not belong in the review payload.
    skip = {
        "scenario_id",
        "scenario_format",
        "steps",
        "trigger",
        "outcomes",
        "case_name",
        "id",
        "candidate_id",
        "decision_ids",
        "group",
        "concern",
        "prefix",
        "checks",
        "validation_source",
        "source_id",
        "response_source",
        "event_id",
        "slot",
        "rule_id",
        "channel",
    }
    return {
        ch: {uid: {k: v for k, v in u.items() if k not in skip} for uid, u in data.items()}
        for ch, data in units.items()
    }


class Plan:
    def __init__(self, frozen, units, config, inputs):
        self.units = units
        self.payload = compact(units)
        self.context = defaultdict(list)
        for row in frozen["interactions"]:
            self.context[row["case_id"]].append(
                {
                    k: v
                    for k, v in row.items()
                    if k not in ("run_id", "template_revision", "input_revision", "version")
                }
            )
        self.groups = config.get("service_groups", [])
        scope = [
            POLICY,
            frozen["project_id"],
            frozen["run_id"],
            frozen["g_revision"],
            self.groups,
            inputs,
        ]
        self.revision = digest(scope)
        self.parts = {}
        self.manual = set()
        automatic = []
        groups = defaultdict(list)
        for x in candidates(units):
            pair, i, j = key(x)
            if x["automatic"]:
                automatic.append([pair, i, j])
                continue
            left, right = pair.split("_")
            cid = units[left][i]["case_id"]
            name = (
                "cases/" + segment(cid) + ".json"
                if cid == units[right][j]["case_id"]
                else "cross_case.json"
            )
            groups[name].append([pair, i, j])
            self.manual.add((pair, i, j))
        entries = {}
        for name, edges in sorted(groups.items()):
            pid = "p-" + digest([self.revision, name])[:20]
            part = dict(pack_id=pid, revision=self.revision, pairs=sorted(edges))
            entries[pid] = dict(path=name, count=len(edges), digest=digest(part))
            self.parts[pid] = part
        self.manifest = dict(
            policy=POLICY,
            revision=self.revision,
            units_digest=digest(self.payload),
            automatic=sorted(automatic),
            packs=entries,
        )

    def compatible(self, old, k):
        if self.groups != old.groups or k not in old.manual:
            return False
        for channel, uid in zip(k[0].split("_"), k[1:], strict=True):
            u = self.units[channel][uid]
            cid = u["case_id"]
            if u != old.units[channel][uid] or self.context[cid] != old.context[cid]:
                return False
        return True

    def ensure_files(self, folder):
        path = safe(folder, "packs")
        require(read(safe(path, "manifest.json")) == self.manifest, "评审包已过期或清单失效，请另建批次")
        require(read(safe(path, "units.json")) == self.payload, "单位内容失效")
        expected = {v["path"] for v in self.manifest["packs"].values()}
        actual = {p.relative_to(path).as_posix() for p in children(safe(path, "cases"), "*.json")}
        if io_path(safe(path, "cross_case.json")).exists():
            actual.add("cross_case.json")
        require(actual == expected, "分包遗漏或多余")
        for pid, item in self.manifest["packs"].items():
            require(read(safe(path, *item["path"].split("/"))) == self.parts[pid], "候选分包已变化")
        require(
            all(p.stem in self.parts for p in children(safe(path, "decisions"), "*.jsonl")),
            "存在未知包的决定",
        )

    def publish(self, folder):
        dest = safe(folder, "packs")
        if not io_path(dest).exists():
            with staged_directory(dest) as path:
                io_path(path / "cases").mkdir(parents=True)
                # The entire private staging directory is committed with one rename.
                io_path(path / "units.json").write_bytes(encode(self.payload).encode())
                for pid, item in self.manifest["packs"].items():
                    target = safe(path, *item["path"].split("/"))
                    io_path(target).write_bytes(encode(self.parts[pid]).encode())
                io_path(path / "manifest.json").write_bytes(encode(self.manifest).encode())
                io_path(path / "decisions").mkdir()
        self.ensure_files(folder)

    def accepted(self, raw):
        data = rows_by_key(raw)
        require(data.keys() <= self.manual, "对应不在独立候选集中")
        align(self.units, raw, [])
        return data

    def merge(self, folder, data, selected):
        require(not selected or selected in self.parts, "未知 pack_id")
        found = False
        for pid, part in self.parts.items():
            if selected and selected != pid:
                continue
            path = safe(folder, "packs", "decisions", pid + ".jsonl")
            if not io_path(path).exists():
                continue
            found = True
            valid = set(map(tuple, part["pairs"]))
            for k, x in rows_by_key(load_rows(path)).items():
                require(k in valid, "跨包、过期或自动候选不可提交")
                if k in data and data[k] != x:
                    require(
                        data[k]["status"] == "pending"
                        and x.get("revision", 1) > data[k].get("revision", 1)
                        and data[k].get("origin") != "human",
                        "已有不同结论，禁止覆盖",
                    )
                data[k] = x
        require(not selected or found, "尚未交付该包决定文件")

    def summary(self, data):
        remaining = {
            pid: sum(tuple(k) not in data for k in part["pairs"]) for pid, part in self.parts.items()
        }
        return dict(
            revision=self.revision,
            automatic=len(self.manifest["automatic"]),
            manual=len(self.manual),
            merged=len(data),
            pending=sum(x["status"] == "pending" for x in data.values()),
            missing=len(self.manual) - len(data),
            remaining=remaining,
        )


def load_plan(folder, frozen):
    config = read(safe(folder, "completion.json"))
    e = load_rows(safe(folder, "e.jsonl"))
    gt_path = safe(folder, "gt.jsonl")
    gt = load_rows(gt_path) if io_path(gt_path).exists() or config["gt_complete"] else []
    units, _ = prepare_units(frozen, e, gt, config)
    return Plan(frozen, units, config, [e, gt])


def verify_folder(folder, frozen, raw, *, strict=True):
    if not io_path(safe(folder, "packs")).exists():
        return
    plan = load_plan(folder, frozen)
    plan.ensure_files(folder)
    data = plan.accepted(raw)
    if strict:
        require(data.keys() == plan.manual, "分包尚未全部审阅并合并")
        proposed = data.copy()
        plan.merge(folder, proposed, None)
        require(data == proposed, "存在未合并的修订")


@contextmanager
def locked(folder):
    # An OS lock is released even if a mapping agent crashes mid-merge.
    import os

    with io_path(safe(folder, ".merge.lock")).open("a+b") as f:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX)
        yield


def process(folder, frozen, cmd, selected=None, reuse=None):
    with locked(folder):
        plan = load_plan(folder, frozen)
        path = safe(folder, "matches.jsonl")
        raw = load_rows(path)
        data = plan.accepted(raw)
        if cmd == "pack":
            plan.publish(folder)
            if reuse:
                previous = read(safe(reuse, "frozen.json"))
                require(
                    previous["project_id"] == frozen["project_id"]
                    and previous["scope"] == frozen["scope"],
                    "项目或范围变化",
                )
                old = load_plan(reuse, previous)
                old.ensure_files(reuse)
                prior = old.accepted(load_rows(safe(reuse, "matches.jsonl")))
                for k in sorted(plan.manual & prior.keys()):
                    if k not in data and prior[k]["status"] != "pending" and plan.compatible(old, k):
                        data[k] = prior[k]
        else:
            plan.ensure_files(folder)
        if cmd == "merge":
            plan.merge(folder, data, selected)
        if cmd == "check-packs":
            proposed = data.copy()
            plan.merge(folder, proposed, None)
            require(data == proposed, "存在尚未合并的修订")
        elif data != rows_by_key(raw):
            ordered = [data[k] for k in sorted(data)]
            align(plan.units, ordered, [])
            require(
                load_plan(folder, frozen).revision == plan.revision and load_rows(path) == raw,
                "评审材料已更新，请重新加载",
            )
            write(path, ordered)
        return plan.summary(data)
