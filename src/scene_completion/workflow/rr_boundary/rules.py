"""Recognize only documented RR validation, field constraint and database causes."""

import re

from scene_completion.analysis.concerns.constraint_atoms import normalize_rules

INPUT = "输入校验"
FIELD = "字段约束"
DATABASE = "数据库异常"
# Detailed concerns stay on interactions; these two families only group scenes.
INPUT_DATA = "输入数据异常"
DATABASE_FAILURE = "外部数据库不可用"
SCENARIO_KEYS = {INPUT_DATA: "rr.input_data", DATABASE_FAILURE: "rr.database_failure"}
CONCERN_KEYS = {
    "数据完整性": "rr.input.completeness",
    "数据类型": "rr.input.type",
    "数据格式": "rr.input.format",
    "数据长度": "rr.input.length",
    "数据大小": "rr.input.size",
    "数据范围": "rr.input.range",
    "数据合法性": "rr.input.legality",
    FIELD: "rr.field_constraint",
    "数据库服务可用性": "rr.database_availability",
}
RULE_CONCERNS = {
    "required": "数据完整性",
    "empty": "数据完整性",
    "type": "数据类型",
    "format": "数据格式",
    "min_length": "数据长度",
    "max_length": "数据长度",
    "max_size": "数据大小",
    "minimum": "数据范围",
    "maximum": "数据范围",
    "enum": "数据合法性",
    "legality": "数据合法性",
    "validation": "数据合法性",
}


def concern_category(cause):
    if cause["category"] == DATABASE:
        return "数据库服务可用性"
    if cause["category"] == FIELD:
        return FIELD
    return RULE_CONCERNS[cause["rule"]]


def scenario_family(cause):
    return DATABASE_FAILURE if cause["category"] == DATABASE else INPUT_DATA


AUTH = re.compile(r"Authorization|Idempotency-Key|x-service-id|权限|认证|Bearer", re.I)
DB = r"(?:数据库(?:服务)?|[\w]*DatabaseService)"
DB_CAUSES = {
    "unavailable": r"不可用|不可达|无法连接|连接失败|连接异常|访问异常",
    "update_failed": r"更新失败",
    "write_failed": r"写入失败",
}
NUMBER = r"(-?\d+(?:\.\d+)?)"
SCOPE = r"(同一服务|同一商家|当前商家|同一merchantId)"
SCOPE_NAMES = {
    "同一服务": "service",
    "同一商家": "merchant",
    "当前商家": "merchant",
    "同一merchantId": "merchant",
}
TYPES = {
    "整数": "integer",
    "数值": "number",
    "字符串": "string",
    "数组": "array",
    "布尔值": "boolean",
}
OPERATIONS = {
    "minimum": "minimum",
    "maximum": "maximum",
    "enum": "enum",
    "max_length": "max_length",
    "min_length": "min_length",
    "max_size": "max_size",
    "format": "format",
    "character_set": "legality",
}


def cause(category, rule, field=None, spec=None):
    return {"category": category, "field": field, "rule": rule, "spec": spec}


def _scope(text):
    match = re.search(SCOPE, text)
    return SCOPE_NAMES[match[1]] if match else None


def positive(field, text):
    if AUTH.search(field):
        return []
    short = field.rsplit(".", 1)[-1]
    if match := re.fullmatch(r"类型\s*[:：]\s*([a-zA-Z]+)", text):
        return [cause(INPUT, "type", field, match[1].lower())]
    if re.fullmatch(r"必填", text):
        return [cause(INPUT, "required", field, True)]
    if re.fullmatch(r"非空|不能为空|不可为空", text):
        return [cause(INPUT, "empty", field, True)]
    if re.search(r"不得改变|不可修改|不允许修改|只能保持原值", text):
        return [cause(FIELD, "immutable", field)]
    if re.search(r"不可重名|不得重名|必须唯一|不得重复", text):
        return [cause(FIELD, "unique", field, _scope(text))]
    # The shared normalizer expects the enum literal rather than its label.
    text = re.sub(r"^枚举\s*", "", text)
    atoms = normalize_rules([text], short, [], character_rules=True)["items"]
    results = []
    for atom in atoms:
        operation, value = atom["operation"], atom["value"]
        if operation not in OPERATIONS or value is None:
            continue
        if operation in {"minimum", "maximum"}:
            value = {"bound": value, "inclusive": not atom.get("exclusive", False)}
        elif operation == "enum":
            value = sorted(value)
        elif operation == "max_size":
            value = {"bound": value, "unit": atom["unit"].lower()}
        results.append(cause(INPUT, OPERATIONS[operation], field, value))
    return results


def _mentioned_field(text, fields):
    qualified = [
        field
        for field in fields
        if re.search(rf"(?<![a-zA-Z0-9_.-]){re.escape(field)}(?![a-zA-Z0-9_.-])", text)
    ]
    if qualified:
        return qualified[0] if len(qualified) == 1 else None
    short = [
        field
        for field in fields
        if re.search(
            rf"(?<![a-zA-Z0-9_.]){re.escape(field.rsplit('.', 1)[-1])}(?![a-zA-Z0-9_.])", text
        )
    ]
    if not short and re.search(r"同名|名称", text):
        short = [field for field in fields if field.rsplit(".", 1)[-1] == "name"]
    return short[0] if len(short) == 1 else None


def _number(value):
    return float(value) if "." in value else int(value)


