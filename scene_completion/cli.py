import argparse
import sys
from pathlib import Path

from .common.io import FILES, ROOT, read
from .common.model import inspect
from .common.paths import io_path
from .concerns import CONCERNS
from .engine import run, verify


def main(argv=None, *, fixed_step=None):
    parser = argparse.ArgumentParser(description="RR 异常场景补全")
    parser.add_argument("--input", type=Path, default=ROOT / "datasets/mini-mall/input")
    parser.add_argument("--runs", type=Path, default=ROOT / "runs")
    parser.add_argument("--case")
    parser.add_argument("--interaction")
    parser.add_argument("--concern", choices=CONCERNS)
    parser.add_argument("--template")
    parser.add_argument("--rule")
    parser.add_argument("--fresh", action="store_true")
    if not fixed_step:
        parser.add_argument("command", choices=["run", "validate", "verify"], nargs="?", default="run")
        parser.add_argument("--snapshot", type=Path)
        parser.add_argument("--step", type=int, choices=range(1, 8))
        parser.add_argument("--from-step", type=int, choices=range(1, 8))
        parser.add_argument("--until", type=int, choices=range(1, 8), default=7)
    kwargs = vars(parser.parse_args(argv))
    cmd = kwargs.pop("command", "run")
    snapshot = kwargs.pop("snapshot", None)
    folder = kwargs.pop("input")
    try:
        if cmd == "validate":
            project, valid, errors, _ = inspect(folder)
            for cid in project.order:
                print(cid, errors.get(cid, "ok" if cid in valid else "pending"))
            return 1 if errors else (0 if len(valid) == len(project.order) else 2)
        if cmd == "verify":
            if not snapshot:
                parser.error("verify 需要 --snapshot")
            print("已校验场景数", verify(folder, snapshot))
            return 0
        if fixed_step:
            kwargs["step"] = fixed_step
        dest = run(folder, **kwargs)
        print(dest)
        records = read(dest / "manifest.json")["cases"]
        for rec in records:
            if rec["state"] == "failed":
                print(rec["error"], file=sys.stderr)
        if io_path(dest / FILES[7]).exists():
            out = read(dest / FILES[7])
            print("scenarios", len(out["scenarios"]), "complete", out["complete"])
        if any(r["state"] == "failed" for r in records):
            return 1
        if any(
            r["state"] == "pending" and (not kwargs["case"] or r["case_id"] == kwargs["case"])
            for r in records
        ):
            return 2
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        print(str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
