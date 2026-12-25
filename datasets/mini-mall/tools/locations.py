"""Translate positive mall model references into portable provenance tables."""

import re
from hashlib import sha256

from scene_completion.common.io import digest, read, require, write
from scene_completion.common.paths import io_path


def document(root, kind, path):
    return dict(
        kind=kind, path="source/" + path, sha256=sha256(io_path(root / path).read_bytes()).hexdigest()
    )


def loc(line, doc="rr", **kw):
    return dict(document_id=doc, line_start=line, line_end=line, **kw)


def link(*refs, via=None):
    result = dict(source_refs=list(refs)) if refs else dict(gap="no_reference")
    if via:
        result["via"] = [via]
    return result


def via(doc, path):
    return dict(document_id=doc, pointer=path)


def save(root, out, project, cases):
    rr = io_path(root / "系统需求_spec.md").read_text(encoding="utf-8").splitlines()
    sr = io_path(root / "功能设计_spec.md").read_text(encoding="utf-8").splitlines()
    docs = dict(
        rr=document(root, "rr", "系统需求_spec.md"), design=document(root, "sr", "功能设计_spec.md")
    )

    def emit(name, data, documents, links):
        obj = dict(
            version="1.0",
            project_id=project["project_id"],
            input_file=name,
            input_revision=digest(data),
            documents=documents,
            links=links,
        )
        path = out.parent / "provenance" / name
        if not io_path(path).exists() or read(path) != obj:
            write(path, obj)

    def single(rows, prefix):
        hits = [i for i, line in enumerate(rows, 1) if line.startswith(prefix)]
        require(len(hits) == 1, "来源无法唯一定位 " + prefix)
        return hits[0]

    actors = single(rr, "- 商家是人类")
    links = {f"/actors/{i}": link(loc(actors)) for i in range(len(project["actors"]))}
    links["/data_model/entities/0/isolated"] = link(loc(single(rr, "- 所有商品按merchantId隔离")))
    for i, r in enumerate(project["constraints"]):
        links[f"/constraints/{i}"] = link(
            *(loc(int(n), "design") for n in re.findall(r"L(\d+)", r["source"]))
        )
    apis = read(root / "api_extraction.json")["apis"]
    fields = {}
    for i, api in enumerate(project["interfaces"]):
        k, row = next((j, x) for j, x in enumerate(apis) if x["API序号"] == api["id"])
        start = single(rr, "## " + row["用例编号"] + " ")
        end = next(n for n in range(start, len(rr)) if rr[n].startswith("### 主成功场景"))
        for j, f in enumerate(api["request_fields"]):
            a = start + single(rr[start:end], "- " + f["path"] + "（")
            fields[api["id"], f["path"]] = a
            links[f"/interfaces/{i}/request_fields/{j}"] = link(
                loc(a), via=via("api", f"/apis/{k}/API请求参数")
            )
    emit(
        "project.json",
        project,
        docs | {"api": document(root, "intermediate", "api_extraction.json")},
        links,
    )
    for cid in cases:
        name = "cases/" + cid + ".json"
        data = read(out / name)
        path = "行为模型/Product/" + data["name"] + "/SSD.json"
        items = read(root / path)["scenarios"]["SC_MAIN"]["interaction"]
        title = single(rr, "## " + cid + " ")
        links = {"": link(loc(title, heading=rr[title - 1][3:]))}
        for i, step in enumerate(data["steps"]):
            j, item = next((j, v) for j, v in enumerate(items) if v["id"] == step["id"])
            ref = item["source_refs"][0]
            a = ref["start_line"]
            require(
                ref["end_line"] == a and ref["quote"].strip() == rr[a - 1].strip(),
                f"{cid} RR 行号需复核",
            )
            base = f"/steps/{i}"
            label = rr[a - 1].split(".", 1)[0]
            links[base] = link(
                loc(a, step_label=label),
                via=via("ssd", f"/scenarios/SC_MAIN/interaction/{j}/source_refs/0"),
            )
            for n, _ in enumerate(step.get("operations", [])):
                links[f"{base}/operations/{n}"] = link(loc(a), loc(a + 1))
            for n, field in enumerate(step.get("input_fields", [])):
                field_line = fields.get((step["interface_id"], field), a)
                links[f"{base}/input_fields/{n}"] = link(*(loc(num) for num in sorted({field_line, a})))
        start = single(sr, "## " + cid + "-")
        end = next((n for n in range(start, len(sr)) if sr[n].startswith("## ")), len(sr))
        for i, event in enumerate(data.get("sr_events", [])):
            label = event["text"].split(".", 1)[0]
            a = start + single(sr[start:end], label + ".")
            links[f"/sr_events/{i}"] = link(loc(a, "design", step_label=label))
        emit(name, data, docs | {"ssd": document(root, "intermediate", path)}, links)
