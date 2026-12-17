"""Publish RR pilot results for selected cases into a local workbench project."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_completion.application.project_service import Workbench
from scene_completion.application.ssd_revision_service import publish as publish_case
from scene_completion.infrastructure.storage import write_json
from scene_completion.workflow.rr_boundary.pilot import run
from scene_completion.workflow.rr_boundary.result_bundle import build, registry


def publish(root, input_dir, case_ids, name, *, generation_only=False):
    results = [run(input_dir, case_id, generation_only=generation_only) for case_id in case_ids]

    def initialize(project):
        write_json(project / "run" / "registry_override.json", registry(results))
        write_json(
            project / "rr-boundary" / "results.json",
            {"version": "rr-boundary-project-v1", "cases": results},
        )
        for result in results:
            publish_case(project, build(input_dir, result))
        return {"case_count": len(results)}

    service = Workbench(root)
    try:
        return service.create(
            {"name": name, "supplied_only_default": True, "case_ids": case_ids},
            initialize=initialize,
        )
    finally:
        service.pool.shutdown(wait=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--case", action="append", required=True, dest="cases")
    parser.add_argument("--name", default="Mini-mall RR 系统场景验证")
    parser.add_argument(
        "--generation-only", action="store_true", help="Only generate G concerns and scenes"
    )
    args = parser.parse_args()
    if args.data_dir.resolve().is_relative_to(args.input.resolve()):
        parser.error("--data-dir must be outside the source input directory")
    result = publish(
        args.data_dir, args.input, args.cases, args.name, generation_only=args.generation_only
    )
    print(json.dumps({"project_id": result["id"], "name": result["name"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
