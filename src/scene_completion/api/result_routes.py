"""Result Routes."""

import json

from fastapi import HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response

from scene_completion.infrastructure.paths import PROGRAM_ROOT
from scene_completion.infrastructure.storage import read_json, write_json

PROJECT = PROGRAM_ROOT
WEB = PROJECT / "web"


def register(app, service):
    from scene_completion.application import ssd_revision_service as ssd_results

    @app.get("/api/projects/{rid}/ssd-results")
    def ssd_result_index(rid: str):
        return ssd_results.index(service.run_dir(rid))

    @app.get("/api/projects/{rid}/rr-single")
    def rr_single_index(rid: str):
        idx_path = service.run_dir(rid) / "rr-single" / "index.json"
        if not idx_path.exists():
            return {"available": False, "cases": []}
        return {"available": True, **read_json(idx_path)}

    @app.get("/api/projects/{rid}/rr-single/{case_id}")
    def rr_single_case(rid: str, case_id: str):
        rr_dir = service.run_dir(rid) / "rr-single" / case_id
        if not rr_dir.exists():
            raise HTTPException(404, f"rr-single artifacts not found for case {case_id}")
        files = {
            "project": "00-project.json",
            "case": "00-case.json",
            "existing": "00-existing.json",
            "extraction_meta": "00-extraction-meta.json",
            "facts": "01-facts.json",
            "anchors": "02-anchors.json",
            "concerns": "03-concerns.json",
            "causes": "04-causes.json",
            "paths": "05-paths.json",
            "generated": "06-generated.json",
            "diff": "07-diff.json",
            "run_meta": "run-meta.json",
            "trace": "trace.json",
        }
        payload = {"version": "rr-single-v1", "case_id": case_id}
        for key, fname in files.items():
            fpath = rr_dir / fname
            payload[key] = read_json(fpath) if fpath.exists() else None
        if payload["case"]:
            payload["version"] = payload["case"].get("version", payload["version"])
        if not payload["trace"] and payload["case"] and payload["project"]:
            from scene_completion.workflow.rr_single.trace import build_trace

            payload["trace"] = build_trace(payload, historical=True)
        return JSONResponse(payload)

    @app.get("/api/projects/{rid}/results/{case_id}/editor")
    def ssd_editor(rid: str, case_id: str, revision: str | None = None, compact: bool = False):
        return JSONResponse(
            ssd_results.editor(service.run_dir(rid), case_id, revision, compact=compact)
        )

    @app.get("/api/projects/{rid}/results/{case_id}/revisions")
    def ssd_revisions(rid: str, case_id: str):
        return {"history": ssd_results.editor(service.run_dir(rid), case_id)["history"]}

    @app.post("/api/projects/{rid}/results/{case_id}/revisions")
    def ssd_save_revision(rid: str, case_id: str, body: dict):
        try:
            ssd_results.save_revision(service.run_dir(rid), case_id, body)
            return JSONResponse(ssd_results.editor(service.run_dir(rid), case_id))
        except ssd_results.RevisionConflict as error:
            raise HTTPException(
                409, {"message": str(error), "current_revision": error.current_revision}
            ) from error

    @app.post("/api/projects/{rid}/ssd-review/summary")
    def ssd_review_summary(rid: str, body: dict):
        from scene_completion.review.offline.adoption import summary

        return summary(service.run_dir(rid), body)

    @app.post("/api/projects/{rid}/ssd-review/report")
    def ssd_business_report(rid: str, body: dict):
        from scene_completion.review.offline.business_report_export import export_html

        return Response(
            export_html(service.run_dir(rid), body),
            media_type="text/html",
            headers={"Content-Disposition": 'attachment; filename="ssd-business-report.html"'},
        )

    @app.post("/api/projects/{rid}/ssd-review/export")
    def ssd_review_export(rid: str, body: dict):
        from scene_completion.review.offline.adoption import export_html

        return Response(
            export_html(service.run_dir(rid), body),
            media_type="text/html",
            headers={"Content-Disposition": 'attachment; filename="ssd-review.html"'},
        )

    @app.post("/api/projects/{rid}/ssd-review/preview")
    def ssd_review_preview(rid: str, body: dict):
        from scene_completion.review.offline.adoption import feedback

        return feedback(service.run_dir(rid), body.get("content"))

    @app.post("/api/projects/{rid}/ssd-review/apply")
    def ssd_review_apply(rid: str, body: dict):
        from scene_completion.review.offline.adoption import feedback

        return feedback(
            service.run_dir(rid),
            body.get("content"),
            apply=True,
            selected=body.get("case_ids"),
            item_ids=body.get("item_ids"),
        )

    @app.get("/api/projects/{rid}/analysis-scopes")
    def analysis_scopes(rid: str):
        from scene_completion.review.decisions.scope_reviews import view

        return view(service.run_dir(rid))

    @app.put("/api/projects/{rid}/analysis-scopes")
    def update_analysis_scopes(rid: str, body: dict):
        from scene_completion.review.decisions.scope_reviews import save

        return save(service.run_dir(rid), body)

    def result_view(rid, scope=None, import_id=None):
        from scene_completion.compat.saved.result_views import ResultView
        from scene_completion.compat.standalone.results import ImportedCaseView

        project = service.run_dir(rid)
        if import_id:
            return ImportedCaseView(project, import_id, evaluation_scope=scope)
        return ResultView(project, evaluation_scope=scope)

    @app.post("/api/projects/{rid}/case-result-imports")
    def import_case_result(rid: str, body: dict):
        from scene_completion.application.case_import_service import register

        project = service.run_dir(service.require_current_project(rid))
        dry_run = body.get("dry_run", False)
        if type(dry_run) is not bool:
            raise ValueError("dry_run 必须为布尔值")
        return register(project, body.get("bundle"), dry_run)

    @app.get("/api/projects/{rid}/results")
    def results_index(rid: str, include_artifacts: bool = True, import_id: str | None = None):
        from scene_completion.application.case_import_service import versions

        result = result_view(rid, import_id=import_id).index(include_artifacts=include_artifacts)
        imports = versions(service.run_dir(rid))
        if imports:
            result["case_result_imports"] = [
                {key: row[key] for key in ("id", "case", "scope", "imported_at")} for row in imports
            ]
        return result

    @app.get("/api/projects/{rid}/results/metrics")
    def results_metrics(rid: str, test_set: str = "expanded", scope: str | None = None):
        return result_view(rid, scope).metrics(test_set)

    @app.get("/api/projects/{rid}/results/global")
    def results_global(rid: str, test_set: str = "original"):
        return result_view(rid).global_detail(test_set)

    @app.get("/api/projects/{rid}/results/project-metrics")
    def results_project_metrics(rid: str, test_set: str = "original", scope: str | None = None):
        return result_view(rid, scope).project_metrics(test_set)

    @app.get("/api/projects/{rid}/results/{case_id}/metrics")
    def results_case_metrics(
        rid: str,
        case_id: str,
        test_set: str | None = None,
        scope: str | None = None,
        import_id: str | None = None,
    ):
        return result_view(rid, scope, import_id).case_metrics(case_id, test_set or "original")

    @app.get("/api/projects/{rid}/results/{case_id}")
    def results_case(
        rid: str,
        case_id: str,
        test_set: str | None = None,
        scope: str | None = None,
        import_id: str | None = None,
    ):
        return result_view(rid, scope, import_id).detail(
            case_id, test_set or ("original" if import_id else "expanded")
        )

    @app.get("/api/projects/{rid}/results/{case_id}/scenarios/{channel}/{scenario_id}")
    def result_scenario(
        rid: str,
        case_id: str,
        channel: str,
        scenario_id: str,
        test_set: str | None = None,
        import_id: str | None = None,
    ):
        return result_view(rid, import_id=import_id).scenario(
            case_id, channel, scenario_id, test_set or ("original" if import_id else "expanded")
        )

    @app.get("/api/projects/{rid}/usage")
    def usage(
        rid: str,
        format: str = "json",
        view: str = "summary",
        task_key: str | None = None,
        role: str | None = None,
        model: str | None = None,
        case: str | None = None,
        search: str = "",
        offset: int = 0,
        limit: int = 50,
        after: float | None = None,
        session_id: str | None = None,
        account: str | None = None,
        sort: str = "tokens",
    ):
        from scene_completion.models.usage.usage_index import indexed_usage, usage_csv

        project = service.run_dir(rid)
        prices = (
            read_json(project / "usage_prices.json")
            if (project / "usage_prices.json").exists()
            else {}
        )
        report = indexed_usage(
            project / "run",
            view="export" if format in {"csv", "download"} else view,
            task_key=task_key,
            role=role,
            model=model,
            case=case,
            search=search,
            offset=offset,
            limit=limit,
            after=after,
            prices=prices,
            session_id=session_id,
            account=account,
            sort=sort,
        )
        if format == "csv":
            return Response(
                usage_csv(report),
                media_type="text/csv",
                headers={"Content-Disposition": 'attachment; filename="task-usage.csv"'},
            )
        if format not in {"json", "download"}:
            raise ValueError(
                "usage format must be json, download or csv; use the embedded workbench view"
            )
        return Response(json.dumps(report, ensure_ascii=False), media_type="application/json")

    @app.put("/api/projects/{rid}/usage/prices")
    def usage_prices(rid: str, body: dict):
        import math

        project = service.run_dir(rid)
        prices = {}
        for model, price in body.items():
            if (
                not isinstance(model, str)
                or not model.strip()
                or not isinstance(price, dict)
                or set(price) - {"input", "cached_input", "output"}
                or not {"input", "output"} <= set(price)
            ):
                raise ValueError("按模型填写每百万Token输入/输出单价，币种为人民币")
            if any(
                type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in price.values()
            ):
                raise ValueError("单价必须是非负有限数值")
            prices[model] = price
        write_json(project / "usage_prices.json", prices)
        return {
            "prices": prices,
            "currency": "CNY",
            "unit": "每百万Token",
            "status": "仅用于估算，不是实际账单",
        }

    @app.get("/api/projects/{rid}/file")
    def file(rid: str, path: str):
        p = service.run_dir(rid)
        f = (p / path).resolve()
        if not f.is_relative_to(p) or not f.is_file() or f.name.endswith((".local.json", ".lock")):
            raise HTTPException(404, "file unavailable")
        if not (
            path.startswith("run/artifacts/")
            or path.startswith("run/reviews/previews/")
            or path.startswith("run/report_versions/")
            or path.startswith("sources/")
            or path.startswith("imports/files/")
            and ("/original/" in path or not f.name.endswith("record.json"))
            or path in {"run/missing_report.json", "run/missing_report.md"}
        ):
            raise HTTPException(404, "file unavailable")
        return FileResponse(f)

    @app.get("/api/projects/{rid}/export")
    def export(rid: str):
        return Response(
            service.export(rid),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="scene-review.zip"'},
        )
