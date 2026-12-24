"""Join optional measurements to committed checkpoints. Never infer execution time from files."""

from datetime import UTC, datetime
from functools import lru_cache

from workbench.discovery import INVALID
from workbench.storage import get, safe


def timing(db, s):
    @lru_cache(None)
    def snap(rid):
        return s if rid == s.id else db.snapshot(s.project, rid)

    def measurement(rid, cid=None, i=None):
        try:
            parts = ("cases", cid, str(i) + ".json") if cid else ("run.json",)
            row = get(safe(db.root, "telemetry", s.project, rid, *parts))
            if row and (row["project_id"], row["run_id"], row.get("case_id"), row.get("step_no")) == (
                s.project,
                rid,
                cid,
                i,
            ):
                if row.get("state") == "running":
                    datetime.fromisoformat(row["started_at"]).astimezone(UTC)
                elif not isinstance(row.get("elapsed_ns"), int) or row["elapsed_ns"] < 0:
                    return {}
                return row.copy()
        except INVALID:
            pass
        return {}

    def original(cid, i, key):
        rid = s.cases[cid].get("reused_from")
        seen = {s.id}
        while rid and rid not in seen:
            seen.add(rid)
            try:
                p = snap(rid)
                mark = p.cp["steps"][cid][str(i)]
                if p.stale or mark["key"] != key or p.cases[cid]["last_completed_step"] < i:
                    break
                if not mark["reused"]:
                    actual = measurement(rid, cid, i)
                    if actual.get("state") == "done":
                        return dict(run_id=rid, elapsed_ns=actual["elapsed_ns"])
                    break
                rid = p.cases[cid].get("reused_from")
            except INVALID:
                break

    run = measurement(s.id)
    now = datetime.now(UTC)
    if run.get("state") == "running":
        pulse = get(safe(db.root, "telemetry", s.project, s.id, "pulse.json"), {})
        if (
            now - datetime.fromisoformat(pulse.get("updated_at", run["started_at"]))
        ).total_seconds() > 120:
            run["state"] = "interrupted"
        else:
            run["live_ns"] = int((now - datetime.fromisoformat(run["started_at"])).total_seconds() * 1e9)
    cells = []
    lookup = 0
    cases = []
    for cid, c in s.cases.items():
        lookup_time = measurement(s.id, cid, 0).get("elapsed_ns")
        lookup += lookup_time or 0
        for i in range(1, 8):
            mark = s.cp["steps"].get(cid, {}).get(str(i)) if i <= c["last_completed_step"] else None
            row = measurement(s.id, cid, i)
            if mark and mark["reused"]:
                row = dict(
                    state="reused", reused_from=c["reused_from"], original=original(cid, i, mark["key"])
                )
            elif s.scope["case"] not in (None, cid) or i > s.cp["requested_until"]:
                row = dict(state="excluded")
            elif c["state"] == "failed" and i == c["last_completed_step"] + 1:
                row.update(state="failed", error=c.get("error"))
            elif not row:
                row = dict(state="unmeasured" if mark else "pending")
            elif not mark:
                if run.get("state") == "running":
                    if row["state"] == "running":
                        row["live_ns"] = int(
                            (now - datetime.fromisoformat(row["started_at"])).total_seconds() * 1e9
                        )
                    elif row["state"] == "done":
                        row["state"] = "writing"
                elif row["state"] != "failed":
                    row["state"] = "interrupted"
            cells.append(row | dict(case_id=cid, step_no=i))
        steps = cells[-7:]
        times = [r["elapsed_ns"] for r in steps if r.get("elapsed_ns") is not None]
        cases.append(
            dict(
                case_id=cid,
                lookup_ns=lookup_time,
                executed_ns=sum(times) if times else None,
                reused=sum(r["state"] == "reused" for r in steps),
            )
        )
    stages = []
    for i in range(1, 8):
        rows = [c for c in cells if c["step_no"] == i]
        ok = [c for c in rows if c["state"] == "done"]
        failed = [c for c in rows if c["state"] == "failed"]
        total = sum(c["elapsed_ns"] for c in ok)
        worst = max(ok, key=lambda c: c["elapsed_ns"], default={})
        stages.append(
            dict(
                step_no=i,
                executed=len(ok),
                total_ns=total if ok else None,
                mean_ns=total // len(ok) if ok else None,
                slowest=worst.get("case_id"),
                max_ns=worst.get("elapsed_ns"),
                failed=len(failed),
                failed_ns=sum(c["elapsed_ns"] for c in failed)
                if failed and all("elapsed_ns" in c for c in failed)
                else None,
                reused=sum(c["state"] == "reused" for c in rows),
            )
        )
    reused = sum(r["reused"] for r in stages)
    count = sum(c["last_completed_step"] for c in s.cases.values())
    complete = (
        bool(run)
        and run["state"] != "interrupted"
        and not any(
            r["state"] in ("unmeasured", "interrupted")
            or r["state"] == "failed"
            and "elapsed_ns" not in r
            for r in cells
        )
    )
    remaining = None
    if complete and "elapsed_ns" in run:
        remaining = run["elapsed_ns"] - lookup - sum(c.get("elapsed_ns", 0) for c in cells)
    return dict(
        run=run,
        scope=s.scope,
        requested_until=s.cp["requested_until"],
        cells=cells,
        cases=cases,
        stages=stages,
        coverage="complete" if complete else "partial" if run else "unmeasured",
        reuse_ratio=reused / count if count else None,
        lookup_ns=lookup if run else None,
        other_ns=remaining,
    )