def _input_cause(field, text):
    if re.search(r"未提供|缺少必填|未填写|缺失", text):
        return cause(INPUT, "required", field, True)
    if re.search(r"为空|空字符串", text):
        return cause(INPUT, "empty", field, True)
    if match := re.search(r"(?:不是|非)(整数|数值|字符串|数组|布尔值)", text):
        return cause(INPUT, "type", field, TYPES[match[1]])
    if match := re.search(r"不在\s*([A-Z0-9_]+(?:\s*[/|、]\s*[A-Z0-9_]+)+)\s*(?:的)?集合", text):
        values = sorted(re.split(r"\s*[/|、]\s*", match[1]))
        return cause(INPUT, "enum", field, values)
    if match := re.search(r"(?:长度|字符数).*?(超过|低于)\s*" + NUMBER, text):
        rule = "max_length" if match[1] == "超过" else "min_length"
        return cause(INPUT, rule, field, _number(match[2]))
    if match := re.search(
        r"超过\s*" + NUMBER + r"\s*(GiB|MiB|KiB|GB|MB|KB|bytes?|B|字节)", text, re.I
    ):
        return cause(
            INPUT, "max_size", field, {"bound": _number(match[1]), "unit": match[2].lower()}
        )
    if match := re.search(r"(超过|高于|低于|不高于|不低于)\s*" + NUMBER, text):
        rule = "maximum" if match[1] in {"超过", "高于", "不低于"} else "minimum"
        return cause(
            INPUT,
            rule,
            field,
            {"bound": _number(match[2]), "inclusive": not match[1].startswith("不")},
        )
    for rule, pattern in (
        ("type", r"类型不符|类型错误"),
        ("format", r"格式错误|格式不符|不符合.{0,16}格式"),
        ("legality", r"非法字符|不允许的字符|不允许的字段|不允许的取值"),
        ("validation", r"参数.{0,8}(?:无效|非法|不合法)|校验失败|请求参数缺失"),
    ):
        if re.search(pattern, text):
            return cause(INPUT, rule, field)
    return None


def negative(text, fields):
    if AUTH.search(text) or re.search(r"成功响应|CloudMap|下游处理超时", text, re.I):
        return None
    db = re.search(DB, text, re.I)
    if db:
        for rule, pattern in DB_CAUSES.items():
            if re.search(pattern, text[db.end() : db.end() + 24]):
                return cause(DATABASE, rule)
    field = _mentioned_field(text, fields)
    if re.search(r"已有同名|名称.{0,8}(?:重复|已存在)|同名.{0,8}(?:存在|冲突)", text):
        return cause(FIELD, "unique", field, _scope(text))
    if re.search(r"不可修改|不得修改|与原.{0,30}(?:不同|不一致)", text) and field:
        return cause(FIELD, "immutable", field)
    if field or re.search(r"请求参数|输入数据|请求体", text):
        return _input_cause(field, text)
    return None


def handling(text):
    """Capture literal external assertions plus the distinct actions/state effects."""
    separators = r"[；;。]|[,，](?=\s*(?:不执行|不再|终止|停止|拒绝|回到|返回|(?:系统)?(?:事务)?回滚|重试|联系|维持|保留))"
    clauses = [part.strip() for part in re.split(separators, text.strip()) if part.strip()]
    parts = {
        "response_status": None,
        "error_code": None,
        "response_text": [],
        "actions": [],
    }
    for clause in clauses:
        if match := re.fullmatch(
            r"返回\s*(?:HTTP\s*)?([45]\d\d)(?:\s*[,，]\s*error\.code=([\w-]+))?", clause
        ):
            if parts["response_status"] is None:
                parts["response_status"] = int(match[1])
                parts["error_code"] = match[2]
            else:
                parts["response_text"].append(clause)
        elif re.match(r"返回(?!(?:上一步|上一页|.{0,8}(?:输入|填写).{0,8}步骤))|提示|报错", clause):
            parts["response_text"].append(clause)
        else:
            parts["actions"].append(clause)
    return parts


def verified_path(outcome):
    response = outcome["response_status"] or outcome["response_text"]
    action = any(
        re.search(r"不执行|不再|终止|停止|拒绝|回到|返回|回滚|重试|保留|保持|不修改|不改变", part)
        for part in outcome["actions"]
    )
    return bool(response and action) and not any(
        re.search(r"待确认|未明确|未知|待定", part)
        for part in outcome["actions"] + outcome["response_text"]
    )


def explicit_ui_failure(outcome):
    return verified_path(outcome) and any(
        re.search(r"^提示.{0,30}(?:失败|错误|不合法|已存在|重复)", text)
        for text in outcome["response_text"]
    )


def failure_condition(c):
    """Describe the negation of a declared positive check without adding policy."""
    field, rule, value = c["field"] or "数据库", c["rule"], c["spec"]
    if rule in {"minimum", "maximum"}:
        operator = {
            ("minimum", True): "<",
            ("minimum", False): "<=",
            ("maximum", True): ">",
            ("maximum", False): ">=",
        }[rule, value["inclusive"]]
        return f"{field} {operator} {value['bound']}"
    return {
        "required": f"{field} 未提供",
        "empty": f"{field} 为空",
        "type": f"{field} 的类型不是 {value}",
        "enum": f"{field} 不在允许集合 {value} 中",
        "max_length": f"{field} 长度超过 {value}",
        "min_length": f"{field} 长度小于 {value}",
        "max_size": f"{field} 大小超出 {value}",
        "format": f"{field} 不符合格式约束 {value}",
        "legality": f"{field} 包含不允许的字符",
        "unique": f"{field} 在约定范围内重复（{value or '范围待明确'}）",
        "immutable": f"{field} 被修改为与原值不同",
        "unavailable": "数据库不可用",
        "update_failed": "数据库更新失败",
        "write_failed": "数据库写入失败",
    }.get(rule, f"{field} 不满足 {rule} 约束")
