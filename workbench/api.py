import asyncio
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from observability.summary import timing
from scene_completion.common.io import ROOT, digest, encode
from scene_completion.common.paths import io_path

from .diff import compare, metadata
from .discovery import Catalog
from .evaluation_reader import publications
from .reviews import Book, Missing, Review
from .revisions import register
from .ssd import case_ssd, interaction_detail, presentation
from .stats import review_digest, stats
from .storage import Error, ensure, get, safe
from .trace import find, trace

P = "/api/v1/projects"
PROJECT = P + "/{pid}"
R = PROJECT + "/runs/{ref}"


def compact_scene(row):
    return {
        k: v
        for k, v in row.items()
        if k not in ("steps", "trigger", "outcomes", "case_name", "decision_ids", "checks")
    }


def page(req, rows, filters=(), total=None):
    q = req.query_params
    try:
        offset = int(q.get("offset", 0))
        limit = int(q.get("limit", 50))
    except ValueError:
        raise Error("分页参数无效") from None
    ensure(offset >= 0 and 1 <= limit <= 500, "分页超出范围")
    matched = [r for r in rows if all(not q.get(k) or q[k] == r.get(k) for k in filters)]
    return dict(
        total=len(rows) if total is None else total,
        matched=len(matched),
        items=matched[offset : offset + limit],
    )


