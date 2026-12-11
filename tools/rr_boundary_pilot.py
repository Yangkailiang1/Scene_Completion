"""Run the standalone RR boundary scenario pilot from existing case files."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scene_completion.infrastructure.storage import write_json
from scene_completion.workflow.rr_boundary.pilot import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", required=True, type=Path, help="Directory containing the RR inputs"
    )
    parser.add_argument("--case", required=True, help="Declared RR case ID, e.g. UC-002")
    parser.add_argument("--output", required=True, type=Path, help="New JSON result path")
    parser.add_argument("--generation-only", action="store_true")
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.input.resolve()):
        parser.error("--output must be outside the source input directory")
    try:
        result = run(args.input, args.case, generation_only=args.generation_only)
        write_json(args.output, result)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
