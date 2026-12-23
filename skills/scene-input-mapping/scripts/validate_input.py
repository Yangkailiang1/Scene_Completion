"""Validate a customer package using the authoritative V2 implementation."""

import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--repo", type=Path)
    args = parser.parse_args()
    repo = args.repo or next(
        (
            p
            for p in [Path.cwd(), *Path(__file__).resolve().parents]
            if (p / "contracts/project.schema.json").exists()
        ),
        None,
    )
    if not repo or not (repo / "scene_completion/cli.py").exists():
        parser.error("请用 --repo 指定 V2 项目根目录")
    sys.path.insert(0, str(repo.resolve()))
    from scene_completion.cli import main as cli

    return cli(["validate", "--input", str(args.folder)])


if __name__ == "__main__":
    raise SystemExit(main())
