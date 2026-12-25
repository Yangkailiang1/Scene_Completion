from dataclasses import dataclass
from functools import cached_property
from time import sleep

from scene_completion.common.io import FILES, digest, validate

from .storage import Error, ensure, get, safe, stamp


@dataclass
class Snapshot:
    path: object
    ref: str
    manifest: dict
    cp: dict
    inputs: object
    stages: dict
    output: dict | None
    stale: bool = False
    archive: object = None

    @property
    def project(self):
        return self.manifest["project_id"]

    @property
    def id(self):
        return self.manifest["run_id"]

    @property
    def locked(self):
        return self.ref.startswith("baseline:")

    @property
    def scope(self):
        return self.cp["scope"]

    @cached_property
    def cases(self):
        return {r["case_id"]: r for r in self.manifest["cases"]}

    @cached_property
    def scenarios(self):
        return [row for cid in self.cases for row in self.rows(cid, 7)]

    @cached_property
    def by_id(self):
        return {r["scenario_id"]: r for r in self.scenarios}

    def rows(self, cid, i):
        return self.stages.get(cid, {}).get(i, [])

    @cached_property
    def isolation_gaps(self):
        return [
            {k: d[k] for k in ("case_id", "step_id", "targets", "operation", "decision_id")}
            for cid in self.cases
            for d in self.rows(cid, 3)
            if d["status"] == "missing_input"
            and d["concern"] == "horizontal"
            and d["template_id"] == "out_of_scope"
        ]

    def source(self, cid=None):
        parts = ("cases", cid + ".json") if cid else ("project.json",)
        expected = (
            self.cases.get(cid, {}).get("case_revision") if cid else self.manifest["project_revision"]
        )
        if not expected:
            return None
        for archived in (False, True):
            try:
                folder = self.inputs
                if archived:
                    if not self.archive:
                        continue
                    info = get(safe(self.archive, "index.json"))
                    if not info or any(
                        info[k] != self.manifest[k] for k in ("project_id", "run_id", "input_revision")
                    ):
                        continue
                    folder = safe(self.archive, "input")
                if folder:
                    value = get(safe(folder, *parts))
                    if value and digest(value) == expected:
                        return value
            except (ValueError, TypeError, KeyError, OSError):
                continue
        return None

    def progress(self):
        target = self.cp["requested_until"]
        cases = []
        done = 0
        size = 0
        for cid, rec in self.cases.items():
            selected = self.scope["case"] in (None, cid)
            n = rec["last_completed_step"]
            if selected:
                done += min(n, target)
                size += target
            state = rec["state"]
            if not selected:
                state = "excluded"
            elif state != "failed" and n == target:
                state = "done" if n == 7 else "reached"
            info = self.cp["steps"].get(cid, {})
            stages = [
                dict(step=i, count=len(self.rows(cid, i)), reused=info[str(i)]["reused"])
                for i in range(1, n + 1)
            ]
            problems = sum(d["status"] in ("error", "missing_input") for d in self.rows(cid, 3))
            src = self.source(cid) or {}
            cases.append(
                {
                    **rec,
                    "state": state,
                    "name": src.get("name", cid),
                    "stages": stages,
                    "problems": problems,
                }
            )
        return dict(
            project_id=self.project,
            run_id=self.id,
            ref=self.ref,
            baseline=self.locked,
            scope=self.scope,
            requested_until=target,
            complete=self.output["complete"] if self.output else None,
            isolation_gaps=self.isolation_gaps,
            committed=done,
            planned=size,
            cases=cases,
            total=len(self.scenarios),
            stale=self.stale,
            input_revision=self.manifest["input_revision"],
            template_revision=self.manifest["template_revision"],
        )


def capture(path, ref, inputs):
    m = safe(path, "manifest.json")
    before = stamp(m)
    manifest = get(m)
    validate("manifest", manifest)
    ensure(path.name == manifest["run_id"], "运行目录与清单不一致")
    checkpoint = safe(path, "checkpoint.json")
    checkpoint_stamp = stamp(checkpoint)
    cp = get(checkpoint)
    ensure(cp and cp["requested_until"] in range(1, 8), "检查点不可用", 409)
    stages = {}
    for rec in manifest["cases"]:
        cid = rec["case_id"]
        n = rec["last_completed_step"]
        ensure(
            n <= cp["requested_until"] and (not n or cp["scope"]["case"] in (None, cid)), "步骤范围异常"
        )
        stages[cid] = {}
        for i in range(1, n + 1):
            data = get(safe(path, "cases", cid, FILES[i]))
            mark = cp["steps"][cid][str(i)]
            ensure(
                isinstance(data, list) and digest(data) == mark["digest"],
                f"{cid}/{i:02} 摘要不一致",
                409,
            )
            ensure(
                all(
                    row["case_id"] == cid
                    and (
                        i == 7
                        or all(
                            row[k] == manifest[k]
                            for k in ("project_id", "run_id", "input_revision", "template_revision")
                        )
                    )
                    for row in data
                ),
                "分片归属异常",
            )
            stages[cid][i] = data
    top = get(safe(path, FILES[7]))
    ensure(before == stamp(m) and checkpoint_stamp == stamp(checkpoint), "运行更新中", 409)
    result = Snapshot(path, ref, manifest, cp, inputs, stages, top)
    ensure(len(result.by_id) == len(result.scenarios), "场景 ID 重复")
    formats = {r.get("scenario_format") for r in result.scenarios}
    ensure(len(formats) <= 1, "场景分片格式混用", 409)
    if top is not None:
        validate(7, top)
        ensure(
            all(
                top[k] == manifest[k]
                for k in ("project_id", "run_id", "input_revision", "template_revision")
            )
            and top["scenarios"] == result.scenarios,
            "汇总与分片不一致",
            409,
        )
    elif result.scenarios:
        from scene_completion.common.io import validator

        ensure(
            validator(7).evolve(schema={"$ref": "#/$defs/shard"}).is_valid(result.scenarios),
            "场景分片格式无效",
            409,
        )
    return result


def load(path, ref, inputs, previous=None):
    for attempt in range(3):
        try:
            return capture(path, ref, inputs)
        except (KeyError, ValueError, OSError, TypeError, AttributeError) as e:
            if attempt == 2:
                if previous:
                    from dataclasses import replace

                    return replace(previous, stale=True)
                raise Error("当前快照不完整或摘要校验失败", 409) from e
            sleep(0.025)