def create_app(root=ROOT):
    app = FastAPI(docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
    db = Catalog(root)
    gate = asyncio.Lock()

    @app.middleware("http")
    async def protect(req, call_next):
        origin = req.headers.get("origin")
        if (
            req.method not in ("GET", "HEAD")
            and origin
            and urlsplit(origin).netloc != req.headers.get("host")
        ):
            return JSONResponse(dict(message="禁止跨域写入"), 403)
        async with gate:
            return await call_next(req)

    @app.exception_handler(Error)
    async def error(req, exc):
        return JSONResponse(dict(code=exc.status, message=str(exc), ids=req.path_params), exc.status)

    def catalog():
        return db.refresh()

    def current(pid: str, ref: str, db=Depends(catalog)):
        return Book(db, db.snapshot(pid, ref))

    @app.get(P)
    def projects(request: Request, db=Depends(catalog)):
        data = dict(
            items=[
                {
                    k: v
                    for k, v in db.live(p).items()
                    if k in ("project_id", "ready", "errors", "pending", "latest", "latest_complete")
                }
                for p in db.projects
            ],
            warnings=db.warnings,
        )

        return conditional(data, request)

    @app.get(PROJECT + "/live")
    def live(pid: str, request: Request, db=Depends(catalog)):
        return conditional(db.live(pid), request)

    def conditional(data, request):
        tag = '"' + digest(data) + '"'
        headers = {"ETag": tag, "Cache-Control": "no-cache"}
        if request.headers.get("if-none-match") == tag:
            return Response(status_code=304, headers=headers)
        return JSONResponse(data, headers=headers)

    @app.get(PROJECT + "/runs")
    def runs(pid: str, db=Depends(catalog)):
        return db.runs(pid)

    @app.get(PROJECT + "/baselines")
    def bases(pid: str, db=Depends(catalog)):
        return db.bases(pid)

    @app.get(R + "/timing")
    def times(b=Depends(current)):
        return timing(b.db, b.s)

    @app.get(R + "/progress")
    def progress(b=Depends(current)):
        result = b.s.progress()
        reviews = b.all()
        for case in result["cases"]:
            rows = b.s.rows(case["case_id"], 7)
            case.update(
                scenario_count=len(rows),
                pending_count=sum(reviews[r["scenario_id"]]["status"] == "pending" for r in rows),
            )
        return result | dict(reviews=stats(b)["reviews"])

    @app.get(R + "/cases/{cid}/ssd")
    def ssd(cid: str, b=Depends(current)):
        return metadata(b.s) | case_ssd(b.db, b.s, cid)

    @app.get(R + "/cases/{cid}/ssd/interaction")
    def interaction(cid: str, step_id: str, b=Depends(current)):
        return metadata(b.s) | interaction_detail(b.db, b.s, cid, step_id)

    @app.get(R + "/cases/{cid}/stages/{step}")
    def stages(cid: str, step: int, request: Request, b=Depends(current)):
        ensure(cid in b.s.cases, "无此用例", 404)
        ensure(1 <= step <= 7, "无效步骤")
        ensure(step in b.s.stages[cid], "步骤尚未提交", 409)
        return metadata(b.s) | page(request, b.s.rows(cid, step), ["status"])

    @app.get(R + "/scenarios")
    def scenarios(request: Request, b=Depends(current)):
        q = request.query_params
        reviews = b.all()

        def include(x):
            col = "mount_step_id" if q.get("view") == "mount" else "step_id"
            return (not q.get("step_id") or x[col] == q["step_id"]) and (
                not q.get("q") or q["q"].lower() in encode(x).lower()
            )

        items = [
            x | dict(review=reviews[sid], status=reviews[sid]["status"])
            for sid, x in b.s.by_id.items()
            if include(x)
        ]
        if q.get("compact") == "true":
            items = [compact_scene(x) for x in items]
        return metadata(b.s) | page(
            request, items, ["case_id", "group", "concern", "template_id", "status"], len(b.s.scenarios)
        )

    @app.get(R + "/scenarios/{sid}")
    def scenario(sid: str, b=Depends(current)):
        row = find(b.s, sid)
        history = []
        for rid in b.db.ids(b.s.project):
            if rid == b.s.id:
                continue
            old = get(safe(b.db.root, "reviews", b.s.project, rid, sid + ".json"))
            if old:
                history.append(old)
        return metadata(b.s) | dict(
            scenario=row, display=presentation(b.s, row), review=b.all()[sid], history=history
        )

    @app.get(R + "/scenarios/{sid}/trace")
    def chain(sid: str, b=Depends(current)):
        from .origins import origins

        row = find(b.s, sid)
        t = trace(b.s, row)
        return metadata(b.s) | t | {"origins": origins(b.db, b.s, row, t)}

    @app.put(R + "/scenarios/{sid}/review")
    def review(sid: str, body: Review, b=Depends(current)):
        return b.save(sid, body)

    @app.put(R + "/missing/{key}")
    def missing(key: UUID, body: Missing, b=Depends(current)):
        return b.save(key, body)

    @app.get(R + "/missing")
    def entries(request: Request, b=Depends(current)):
        return metadata(b.s) | page(
            request, b.missing(), ["case_id", "step_id", "decision_id", "status", "issue_category"]
        )

    @app.get(R + "/issues")
    def issues(request: Request, b=Depends(current)):
        return metadata(b.s) | page(
            request, b.issues(), ["type", "case_id", "step_id", "concern", "issue_category"]
        )

    @app.get(R + "/stats")
    def summary(b=Depends(current)):
        return stats(b)

    @app.get(R + "/review_digest")
    def report(b=Depends(current)):
        return review_digest(b)

    @app.get(R + "/diff")
    def diff(request: Request, base: str = "baseline", b=Depends(current)):
        result = compare(b.db.snapshot(b.s.project, base), b.s)
        q = request.query_params
        result["items"] = [
            x
            for x in result["items"]
            if (not q.get("kind") or x["kind"] == q["kind"])
            and all(
                not q.get(k) or (x["after"] or x["before"])[k] == q[k] for k in ["case_id", "concern"]
            )
        ]
        if q.get("compact") == "true":
            for x in result["items"]:
                for side in ("before", "after"):
                    if x[side]:
                        x[side] = compact_scene(x[side])
        return result

    @app.get(R + "/evaluations")
    def evaluations(b=Depends(current)):
        return publications(b.db, b.s)

    @app.get(R + "/evaluations/{eid}/rows")
    def rows(eid: str, request: Request, b=Depends(current)):
        result = publications(b.db, b.s, eid)
        key = request.query_params.get("set")
        items = [x for x in result.pop("rows") if not key or key in x["sets"]]
        return result | page(request, items, ["case_id", "step_id", "category", "status"])

    @app.get(R + "/evaluations/{eid}/metrics")
    def metrics(eid: str, b=Depends(current)):
        return publications(b.db, b.s, eid)["metrics"]

    register(app, R, current)
    dist = root / "frontend/dist"
    if io_path(dist).is_dir():
        app.mount("/", StaticFiles(directory=io_path(dist), html=True))
    return app
