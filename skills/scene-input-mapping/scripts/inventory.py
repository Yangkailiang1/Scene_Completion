"""List potential inputs without opening customer files."""

import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    root = p.parse_args().source
    if not root.is_dir():
        p.error("找不到材料目录")
    candidates = []
    excluded = 0
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if not path.is_file() or path.is_symlink() or any(s.startswith(".") for s in rel.parts):
            continue
        if path.suffix.lower() not in (
            ".json",
            ".jsonl",
            ".md",
            ".csv",
            ".xlsx",
            ".yaml",
            ".yml",
            ".docx",
            ".txt",
        ):
            continue
        if any(
            x in str(rel).lower()
            for x in [
                "recovered_usecases",
                "report",
                "audit",
                "评测",
                "验收",
                "未命中",
                "答案",
                "ground_truth",
                "sc_ex_",
                "alt-",
            ]
        ):
            excluded += 1
            continue
        candidates.append(str(rel))
    print(
        json.dumps(dict(review_before_use=candidates, excluded=excluded), ensure_ascii=False, indent=2)
    )


if __name__ == "__main__":
    main()
