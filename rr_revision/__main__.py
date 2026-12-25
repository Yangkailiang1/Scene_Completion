import argparse
import sys
from pathlib import Path

from observability.offline import phase
from scene_completion.common.io import ROOT, read
from workbench.discovery import Catalog

from .prepare import build
from .store import Editions


def main(argv=None):
    p = argparse.ArgumentParser(description="生成或重试导出 RR 修订稿")
    p.add_argument("command", choices=("prepare", "export", "draft"))
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--project", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--batch")
    p.add_argument("--eval-id")
    p.add_argument("--anchors", type=Path)
    p.add_argument("--version")
    args = p.parse_args(argv)
    try:
        db = Catalog(args.root)
        s = db.snapshot(args.project, args.run)
        if args.command == "draft":
            from .draft import draft

            with phase(db.root, s.project, s.id, "rr_revision.draft", args.batch or args.eval_id):
                print(draft(db, s, batch=args.batch, eval_id=args.eval_id))
            return 0
        editions = Editions(db, s)
        if args.command == "prepare":
            if not args.anchors:
                p.error("请提供 --anchors")
            bundle = build(db, s, read(args.anchors), batch=args.batch, eval_id=args.eval_id)
            version, release = editions.publish(bundle)
        else:
            if not args.version:
                p.error("请提供 --version")
            version = args.version
            release = editions.export(version)
        print(editions.path / version / "releases" / release)
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
