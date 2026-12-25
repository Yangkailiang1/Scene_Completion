from hashlib import sha256
from typing import Literal
from urllib.parse import quote

from fastapi import Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from rr_revision.paths import download_name
from rr_revision.store import Editions
from scene_completion.common.paths import io_path

from .storage import ensure, safe


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["pending", "accepted", "rejected"]
    edited_text: str | None = Field(default=None, max_length=4000)
    note: str = Field(default="", max_length=4000)
    suggestion_digest: str
    revision: int = Field(ge=0)


def register(app, root, current):
    base = root + "/rr-revisions"
    v = base + "/{version}"

    def editions(b=Depends(current)):
        return Editions(b.db, b.s)

    @app.get(base)
    def listing(ed=Depends(editions)):
        ids = ed.versions()
        return dict(versions=ids, latest=ed.info(ids[0]) if ids else None)

    @app.get(v)
    def detail(version: str, ed=Depends(editions)):
        return ed.info(version)

    @app.get(v + "/cases/{cid}")
    def case(version: str, cid: str, b=Depends(current)):
        result = Editions(b.db, b.s).case(version, cid)
        reviews = b.all()
        for item in result["items"]:
            sid = item["scenario_ids"][0]
            item.update(scenario=b.s.by_id[sid], review=reviews[sid])
        return result

    @app.put(v + "/suggestions/{key}")
    def save(version: str, key: str, body: Decision, ed=Depends(editions)):
        data = body.model_dump(exclude_unset=True)
        return ed.save(version, key, data)

    @app.post(v + "/exports")
    def retry(version: str, ed=Depends(editions)):
        return dict(release=ed.export(version))

    @app.get(v + "/exports")
    def download(version: str, request: Request, ed=Depends(editions)):
        path, m = ed.release(version)
        key = request.query_params.get("file")
        if key is None:
            return m
        ensure(request.query_params.get("release") == m["release"], "导出版本已更新", 409)
        ensure(key in m["sha256"], "未登记的导出文件", 404)
        data = io_path(safe(path, *key.split("/"))).read_bytes()
        ensure(sha256(data).hexdigest() == m["sha256"][key], "文件摘要不符", 409)
        name = quote(download_name(key), safe="")
        return Response(
            data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''" + name,
                "Cache-Control": "no-store",
            },
        )
