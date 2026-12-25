import re

from scene_completion.common.io import read, require
from scene_completion.common.paths import io_path


def extract(root):
    entities = [u["rrLayer"]["entities"][0] for u in read(root / "功能树.json")["functions"]]
    require({x["name"] for x in entities} == {"Product"}, "商城实体集合已改变")
    spec = io_path(root / "功能设计_spec.md").read_text(encoding="utf-8").split("## UC-001")[0]
    attrs = dict(re.findall(r"^- Product\.(\w+)（持久化实体属性.*?：类型 (\w+)", spec, re.M))
    rr = io_path(root / "系统需求_spec.md").read_text(encoding="utf-8").split("## UC-001")[0]
    require("所有商品按merchantId隔离" in rr and len(attrs) == 7, "隔离或属性映射需复核")
    return {
        "data_model": {
            "entities": [dict(id="Product", name=entities[0]["zh"], isolated=True, attributes=attrs)],
            "relations": [],
        }
    }
