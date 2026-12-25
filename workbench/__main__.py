import argparse
from pathlib import Path

import uvicorn

from scene_completion.common.io import ROOT
from scene_completion.common.paths import resolved

from .api import create_app


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT, help="项目根目录，默认使用工作台所在项目")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    uvicorn.run(create_app(resolved(args.root)), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
