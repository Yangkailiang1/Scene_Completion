import argparse
import sys
from pathlib import Path

from scene_completion.common.io import ROOT, encode, write
from scene_completion.common.paths import resolved

from .diff import compare
from .discovery import Catalog
from .reviews import Book
from .stats import review_digest, stats
from .storage import Error, ensure


def main(argv=None, root=ROOT):
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["stats", "diff", "review_digest"])
    p.add_argument("--project", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--base", default="baseline")
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    try:
        db = Catalog(root)
        s = db.snapshot(a.project, a.run)
        if a.command == "diff":
            data = compare(db.snapshot(a.project, a.base), s)
        else:
            data = (stats if a.command == "stats" else review_digest)(Book(db, s))
        if a.out:
            out = resolved(a.out)
            ensure(
                out.suffix == ".json"
                and (not out.is_relative_to(root) or out.is_relative_to(root / "exports")),
                "项目内仅可导出至 exports 下的 JSON",
            )
            write(out, data)
        else:
            print(encode(data))
        return 0
    except (ValueError, OSError) as e:
        print(e, file=sys.stderr)
        return 2 if isinstance(e, Error) and e.status in (409, 404) else 1


if __name__ == "__main__":
    raise SystemExit(main())
