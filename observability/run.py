"""Instrument exactly one invocation of the existing CLI, including partial runs."""

import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Thread
from time import perf_counter_ns
from unittest.mock import patch
from uuid import uuid4

from scene_completion import cli, engine
from scene_completion.common.io import ROOT, write
from workbench.storage import safe


def utc():
    return datetime.now(UTC).isoformat()


class Recorder:
    def __init__(self, root):
        self.root = root
        self.started = perf_counter_ns()
        self.info = dict(attempt_id=uuid4().hex, started_at=utc(), state="running")
        self.bound = False
        self.warned = False
        self.stop = Event()

    def heartbeat(self):
        while not self.stop.wait(20):
            if self.bound:
                self.save(
                    dict(updated_at=utc()), self.info["project_id"], self.info["run_id"], "pulse.json"
                )

    def save(self, obj, *parts):
        try:
            write(safe(self.root, "telemetry", *parts), obj)
        except (OSError, ValueError, TypeError) as exc:
            if not self.warned:
                print("计时记录未完整保存", exc, file=sys.stderr)
                self.warned = True

    def flush(self):
        if self.bound:
            self.save(self.info, self.info["project_id"], self.info["run_id"], "run.json")
        else:
            self.save(self.info, "_attempts", self.info["attempt_id"] + ".json")

    def persisted(self, path, obj):
        write(path, obj)
        if not self.bound and path.name == "manifest.json":
            self.bound = True
            self.info.update(project_id=obj["project_id"], run_id=obj["run_id"])
            self.flush()

    def record(self, row):
        self.save(
            row, row["project_id"], row["run_id"], "cases", row["case_id"], str(row["step_no"]) + ".json"
        )

    @contextmanager
    def span(self, cid, i):
        row = self.info | dict(case_id=cid, step_no=i, started_at=utc())
        self.record(row)
        start = perf_counter_ns()
        try:
            yield row
        except BaseException as exc:
            row.update(state="failed", error=str(exc)[:400])
            raise
        else:
            row["state"] = "done"
        finally:
            row.update(elapsed_ns=perf_counter_ns() - start, finished_at=utc())
            self.record(row)

    def invoke(self, argv):
        generate, reusable = engine.generate, engine.reusable

        def measured(ctx, i, *args):
            with self.span(ctx.id, i):
                return generate(ctx, i, *args)

        def lookup(old, ctx, *args):
            with self.span(ctx.id, 0) as row:
                parent, rows = reusable(old, ctx, *args)
                row.update(reused_from=parent, steps=list(rows))
                return parent, rows

        execute = cli.run

        def with_sources(folder, **kwargs):
            dest = execute(folder, **kwargs)
            started = perf_counter_ns()
            try:
                from provenance.maps import archive
                from scene_completion.common.io import read

                result = archive(self.root, folder.parent, read(dest / "manifest.json"))
            except Exception as exc:
                print("追溯归档失败，保留本轮生成结果", exc, file=sys.stderr)
                result = dict(state="failed", error=str(exc)[:400])
            self.info["provenance"] = result | {"elapsed_ns": perf_counter_ns() - started}
            return dest

        code = 1
        Thread(target=self.heartbeat, daemon=True).start()
        try:
            with (
                patch.object(cli, "run", with_sources),
                patch.object(engine, "generate", measured),
                patch.object(engine, "reusable", lookup),
                patch.object(engine, "write", self.persisted),
            ):
                code = cli.main(argv)
                return code
        except BaseException as e:
            if isinstance(e, SystemExit):
                code = e.code
            self.info["error"] = str(e)[:400] or type(e).__name__
            raise
        finally:
            self.stop.set()
            self.info.update(
                elapsed_ns=perf_counter_ns() - self.started,
                finished_at=utc(),
                exit_code=code,
                state="done" if code == 0 else "partial" if code == 2 and self.bound else "failed",
            )
            if self.bound or code:
                self.flush()


def main(argv=None, root=ROOT):
    return Recorder(Path(root)).invoke(argv)


if __name__ == "__main__":
    raise SystemExit(main())
