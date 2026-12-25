from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from scene_completion.common.io import write
from scene_completion.common.paths import children, io_path

from .diff import LEGACY, VERSION, content_digest, signature
from .storage import LOCK, Error, ensure, get, now, safe
from .trace import find


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: int = Field(ge=0)
    note: str = Field(default="", max_length=4000)
    issue_category: (
        Literal[
            "mapping", "03_applicability", "04_template", "05_attach", "06_response", "spec_ambiguous"
        ]
        | None
    ) = None


class Review(Entry):
    status: Literal["pending", "passed", "false_positive", "uncertain"]


class Missing(Entry):
    status: Literal["open", "withdrawn"] = "open"
    case_id: str
    step_id: str
    decision_id: str | None = None
    expected_group: str | None = None
    expected_concern: str = Field(min_length=1, max_length=200)
    expected_exception: str = Field(min_length=1, max_length=4000)


class Book:
    def __init__(self, db, s):
        self.db, self.s = db, s
        self.path = safe(db.root, "reviews", s.project, s.id)

    def _history(self):
        """Newest first, bounded by the oldest possible review source."""
        ids = self.db.ids(self.s.project)
        older = ids[ids.index(self.s.id) + 1 :]
        while older and not io_path(safe(self.path.parent, older[-1])).is_dir():
            older.pop()
        for rid in older:
            try:
                old = self.db.snapshot(self.s.project, rid)
            except Error:
                # Missing evidence cannot prove continuity.
                return
            if old.scope != self.s.scope or not old.output:
                continue
            if old.stale:
                return
            yield old

    def inherited(self, freeze=False):
        if self.s.locked:
            return {}
        path = safe(self.path, "inheritance.json")
        saved = get(path)
        if saved is not None:
            return saved["items"] if saved["digest_version"] in (VERSION, LEGACY) else {}

        items = {}
        source = None
        # Keep only IDs whose content has stayed constant through every intervening run.
        # An untouched run supplies evidence of continuity, never an implicit withdrawal.
        for old in self._history():
            if source is None:
                source = old.id
                # A missing report can freeze reviews before this run has finished 07.
                # Preserve the prior pool then; all() still checks each arriving scenario.
                start = old if freeze and not self.s.output else self.s
                eligible = {
                    sid: value for sid, r in start.by_id.items() if (value := signature(start, r))
                }
            prior = Book(self.db, old)
            frozen = get(safe(prior.path, "inheritance.json"))
            saved_items = (
                frozen["items"] if frozen and frozen["digest_version"] in (VERSION, LEGACY) else {}
            )
            has_records = io_path(prior.path).is_dir()
            for sid in list(eligible):
                if sid not in old.by_id or signature(old, old.by_id[sid]) != eligible[sid]:
                    del eligible[sid]
                    continue
                if not has_records:
                    continue
                v = get(safe(prior.path, sid + ".json"), saved_items.get(sid))
                if v is None:
                    continue
                # A newer explicit withdrawal or invalid review blocks older opinions.
                expected = eligible.pop(sid)
                if v["status"] != "pending" and (
                    v.get("digest_version") == VERSION
                    and v.get("content_digest") == expected
                    or v.get("digest_version") == LEGACY
                    and "steps" not in old.by_id[sid]
                    and v.get("content_digest") == content_digest(old.by_id[sid])
                ):
                    items[sid] = v | dict(
                        origin="inherited",
                        content_digest=expected,
                        digest_version=VERSION,
                        source_revision=v.get("source_revision", v["revision"]),
                        revision=0,
                    )
            if not eligible or frozen is not None:
                break
        if freeze:
            write(path, dict(digest_version=VERSION, created=now(), source=source, items=items))
        return items

    def all(self):
        prev = self.inherited()
        result = {}
        for sid, r in self.s.by_id.items():
            item = get(safe(self.path, sid + ".json")) if not self.s.locked else None
            row = item or prev.get(sid)
            if row and (
                row.get("digest_version") == VERSION
                and row.get("content_digest") == signature(self.s, r)
                or row.get("digest_version") == LEGACY
                and "steps" not in r
                and row.get("content_digest") == content_digest(r)
            ):
                result[sid] = row
            else:
                result[sid] = dict(
                    status="pending",
                    revision=item["revision"] if item else 0,
                    origin="default",
                    note="",
                    issue_category=None,
                )
        return result

    def missing(self):
        if self.s.locked:
            return []
        folder = safe(self.path, "missing")
        return [get(safe(folder, p.name)) for p in sorted(children(folder, "*.json"))]

    def issues(self):
        return [
            v
            | dict(
                type=v["status"],
                step_id=self.s.by_id[sid]["step_id"],
                concern=self.s.by_id[sid]["concern"],
            )
            for sid, v in self.all().items()
            if v["status"] in ("uncertain", "false_positive")
        ] + [
            v | dict(type="missing", concern=v["expected_concern"])
            for v in self.missing()
            if v["status"] == "open"
        ]

    def save(self, key, form):
        s = self.s
        ensure(not s.locked, "基线只读", 403)
        ensure(not s.stale, "运行更新中", 409)
        data = form.model_dump()
        if isinstance(form, Review):
            row = find(s, key)
            path = safe(self.path, key + ".json")
            data.update(
                case_id=row["case_id"],
                scenario_id=key,
                content_digest=signature(s, row) or content_digest(row),
                digest_version=VERSION if signature(s, row) else LEGACY,
                origin="current",
            )
            if form.status in ("passed", "pending"):
                data["issue_category"] = None
        else:
            key = str(UUID(str(key)))
            path = safe(self.path, "missing", key + ".json")
            data.update(id=key)
            ensure(any(x["step_id"] == form.step_id for x in s.rows(form.case_id, 1)), "交互不存在")
            if form.decision_id is not None:
                ensure(
                    any(
                        x["step_id"] == form.step_id
                        and x["decision_id"] == form.decision_id
                        and x["status"] == "skipped"
                        for x in s.rows(form.case_id, 3)
                    ),
                    "需要相同步骤的 skipped 记录",
                )
        with LOCK:
            old = get(path, {})
            if (
                old
                and all(old.get(k) == v for k, v in data.items() if k != "revision")
                and old["revision"] == form.revision + 1
            ):
                return old
            ensure(old.get("revision", 0) == form.revision, "已在其他位置更新，请重新核对", 409)
            self.inherited(True)
            data.update(
                version="1.0",
                project_id=s.project,
                run_id=s.id,
                updated_at=now(),
                revision=form.revision + 1,
            )
            write(path, data)
            return data
