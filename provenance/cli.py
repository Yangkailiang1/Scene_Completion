import argparse

from scene_completion.common.io import ROOT, encode
from workbench.storage import safe

from .maps import inspect_maps


def main(argv=None, root=ROOT):
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["validate"])
    p.add_argument("--project", required=True)
    args = p.parse_args(argv)
    try:
        report = inspect_maps(safe(root, "datasets", args.project), args.project)
        print(encode(report))
        return int(bool(report["errors"]))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
