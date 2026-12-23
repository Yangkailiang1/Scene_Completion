"""Two relationship templates, each with two directed rules."""

TEMPLATES = {
    "contains": {
        "parent_missing": "{entity}所属的{related}不存在",
        "cascade": "级联删除{entity}后仍有{related}未删除",
    },
    "binds": {
        "bind_missing": "待绑定的{related}不存在",
        "unbind": "删除{entity}时仍有关联的{related}未解除绑定",
    },
}
