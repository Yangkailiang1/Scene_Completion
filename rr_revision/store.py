"""Immutable proposal sets, independent business decisions and reproducible releases."""

import os
from collections import Counter, defaultdict
from difflib import unified_diff
from hashlib import sha256

from scene_completion.common.io import digest, write
from scene_completion.common.paths import io_path, staged_directory, walk
from workbench.discovery import dirs
from workbench.storage import LOCK, ensure, get, now, safe, stamp

from .markdown import context, documents, relative, render, sentence
from .paths import bundle_at, document_names, short_dir


class Editions:
    def __init__(self, db, snapshot):
        self.db, self.s = db, snapshot
        self.path = safe(db.root, "exports", snapshot.project, snapshot.id, "rr")
        self.history = safe(db.root, "reviews", snapshot.project, snapshot.id, "rr")

    def versions(self):
        return versions(self.path)

    def read(self, version):
        ensure(not self.s.locked and not self.s.stale, "当前运行只读或正在更新", 409)
        stored_id, bundle = bundle_at(short_dir(self.path, version, "version"))
        ensure(
            version == stored_id
            and bundle["g_revision"] == digest(self.s.output)
            and bundle["project_id"] == self.s.project
            and bundle["run_id"] == self.s.id,
            "建议集校验失败",
            409,
        )
        return bundle

    def resolve_version(self, value):
        if len(value) == 64:
            return value
        # Only accept the actual directory label, never a partial hash search.
        ensure(8 <= len(value) < 64 and len(value) % 2 == 0, "修订标识无效", 404)
        return bundle_at(safe(self.path, value))[0]

    def docs(self, bundle):
        return documents(self.db.folders[self.s.project], bundle["files"])

    def ledger(self, version):
        return get(safe(self.history, version + ".json"), {})

    def inherit(self, bundle):
        ids = self.db.ids(self.s.project)
        for rid in ids[ids.index(self.s.id) :]:
            choices = versions(safe(self.db.root, "exports", self.s.project, rid, "rr"))
            if not choices:
                continue
            prev = choices[0]
            history = get(safe(self.db.root, "reviews", self.s.project, rid, "rr", prev + ".json"), {})
            result = {}
            for item in bundle["items"]:
                key = item["suggestion_id"]
                if item["state"] == "proposed" and key in history:
                    last = history[key][-1]
                    if last["suggestion_digest"] == item["suggestion_digest"]:
                        result[key] = [
                            last | dict(revision=0, inherited_from=dict(run_id=rid, version=prev))
                        ]
            return result
        return {}

    def publish(self, bundle):
        with LOCK:
            versions_now = self.versions()
            if versions_now:
                previous = self.read(versions_now[0])
                if {k: v for k, v in previous.items() if k != "previous"} == bundle:
                    return versions_now[0], self.export(versions_now[0])
                bundle = bundle | dict(previous=versions_now[0])
            version = digest(bundle)
            folder = short_dir(self.path, version, "version")
            if not io_path(folder).exists():
                self.docs(bundle)
                write(safe(self.history, version + ".json"), self.inherit(bundle))
                with staged_directory(folder) as stage:
                    write(stage / "bundle.json", dict(bundle, version=version))
            return version, self.export(version)

    def rows(self, version, bundle):
        ledger = self.ledger(version)
        result = []
        for item in bundle["items"]:
            key = item["suggestion_id"]
            history = ledger.get(key, [])
            decision = (
                history[-1]
                if history
                else dict(
                    status="pending" if item["state"] == "proposed" else item["state"],
                    revision=0,
                    note="",
                    edited_text=None,
                )
            )
            result.append(item | decision)
        return result

    def info(self, version):
        bundle = self.read(version)
        rows = self.rows(version, bundle)
        counts = defaultdict(Counter)
        for row in rows:
            counts[row["case_id"]][row["status"]] += 1
        return dict(
            version=version,
            source=bundle["source"],
            cases=[dict(case_id=cid, counts=values) for cid, values in counts.items()],
            counts=Counter(x["status"] for x in rows),
            release=digest(self.ledger(version)),
        )

    def case(self, version, cid):
        bundle = self.read(version)
        docs = self.docs(bundle)
        rows = [r for r in self.rows(version, bundle) if r["case_id"] == cid]
        ensure(rows, "无此用例", 404)
        loc = bundle["locations"].get(cid)
        history = self.ledger(version)
        text = context(docs[loc["file"]], loc) if loc else dict(before="", after="")
        local = loc | dict(insert=loc["insert"] - loc["start"]) if loc else None
        return dict(
            location=loc,
            accepted=render(text["before"] + text["after"], [(local, rows)], False) if local else "",
            items=[r | dict(history=history.get(r["suggestion_id"], [])) for r in rows],
            **text,
        )

    def save(self, version, key, data):
        with LOCK:
            bundle = self.read(version)
            ensure(self.versions()[0] == version, "已有新建议集，请重新核对", 409)
            self.docs(bundle)
            item = next((r for r in self.rows(version, bundle) if r["suggestion_id"] == key), None)
            ensure(item, "建议不存在", 404)
            ensure(item["state"] == "proposed", "待核对或已覆盖项不能采纳", 409)
            ensure(
                item["revision"] == data["revision"]
                and item["suggestion_digest"] == data["suggestion_digest"],
                "修订版本冲突，请刷新后重试",
                409,
            )
            edited = data.get("edited_text", item["edited_text"])
            if edited is not None:
                edited = sentence(edited)
                if edited == item["suggested_text"]:
                    edited = None
            ensure(data["status"] in ("accepted", "rejected", "pending"), "无效决定")
            change = dict(
                status=data["status"],
                note=data.get("note", ""),
                edited_text=edited,
                suggestion_digest=item["suggestion_digest"],
                revision=item["revision"] + 1,
                updated_at=now(),
            )
            ledger = self.ledger(version).copy()
            ledger[key] = [*ledger.get(key, []), change]
            write(safe(self.history, version + ".json"), ledger)
            try:
                release = self.export(version)
            except (OSError, ValueError) as exc:
                return dict(decision=change, export_error=str(exc))
            return dict(decision=change, release=release)

    def release(self, version):
        self.read(version)
        release = digest(self.ledger(version))
        path = short_dir(short_dir(self.path, version, "version"), release, "release")
        m = get(safe(path, "manifest.json"))
        ensure(
            m and m["release"] == release and m["version"] == version, "当前决定尚未导出，请重试", 409
        )
        return path, m

    def export(self, version):
        with LOCK:
            bundle = self.read(version)
            docs = self.docs(bundle)
            release = digest(self.ledger(version))
            folder = short_dir(self.path, version, "version")
            dest = short_dir(folder, release, "release")
            if io_path(dest).exists():
                self.release(version)
                return release
            if folder.name == version:
                # A legacy WinError 206 may have left a valid bundle and no release.
                # Retry under short IDs without changing the original or its chronology.
                compact = short_dir(self.path, version, "version", include_legacy=False)
                modified = stamp(folder / "bundle.json")[0]
                with staged_directory(compact) as stage:
                    copy = stage / "bundle.json"
                    write(copy, dict(bundle, version=version))
                    os.utime(io_path(copy), ns=(modified, modified))
                dest = short_dir(compact, release, "release")
            rows = self.rows(version, bundle)
            groups = defaultdict(list)
            changes = []
            for r in rows:
                groups[r["case_id"]].append(r)
                changes.append(
                    r
                    | dict(
                        final_text=(r["edited_text"] or r["suggested_text"])
                        if r["status"] == "accepted"
                        else None,
                        location=bundle["locations"].get(r["case_id"]),
                    )
                )
            names = document_names(dest, docs)
            with staged_directory(dest) as stage:
                diff = []
                for path, text in docs.items():
                    sections = [
                        (loc, groups[cid])
                        for cid, loc in bundle["locations"].items()
                        if loc["file"] == path
                    ]
                    for kind in ("review", "accepted"):
                        rendered = render(text, sections, kind == "review")
                        target = safe(stage, kind, *relative(names[path]))
                        io_path(target.parent).mkdir(parents=True, exist_ok=True)
                        io_path(target).write_bytes(rendered.encode())
                        if kind == "accepted":
                            diff.extend(
                                unified_diff(
                                    text.splitlines(True),
                                    rendered.splitlines(True),
                                    path,
                                    kind + "/" + names[path],
                                )
                            )
                write(stage / "changes.jsonl", changes)
                write(stage / "suggestions.jsonl", bundle["items"])
                io_path(stage / "changes.diff").write_bytes("".join(diff).encode())
                sums = {
                    f.relative_to(stage).as_posix(): sha256(io_path(f).read_bytes()).hexdigest()
                    for f in sorted(walk(stage))
                    if io_path(f).is_file()
                }
                write(
                    stage / "manifest.json",
                    dict(
                        version=version,
                        release=release,
                        created_at=now(),
                        sha256=sums,
                        source_paths={name: path for path, name in names.items()},
                        **{k: v for k, v in bundle.items() if k not in ("items", "locations")},
                    ),
                )
                self.docs(bundle)
            return release


def versions(path):
    paths = [safe(p, "bundle.json") for p in dirs(path)]
    ordered = sorted((p for p in paths if io_path(p).is_file()), key=stamp, reverse=True)
    return list(dict.fromkeys(bundle_at(p.parent)[0] for p in ordered))
