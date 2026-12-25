from interfaces import business_field

from scene_completion.common.io import index, read, require
from scene_completion.common.paths import io_path

OPERATIONS = {
    "创建商品": "C",
    "查询商品列表": "R.R_list",
    "更新商品": "U",
    "删除商品": "D",
    "发布商品": "Publish",
}


def extract(root, project, cid):
    u = index(read(root / "功能树.json")["functions"], "ucId")[cid]
    name = u["name"]
    resource = u["rrLayer"]["entities"][0]["name"]
    folder = root / "行为模型" / resource / name
    ssd = read(folder / "SSD.json")["scenarios"]["SC_MAIN"]
    ir = read(folder / "behaviour/IR/main_success.json")
    sys = read(folder / "SysOperation.json")
    (op_id,) = ssd["system_operations"]
    main = sys["operations"][op_id]
    require(
        main["scenario_kind"] == "main" and sys["use_case_id"] == cid and ir["ID"] == ssd["ID"],
        f"{cid} 模型不一致",
    )
    links = index(ir["interaction"])
    rr = [links[r["ref"]] for r in ssd["Order"] if r["kind"] == "interaction"]
    q, a = rr
    require(
        q["id"] == main["system_event"][0]["id"]
        and q["direction"] == "request"
        and a["direction"] == "return",
        f"{cid} RR 交互未配对",
    )
    ids = {x["name"]: x["id"] for x in project["actors"]}

    def step(raw, kind, **kw):
        ends = {k: ids[ir["participant"][raw[k]]["name"]] for k in ["sender", "receiver"]}
        text = raw["message"]
        if kind == "request":
            text = f"商家{name}"
            if kw["input_fields"]:
                text += "，提交字段为" + "、".join(kw["input_fields"])
        return dict(id=raw["id"], kind=kind, text=text, **ends, **kw)

    command = next(c for c in u["rrLayer"]["commands"] if c["apiId"] == q["api_id"])
    op = OPERATIONS[name]
    input_fields = list(
        dict.fromkeys(path for ref in q["data_ref"] for path in ref["fields"] if business_field(path))
    )
    # The chosen product ID is user input but not an editable target.
    targets = [resource]
    if op == "U":
        mutable = ["name", "price", "productType"]
        require(set(mutable) <= set(command["attributes"]), f"{cid} 更新字段发生变化")
        targets = [resource + "." + f for f in mutable if "body." + f in input_fields] or [resource]
    steps = [
        step(
            q,
            "request",
            operations=[dict(operation=op, target=t) for t in targets],
            interface_id=q["api_id"],
            input_fields=input_fields,
        ),
        step(a, "response", reply_to=q["id"]),
    ]
    case = dict(version="1.0", project_id=project["project_id"], id=cid, name=name, steps=steps)
    sr_path = folder / "behaviour/SR/main_success.json"
    if not io_path(sr_path).exists():
        return case
    sr = read(sr_path)
    actions = index(sr["action"])
    sr_model = read(root / "structure_model_fusion/SR/structure_model.json")
    require(any(e["entity_type"] == "data_store" for e in sr_model["entities"]), "未找到数据库依据")
    events = []
    for item in sr["Order"]:
        ref = item["ref"]
        if item["kind"] != "action" or ref not in ("A_S2", "A_S4"):
            continue
        act = actions[ref]
        require(item in main["Order"], f"{cid} 内部动作未关联 {ref}")
        text = act["content"]
        if ref == "A_S2":
            require("校验调用身份" in text and "数据类型" in text, "校验语义变化")
            kinds = ["authentication", "validation"]
        else:
            require(act["executor"] == "DB" and "原子操作" in text, "S4 数据库语义变化")
            kinds = ["database"]
        for kind in kinds:
            events.append(dict(id=ref + "-" + kind, kind=kind, text=text, request_id=q["id"]))
    require(len(events) == 3, f"{cid} SR 主路径需重新核对")
    return dict(case, sr_events=events)
