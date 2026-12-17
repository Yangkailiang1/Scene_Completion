"""Standard CLI for rr-single-v1/v2 frozen input validation, 7-stage pipeline, and workbench publish.

Designed for both direct developer use and takeover by OpenCode / coding agents.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_completion.workflow.rr_single.llm_helper import EcnuJsonRunner
from scene_completion.workflow.rr_single.stages import (
    canonical_json_bytes,
    stage_anchors,
    stage_causes,
    stage_concerns,
    stage_diff,
    stage_facts,
    stage_generate,
    stage_paths,
)
from scene_completion.workflow.rr_single.trace import build_trace
from scene_completion.workflow.rr_single.validate import validate_input_dir


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json_bytes(doc))


def _make_llm(mode: str, env_file: Path | None, model: str) -> EcnuJsonRunner | None:
    if mode != "ecnu-max":
        return None
    return EcnuJsonRunner(model_name=model, env_file=env_file)


def _print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_extract(args: argparse.Namespace) -> int:
    from scene_completion.workflow.rr_single.agent_extract import extract_from_spec

    llm = _make_llm(args.mode, args.env_file, args.model)
    meta = extract_from_spec(args.spec_dir, args.case, args.out_dir, llm=llm)
    if llm is not None:
        meta["model_summary"] = llm.summary()
        _write_json(args.out_dir / "extraction_meta.json", meta)
    _print({"command": "extract-from-spec", "out_dir": str(args.out_dir), **meta})
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    result = validate_input_dir(args.input_dir, args.case)
    _print({"command": "validate", "input_dir": str(args.input_dir), "case": args.case, **result})
    return 0 if result["valid"] else 2


def cmd_single_stage(args: argparse.Namespace) -> int:
    check = validate_input_dir(args.input_dir, args.case, include_existing=args.command == "diff")
    if not check["valid"]:
        _print(
            {"command": args.command, "error": "input validation failed", "errors": check["errors"]}
        )
        return 2

    project = _load_json(args.input_dir / "project.json")
    case = _load_json(args.input_dir / "cases" / args.case / "case.json")
    case_out = args.out_dir / args.case
    case_out.mkdir(parents=True, exist_ok=True)
    run_id = args.run_id or f"run-{uuid.uuid4().hex[:8]}"
    llm = _make_llm(args.mode, args.env_file, args.model)

    stage = args.command
    if stage == "facts":
        doc = stage_facts(project, case, run_id=run_id, llm=llm)
        target = case_out / "01-facts.json"
    elif stage == "anchors":
        facts = _load_json(case_out / "01-facts.json")
        doc = stage_anchors(project, case, facts, run_id=run_id)
        target = case_out / "02-anchors.json"
    elif stage == "concerns":
        facts = _load_json(case_out / "01-facts.json")
        anchors = _load_json(case_out / "02-anchors.json")
        doc = stage_concerns(project, case, facts, anchors, run_id=run_id)
        target = case_out / "03-concerns.json"
    elif stage == "causes":
        facts = _load_json(case_out / "01-facts.json")
        anchors = _load_json(case_out / "02-anchors.json")
        concerns = _load_json(case_out / "03-concerns.json")
        doc = stage_causes(project, case, facts, anchors, concerns, run_id=run_id)
        target = case_out / "04-causes.json"
    elif stage == "paths":
        facts = _load_json(case_out / "01-facts.json")
        anchors = _load_json(case_out / "02-anchors.json")
        concerns = _load_json(case_out / "03-concerns.json")
        causes = _load_json(case_out / "04-causes.json")
        doc = stage_paths(project, case, facts, anchors, concerns, causes, run_id=run_id, llm=llm)
        target = case_out / "05-paths.json"
    elif stage == "generate":
        facts = _load_json(case_out / "01-facts.json")
        anchors = _load_json(case_out / "02-anchors.json")
        concerns = _load_json(case_out / "03-concerns.json")
        causes = _load_json(case_out / "04-causes.json")
        paths = _load_json(case_out / "05-paths.json")
        doc = stage_generate(project, case, facts, anchors, concerns, causes, paths, run_id=run_id)
        target = case_out / "06-generated.json"
    elif stage == "diff":
        ex_path = args.input_dir / "cases" / args.case / "existing.json"
        if not ex_path.exists():
            _print({"command": "diff", "skipped": True, "reason": "existing.json not found"})
            return 0
        gen_path = case_out / "06-generated.json"
        generated = _load_json(gen_path)
        causes = _load_json(case_out / "04-causes.json")
        existing = _load_json(ex_path)
        doc = stage_diff(
            generated,
            causes,
            existing,
            generated_bytes=gen_path.read_bytes(),
            existing_bytes=ex_path.read_bytes(),
            run_id=run_id,
            llm=llm,
        )
        target = case_out / "07-diff.json"
    else:
        raise ValueError(f"Unknown stage {stage}")

    _write_json(target, doc)
    if stage == "generate":
        (case_out / "07-diff.json").unlink(missing_ok=True)
    if stage == "diff":
        meta_path = case_out / "run-meta.json"
        meta = _load_json(meta_path) if meta_path.exists() else {}
        calls = [c for c in meta.get("calls", []) if not c["stage"].startswith("07-")]
        meta_file = args.input_dir / "extraction_meta.json"
        trace = build_trace(
            dict(
                project=project,
                case=case,
                existing=existing,
                extraction_meta=_load_json(meta_file) if meta_file.exists() else {},
                generated=generated,
                diff=doc,
                run_meta={"calls": calls + (llm.calls if llm else [])},
                **{
                    key: _load_json(case_out / f"{i:02}-{key}.json")
                    for i, key in enumerate(["facts", "anchors", "concerns", "causes", "paths"], 1)
                },
            )
        )
        _write_json(case_out / "trace.json", trace)
        _write_json(meta_path, trace["usage"])
    _print(
        {
            "command": stage,
            "output": str(target),
            "run_id": run_id,
            "model_summary": llm.summary() if llm else {"mode": "rule-only", "model_calls": 0},
        }
    )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    check = validate_input_dir(args.input_dir, args.case, include_existing=args.command == "diff")
    if not check["valid"]:
        _print({"command": "run", "valid": False, "errors": check["errors"]})
        return 2

    project = _load_json(args.input_dir / "project.json")
    case = _load_json(args.input_dir / "cases" / args.case / "case.json")
    ex_path = args.input_dir / "cases" / args.case / "existing.json"
    case_out = args.out_dir / args.case
    case_out.mkdir(parents=True, exist_ok=True)
    run_id = args.run_id or f"run-{uuid.uuid4().hex[:8]}"
    llm = _make_llm(args.mode, args.env_file, args.model)

    facts = stage_facts(project, case, run_id=run_id, llm=llm)
    _write_json(case_out / "01-facts.json", facts)

    anchors = stage_anchors(project, case, facts, run_id=run_id)
    _write_json(case_out / "02-anchors.json", anchors)

    concerns = stage_concerns(project, case, facts, anchors, run_id=run_id)
    _write_json(case_out / "03-concerns.json", concerns)

    causes = stage_causes(project, case, facts, anchors, concerns, run_id=run_id)
    _write_json(case_out / "04-causes.json", causes)

    paths = stage_paths(project, case, facts, anchors, concerns, causes, run_id=run_id, llm=llm)
    _write_json(case_out / "05-paths.json", paths)

    generated = stage_generate(
        project, case, facts, anchors, concerns, causes, paths, run_id=run_id
    )
    gen_path = case_out / "06-generated.json"
    _write_json(gen_path, generated)
    # A fresh G invalidates the previous comparison, including when E is absent or invalid.
    (case_out / "07-diff.json").unlink(missing_ok=True)

    diff_doc = None
    existing = None
    diff_error = None
    if not args.g_only and ex_path.exists():
        try:
            validation = validate_input_dir(args.input_dir, args.case)
            if validation["valid"]:
                existing = _load_json(ex_path)
            else:
                diff_error = validation["errors"]
        except (ValueError, OSError) as exc:
            diff_error = str(exc)
    if existing is not None:
        diff_doc = stage_diff(
            generated,
            causes,
            existing,
            generated_bytes=gen_path.read_bytes(),
            existing_bytes=ex_path.read_bytes(),
            run_id=run_id,
            llm=llm,
        )
        _write_json(case_out / "07-diff.json", diff_doc)

    meta_path = args.input_dir / "extraction_meta.json"
    meta = _load_json(meta_path) if meta_path.exists() else {}
    calls = meta.get("model_summary", {}).get("calls", []) + (llm.calls if llm else [])
    trace = build_trace(
        dict(
            project=project,
            case=case,
            existing=existing,
            extraction_meta=meta,
            facts=facts,
            anchors=anchors,
            concerns=concerns,
            causes=causes,
            paths=paths,
            generated=generated,
            diff=diff_doc,
            run_meta={"calls": calls},
        )
    )
    model_summary = trace["usage"]
    if diff_error:
        model_summary["diff_error"] = diff_error
    _write_json(case_out / "trace.json", trace)
    _write_json(case_out / "run-meta.json", model_summary)

    published = None
    if args.data_dir:
        from scene_completion.workflow.rr_single.publisher import publish_to_workbench

        published = publish_to_workbench(
            data_dir=args.data_dir,
            project_name=args.name or project.get("name", project["project_id"]),
            input_dir=args.input_dir,
            run_dir=args.out_dir,
            case_id=args.case,
            model_summary=model_summary,
            include_existing=diff_doc is not None,
        )

    _print(
        {
            "command": "run",
            "run_id": run_id,
            "case_id": args.case,
            "out_dir": str(case_out),
            "counts": {
                "facts": len(facts["facts"]),
                "anchors": len(anchors["anchors"]),
                "concerns": len(concerns["concerns"]),
                "causes": len(causes["causes"]),
                "paths": len(paths["paths"]),
                "scenarios": len(generated["scenarios"]),
            },
            "diff_summary": diff_doc["summary"] if diff_doc else None,
            "model_summary": model_summary,
            "workbench_project": (
                {"id": published["id"], "name": published["name"]} if published else None
            ),
        }
    )
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    from scene_completion.workflow.rr_single.publisher import publish_to_workbench

    meta_path = args.out_dir / args.case / "run-meta.json"
    model_summary = (
        _load_json(meta_path) if meta_path.exists() else {"mode": "rule-only", "model_calls": 0}
    )
    project = _load_json(args.input_dir / "project.json")
    published = publish_to_workbench(
        data_dir=args.data_dir,
        project_name=args.name or project.get("name", project["project_id"]),
        input_dir=args.input_dir,
        run_dir=args.out_dir,
        case_id=args.case,
        model_summary=model_summary,
        include_existing=(args.out_dir / args.case / "07-diff.json").exists(),
    )
    _print({"command": "publish", "project_id": published["id"], "name": published["name"]})
    return 0


def _add_common_llm(p: argparse.ArgumentParser) -> None:
    p.add_argument("--mode", choices=["rule-only", "ecnu-max"], default="rule-only")
    p.add_argument("--model", default="ecnu-max")
    p.add_argument("--env-file", type=Path, default=None)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_ext = sub.add_parser(
        "extract-from-spec",
        help="Prepare the food-delivery demo only. For other projects use upstream rr-single-v1 input.",
    )
    p_ext.add_argument("--spec-dir", required=True, type=Path)
    p_ext.add_argument("--case", required=True)
    p_ext.add_argument("--out-dir", required=True, type=Path)
    _add_common_llm(p_ext)
    p_ext.set_defaults(func=cmd_extract)

    p_val = sub.add_parser(
        "validate", help="Strictly validate frozen project.json, case.json, existing.json"
    )
    p_val.add_argument("--input-dir", required=True, type=Path)
    p_val.add_argument("--case", required=True)
    p_val.set_defaults(func=cmd_validate)

    for stage in ("facts", "anchors", "concerns", "causes", "paths", "generate", "diff"):
        ps = sub.add_parser(stage, help=f"Run single pipeline stage: {stage}")
        ps.add_argument("--input-dir", required=True, type=Path)
        ps.add_argument("--case", required=True)
        ps.add_argument("--out-dir", required=True, type=Path)
        ps.add_argument("--run-id", default=None)
        _add_common_llm(ps)
        ps.set_defaults(func=cmd_single_stage)

    p_run = sub.add_parser(
        "run", help="Run full 01->07 pipeline and optionally publish to workbench"
    )
    p_run.add_argument("--input-dir", required=True, type=Path)
    p_run.add_argument("--case", required=True)
    p_run.add_argument("--out-dir", required=True, type=Path)
    p_run.add_argument("--run-id", default=None)
    p_run.add_argument("--data-dir", type=Path, default=None)
    p_run.add_argument("--g-only", action="store_true", help="Skip reading or comparing E")
    p_run.add_argument("--name", default=None)
    _add_common_llm(p_run)
    p_run.set_defaults(func=cmd_run)

    p_pub = sub.add_parser(
        "publish", help="Publish completed 01->07 artifacts to workbench data-dir"
    )
    p_pub.add_argument("--input-dir", required=True, type=Path)
    p_pub.add_argument(
        "--case", required=True, help="One use case ID or all for the entire project"
    )
    p_pub.add_argument("--out-dir", required=True, type=Path)
    p_pub.add_argument("--data-dir", required=True, type=Path)
    p_pub.add_argument("--name", default=None)
    p_pub.set_defaults(func=cmd_publish)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    # A portable skill includes the rule engine but no network client or workbench.
    if (Path(__file__).resolve().parents[1] / "RULE_ONLY").is_file() and (
        args.command in ("extract-from-spec", "publish")
        or getattr(args, "data_dir", None)
        or getattr(args, "mode", "rule-only") != "rule-only"
    ):
        parser.error("客户试跑包只支持本地规则，模型复核和工作台发布需要完整仓库。")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
