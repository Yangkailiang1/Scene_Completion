"""Freeze G, accept independently extracted evidence, then validate and publish."""

import argparse
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from observability.offline import phase
from scene_completion.common.io import ROOT, digest, encode, load_rows, read, require, write
from workbench.discovery import Catalog, files
from workbench.storage import safe, segment

from .alignment import align, candidates, freeze, prepare_units
from .metrics import calculate
from .packs import process, verify_folder


def prepare(root, pid, ref, batch):
    folder = safe(root, "evaluation", "data", pid, batch)
    s = Catalog(root).snapshot(pid, ref)
    frozen = freeze(s)
    locked = safe(folder, "frozen.json")
    if locked.exists():
        require(read(locked) == frozen, "该批次已冻结其他运行，请设置新的 batch")
    else:
        write(locked, frozen)
    for k, v in [
        ("e.jsonl", []),
        ("gt.jsonl", []),
        ("matches.jsonl", []),
        ("completion.json", dict(e_complete=False, gt_complete=False, alignment_complete=False)),
    ]:
        if not safe(folder, k).exists():
            write(folder / k, v)
    return folder


def evaluate(root, pid, batch, command, eval_id=None, *, pack_id=None, reuse=None):
    folder = safe(root, "evaluation", "data", pid, batch)
    frozen = read(safe(folder, "frozen.json"))
    current = Catalog(root).snapshot(pid, frozen["ref"])
    require(freeze(current) == frozen, "冻结 G 与快照不一致")
    if command in ("pack", "merge", "check-packs"):
        previous = safe(folder.parent, reuse) if reuse else None
        return process(folder, frozen, command, pack_id, previous)
    config = read(safe(folder, "completion.json"))
    e, raw = (load_rows(safe(folder, k + ".jsonl")) for k in ("e", "matches"))
    gt_path = safe(folder, "gt.jsonl")
    gt = load_rows(gt_path) if gt_path.exists() or config["gt_complete"] else []
    units, pending = prepare_units(frozen, e, gt, config)
    if command == "candidates":
        return dict(units=units, pairs=list(candidates(units)))
    verify_folder(folder, frozen, raw, strict=config["alignment_complete"])
    edges = align(units, raw, pending)
    rows, metrics, report = calculate(units, edges, pending, config, frozen["complete"])
    result = dict(
        project_id=pid, run_id=current.id, metrics=metrics, pending=len(pending), rows=len(rows)
    )
    if command == "validate":
        return result
    require(eval_id and not eval_id.startswith((".", "tmp-")), "发布请指定 --eval-id")
    dest = safe(root, "evaluation", "results", pid, current.id, eval_id)
    require(not dest.exists(), "评审版本已存在，禁止覆盖")
    if config.get("parent_eval_id"):
        require(safe(dest.parent, config["parent_eval_id"], "manifest.json").is_file(), "父评审不存在")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Publish a complete immutable directory, never individual files in a live revision.
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=dest.parent) as tmp:
        stage = Path(tmp) / "payload"
        for filename, data in [
            ("g_units.jsonl", list(units["G"].values())),
            ("e.jsonl", list(units["E"].values())),
            ("gt.jsonl", list(units["GT"].values())),
            ("matches.jsonl", edges),
            ("pending.jsonl", pending),
            ("rows.jsonl", rows),
            ("metrics.json", metrics),
            ("report.json", report),
        ]:
            write(stage / filename, data)
        manifest = {k: v for k, v in frozen.items() if k not in ("scenarios", "interactions")}
        manifest.update(
            eval_id=eval_id,
            batch=batch,
            coverage_policy="coverage-g-obligation-v3",
            evaluation_scope="rr-scenario-only-v1",
            input_policy="rr-request-v1",
            created_at=datetime.now(timezone.utc).isoformat(),
            e_revision=digest(e),
            gt_revision=digest(gt),
            mapping_revision=digest([raw, config]),
            completion=config,
            sha256=files(stage),
        )
        write(stage / "manifest.json", manifest)
        stage.rename(dest)
    return result | dict(eval_id=eval_id)


def main(argv=None, root=ROOT):
    p = argparse.ArgumentParser()
    p.add_argument(
        "command", choices=["prepare", "candidates", "validate", "score", "pack", "merge", "check-packs"]
    )
    p.add_argument("--project", required=True)
    p.add_argument("--batch", required=True)
    p.add_argument("--run")
    p.add_argument("--eval-id")
    p.add_argument("--pack")
    p.add_argument("--reuse-batch")
    args = p.parse_args(argv)
    if args.pack and args.command != "merge" or args.reuse_batch and args.command != "pack":
        p.error("--pack 仅用于 merge，--reuse-batch 仅用于 pack")
    try:
        pid, batch = segment(args.project), segment(args.batch)
        if args.command == "prepare":
            require(args.run, "请选择 --run")
            print(prepare(root, pid, args.run, batch))
        else:
            rid = read(safe(root, "evaluation", "data", pid, batch, "frozen.json"))["run_id"]
            with phase(root, pid, rid, "evaluation." + args.command, batch):
                result = evaluate(
                    root,
                    pid,
                    batch,
                    args.command,
                    args.eval_id,
                    pack_id=args.pack,
                    reuse=args.reuse_batch,
                )
            print(encode(result))
            if args.command == "check-packs" and result["missing"]:
                return 2
        return 0
    except (OSError, ValueError, TypeError, KeyError) as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
