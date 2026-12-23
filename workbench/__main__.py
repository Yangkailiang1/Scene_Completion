import argparse

import uvicorn

from .api import create_app

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    uvicorn.run(create_app(), host="127.0.0.1", port=p.parse_args().port)
