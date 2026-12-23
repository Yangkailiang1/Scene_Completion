"""06 handling templates. Keep user-facing actions separate from recognition."""

ACTIONS = {
    "confirm_action": "confirm_action",
    "unsaved_exit": "confirm_leave",
    "empty_list": "return_empty",
}
TEXT = {
    "auth_failed": "提示用户重新进行身份认证",
    "role_denied": "拒绝操作并提示无权限",
    "out_of_scope": "拒绝访问并提示无权限",
    "no_change": "提示未修改任何内容",
    "confirm_action": "请求二次确认，确认后才执行，取消则不执行",
    "unsaved_exit": "提示内容未保存，确认离开则放弃编辑，取消则继续编辑",
    "timeout": "提示外部服务不可用，请稍后重试",
    "llm_data": "提示模型返回数据格式不符合要求，请重试",
    "request_invalid": "提示输入数据校验失败，请检查并重新输入",
    "not_found": "提示目标对象不存在",
    "empty_list": "返回空列表",
    "database_failure": "提示数据库操作失败，请稍后重试",
}


def resolve(ctx, c):
    t = c["template_id"]
    action = ACTIONS.get(t, "stop")
    if c["rule_id"].startswith("business."):
        rule = ctx.project.rules[c["rule_id"].split(".", 1)[1]]
        if rule.get("response"):
            return dict(
                action=action,
                response_source="constraint",
                source_id=rule["id"],
                response=rule["response"],
            )
    key = c["rule_id"].split(".")[1] if t in ("contains", "binds") else t
    return dict(
        action=action,
        response_source="template",
        source_id="response." + key,
        response=TEXT.get(t, "提示" + c["reason"]),
    )
