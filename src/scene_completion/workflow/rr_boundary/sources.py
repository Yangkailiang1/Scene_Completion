"""Read the existing Mini-mall RR input format, keeping original locations."""

import json
import re

from scene_completion.inputs.documents.source_documents import current_projection, read_documents
from scene_completion.inputs.structured import case_names, recovered_tests

HEAD = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
FIELD = re.compile(r"^-\s+((?:header|path|query|body)\.[\w.-]+)\s*[（(](.*)[）)]\s*$")
API = re.compile(r"^-\s*接口[：:]\s*([\w.-]+)\s+([A-Z]+)\s+(\S+?)[；;]\s*source_layer=RR\b")


def _document(path, channel):
    document = read_documents([path], channel)[0]
    # This pilot reads one authority of each kind. Use portable file names.
    document["source_id"] = path.name
    return document


def _ref(document, row):
    return {
        "source_id": document["source_id"],
        "line_start": row["number"],
        "line_end": row["number"],
        "quote": row["text"],
    }


def requirements(root, case_id):
    document = current_projection([_document(root / "系统需求_spec.md", "existing")])[0]
    rows = document["lines"]
    case_header = re.compile(rf"^{re.escape(case_id)}\s+(.+)$")
    titles = [
        (index, head, case_header.fullmatch(head[2]))
        for index, row in enumerate(rows)
        if (head := HEAD.fullmatch(row["text"])) and case_header.fullmatch(head[2])
    ]
    if len(titles) != 1:
        raise ValueError(f"RR 原文需唯一声明用例 {case_id}")
    start, head, case = titles[0]
    title = case[1]
    sections, routes, main = {}, {}, {}
    section = ""
    for row in rows[start + 1 :]:
        line = row["text"].strip()
        if match := HEAD.fullmatch(line):
            if len(match[1]) <= len(head[1]):
                break
            section = match[2]
        if match := API.match(line):
            routes[match[1]] = f"{match[2]} {match[3]}"
        evidence = _ref(document, row)
        sections.setdefault(section, []).append(evidence)
        if section == "主成功场景":
            main[row["number"]] = evidence
    return title, sections, routes, main


def interactions(root, case_id, title, routes, main):
    matched = []
    for operation in sorted((root / "行为模型").rglob("SysOperation.json")):
        # The directory is presentation; the input's ID identifies its SSD.
        value = json.loads(operation.read_text(encoding="utf-8-sig"))
        path = operation.with_name("SSD.json")
        if value.get("use_case_id") == case_id and path.is_file():
            matched.append(path)
    if len(matched) != 1:
        raise ValueError(f"需为 {case_id} 提供唯一一组 SysOperation.json 和 SSD.json")
    ssd = json.loads(matched[0].read_text(encoding="utf-8-sig"))
    if case_names.normalized(ssd.get("use_case")) != case_names.normalized(title):
        raise ValueError("SSD 用例名称与 RR 原文不一致")
    result = {}
    for scenario in ssd["scenarios"].values():
        if scenario.get("scenario_kind") != "main":
            continue
        people = scenario["participant"]
        by_id = {row["id"]: row for row in scenario["interaction"]}
        for item in scenario["Order"]:
            if item["kind"] != "interaction":
                continue
            row = by_id[item["ref"]]
            sender, receiver = people[row["sender"]], people[row["receiver"]]
            api_id = row.get("api_id")
            if (
                row.get("direction") != "request"
                or sender.get("kind") != "external"
                or sender.get("element_type") != "human"
                or receiver.get("kind") != "system"
                or api_id not in routes
            ):
                continue
            evidence = [
                ref
                for source in row.get("source_refs", [])
                if source.get("start_line") == source.get("end_line")
                and (ref := main.get(source.get("start_line")))
                and source.get("quote", "").strip() == ref["quote"].strip()
                and re.split(r"[/\\]", source.get("document", ""))[-1] in {"spec", ref["source_id"]}
                and _mentions(ref["quote"], api_id)
                and all(person["name"] in ref["quote"] for person in (sender, receiver))
            ]
            if not evidence:
                continue
            entry = {
                "id": row["id"],
                "sender": sender["name"],
                "receiver": receiver["name"],
                "route": routes[api_id],
                "api_id": api_id,
                "fields": sorted({f for data in row.get("data_ref", []) for f in data["fields"]}),
                "source_refs": evidence,
            }
            if entry["id"] in result and entry != result[entry["id"]]:
                raise ValueError("RR 交互标识重复且证据冲突")
            result[entry["id"]] = entry
    if not result:
        raise ValueError("缺少可核对 RR 主流原文的人类 Actor → 系统请求交互")
    return list(result.values())


def tests(root, title):
    path = root / "recovered_usecases.json"
    catalogue = recovered_tests.catalogue(_document(path, "test"), strict=True)
    matches = case_names.candidates(catalogue["cases"], title, allow_numbered_prefix=True)
    if len(matches) != 1:
        raise ValueError(f"逆向测试用例需唯一对应 {title}")
    _, case = matches[0]
    return [test for test in catalogue["tests"] if test["case_id"] == case["id"]]


def _mentions(text, identifier):
    return bool(re.search(rf"(?<![a-zA-Z0-9_.-]){re.escape(identifier)}(?![a-zA-Z0-9_.-])", text))


def locate(entries, *, field=None, text=""):
    explicit = [
        row for row in entries if any(_mentions(text, row[key]) for key in ("api_id", "id"))
    ]
    candidates = explicit or entries
    if field:
        candidates = [row for row in candidates if field in row["fields"]]
    return candidates[0]["id"] if len(candidates) == 1 else None
