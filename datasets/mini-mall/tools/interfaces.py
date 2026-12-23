import re

from scene_completion.common.io import read, require


def business_field(path):
    # Mini-mall populates transport headers and optimistic-lock versions automatically.
    return not path.casefold().startswith("header.") and path.casefold() != "body.version"


def parse(text):
    fields = []
    for token in text.split("）；"):
        match = re.fullmatch(r"([\w.-]+)（(必填|可选)；类型:\s*(\w+)(.*)", token.removesuffix("）"))
        require(match, f"未知 RR 参数格式 {token}")
        path, required, kind, info = match.groups()
        if not business_field(path):
            continue
        f = dict(path=path, required=required == "必填", type=kind)
        if m := re.search(r"长度 (\d+)-(\d+)", info):
            if int(m[1]) > 0:
                f["min_length"] = int(m[1])
            f["max_length"] = int(m[2])
        if m := re.search(r"格式 ([^；]+)", info):
            f["format"] = m[1]
        if m := re.search(r"枚举 \{([^}]+)\}", info):
            f["values"] = m[1].split("|")
        if m := re.search(r"(\d+) <= \w+ <= (\d+)", info):
            f.update(minimum=int(m[1]), maximum=int(m[2]))
        if m := re.search(r">= (\d+)", info):
            f.update(minimum=int(m[1]))
        fields.append(f)
    return fields


def extract(root):
    entries = read(root / "api_extraction.json")["apis"]
    return {
        "interfaces": [
            dict(id=a["API序号"], request_fields=parse(a["API请求参数"]))
            for a in entries
            if a["source_layer"] == "RR"
        ]
    }
