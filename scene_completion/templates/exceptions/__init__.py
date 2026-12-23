from .inter_entity import TEMPLATES

REASONS = {
    "auth_failed": "身份认证失败",
    "role_denied": "角色 {role} 无权对{entity}执行 {op}",
    "out_of_scope": "用户尝试访问其他用户的{entity}",
    "no_change": "未修改{entity}的任何内容就提交",
    "unsaved_exit": "编辑{entity}时未保存就退出",
    "confirm_action": "用户可能误触{op}操作（{entity}）",
    "timeout": "等待{sender}响应超时",
    "llm_data": "{sender}返回的数据不符合预期格式",
    "not_found": "指定的{entity}不存在",
    "empty_list": "未查询到匹配的{entity}",
    "database_failure": "数据库操作执行失败",
}
OPS = {
    "D": "删除",
    "C": "创建",
    "U": "更新",
    "Publish": "发布",
    "Offline": "下线",
    "Unbind": "解绑",
    "HighRisk": "高危",
    "Bind": "绑定",
    "R.R_detail": "查询详情",
    "R.R_list": "查询列表",
}


def input_reason(fields):
    """Keep explicit bounds in the single RR alternative."""
    from scene_completion.concerns.data import effective_field

    if not fields:
        return "输入数据校验失败"
    details = []
    for field in map(effective_field, fields):
        reasons = []
        if field.get("required"):
            reasons.append("缺失")
        if "type" in field:
            reasons.append("类型不符合 " + field["type"])
        if "format" in field:
            reasons.append("格式不符合 " + field["format"])
        for key, desc in [
            ("min_length", "长度小于 "),
            ("max_length", "长度大于 "),
            ("max_bytes", "字节数超过 "),
            ("minimum", "数值小于 "),
            ("maximum", "数值大于 "),
        ]:
            if key in field:
                reasons.append(desc + str(field[key]))
        if "values" in field:
            reasons.append("取值超出 [" + ", ".join(map(str, field["values"])) + "]")
        details.append(field["path"] + "（" + ("、".join(reasons) or "校验失败") + "）")
    return "输入数据校验失败，涉及字段为" + "、".join(details)


def reason(ctx, r):
    template = r["template_id"]
    if r["rule_id"].startswith("business."):
        return ctx.project.rules[r["rule_id"].split(".", 1)[1]]["exception"]

    def name(key):
        return ctx.project.entities[key]["name"]

    fmt = TEMPLATES[template][r["rule_id"].split(".")[1]] if template in TEMPLATES else REASONS[template]
    text = fmt.format(
        entity=name(r["targets"][0].split(".")[0]) if "targets" in r else "",
        related="、".join(map(name, r.get("related", []))),
        role=r.get("role", ""),
        op=OPS.get(r.get("operation"), r.get("operation")),
        sender=ctx.project.actors[ctx.steps[r["step_id"]]["sender"]]["name"],
    )
    if template == "database_failure":
        text = ctx.case["name"] + "时" + text
    return text
