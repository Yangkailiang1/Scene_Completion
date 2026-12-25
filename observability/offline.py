"""Local offline phase timings, with no evidence or customer text in telemetry."""

import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from time import perf_counter_ns
from uuid import uuid4

from scene_completion.common.io import write
from workbench.storage import safe


@contextmanager
def phase(root, pid, rid, stage, batch):
    started = datetime.now(UTC).isoformat()
    start = perf_counter_ns()
    ok = False
    try:
        yield
        ok = True
    finally:
        elapsed = perf_counter_ns() - start
        try:
            folder = safe(root, "telemetry", pid, rid, "offline")
            write(
                folder / (uuid4().hex + ".json"),
                dict(
                    stage=stage,
                    batch=batch,
                    started_at=started,
                    elapsed_ns=elapsed,
                    state="done" if ok else "failed",
                ),
            )
        except (OSError, ValueError) as exc:
            print("无法记录离线耗时", exc, file=sys.stderr)
