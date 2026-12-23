"""Mini-mall only. RR is the system boundary."""

from scene_completion.common.io import read, require


def extract(root):
    rr = read(root / "structure_model_fusion/RR/structure_model.json")
    items = rr["entities"]
    names = [a["use_case_id"] for a in items if a["entity_type"] == "use_case"]
    actors = [
        {"id": a["entity_id"], "kind": "human", "name": a["canonical_name"], "role": "merchant"}
        for a in items
        if a["entity_type"] == "actor"
    ]
    require(len(actors) == 1 and actors[0]["name"] == "商家", "请重新映射参与者")
    actors.append(dict(id="RR-SYSTEM", kind="system", name=rr["scope"]["target_system"]))
    auth = any(
        a.get("scenario_kind") == "exception" and a["canonical_name"] == "身份认证失败" for a in items
    )
    return dict(
        version="1.0",
        project_id="mini-mall",
        case_order=names,
        actors=actors,
        permissions=[],
        auth_exception_present=auth,
    )
