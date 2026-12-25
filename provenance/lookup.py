"""Resolve a run's own coordinates, fail closed on stale files."""

from scene_completion.common.io import digest
from scene_completion.common.paths import io_path
from workbench.storage import ensure, safe

from .maps import check
from .sources import excerpt, load


class Sources:
    def __init__(self, db, s):
        self.snapshot = s
        self.folder = safe(db.root, "provenance_snapshots", s.project, s.id)
        self.versions = {}
        self.cache = {}
        if io_path(self.folder).exists():
            index = load(safe(self.folder, "index.json"))
            ensure(
                index["run_id"] == s.id
                and index["project_id"] == s.project
                and index["input_revision"] == s.manifest["input_revision"],
                "归档与运行不一致",
            )
            self.versions = index["versions"]

    def get(self, name):
        if name not in self.versions:
            return None
        if name not in self.cache:
            data = load(safe(self.folder, "input", *name.split("/")))
            table = load(safe(self.folder, "provenance", *name.split("/")))
            rev = (
                self.snapshot.manifest["project_revision"]
                if name == "project.json"
                else self.snapshot.cases[data["id"]]["case_revision"]
            )
            ensure(digest(table) == self.versions[name] and digest(data) == rev, "归档摘要失效")
            check(self.folder, name, data, table)
            self.cache[name] = table
        return self.cache[name]

    def locations(self, key):
        name, ptr = key.split("#", 1)
        obj = self.get(name)
        if obj is None:
            return []
        link = obj["links"].get(ptr, {})
        result = []
        for ref in link.get("source_refs", []):
            doc = obj["documents"][ref["document_id"]]
            result.append(dict(ref=key, **doc, **ref, text=excerpt(self.folder, doc, ref)))
        if "gap" in link:
            result.append(dict(ref=key, gap=link["gap"]))
        return result
