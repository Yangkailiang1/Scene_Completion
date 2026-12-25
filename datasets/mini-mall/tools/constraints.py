"""Agent-curated rules. Only positive text is used as evidence."""

from scene_completion.common.io import require
from scene_completion.common.paths import io_path

# Stable rule ID, positive statement, class, operations, affected fields, violation.
RULES = [
    (
        "merchant_name",
        "同一merchantId下name不可重名",
        "unique",
        ["C", "U"],
        ["name"],
        "同一商家下已存在同名商品",
    ),
    ("draft", "仅DRAFT可更新或删除", "state", ["U", "D"], [], "商品不在 DRAFT 状态，不能更新或删除"),
    (
        "kind_fixed",
        "Product.productType创建后不可变",
        "state",
        ["U"],
        ["productType"],
        "更新时改变了不可修改的商品类型",
    ),
    (
        "service_price",
        "productType为SERVICE时price必须大于等于1",
        "attribute_relation",
        ["C", "U"],
        ["productType", "price"],
        "服务商品的价格低于 1",
    ),
    (
        "publish_status",
        "仅UC-005可由DRAFT改为PUBLISHED",
        "state",
        ["Publish"],
        [],
        "商品不在 DRAFT 状态，不能发布",
    ),
    ("publish_price", "name非空且price>0", "state", ["Publish"], [], "待发布商品价格不大于 0"),
    ("publish_name", "name非空且price>0", "state", ["Publish"], [], "待发布商品名称为空"),
]


def extract(root):
    lines = io_path(root / "功能设计_spec.md").read_text(encoding="utf-8").splitlines()
    rules = []
    for rid, quote, kind, ops, fields, reason in RULES:
        line = next(
            (i for i, t in enumerate(lines, 1) if t.startswith(("- Product.", "S4.")) and quote in t),
            None,
        )
        require(line, f"正向依据改变，请重新判断 {rid}")
        rules.append(
            dict(
                id=rid,
                scope="single_entity",
                type=kind,
                operations=ops,
                targets=["Product." + x for x in fields] or ["Product"],
                exception=reason,
                source=f"功能设计_spec.md:L{line} {quote}",
            )
        )
    # All three positive S4 steps require a version check. The source does
    # not specify the comparison algorithm, so do not assert a particular code.
    checked = []
    current = None
    actions = {"UC-003": "U", "UC-004": "D", "UC-005": "Publish"}
    for lineno, text in enumerate(lines, 1):
        if text.startswith("## UC-"):
            current = text[3:9]
        if (
            current in actions
            and text.startswith("S4.")
            and "核对" in text
            and "version" in text.split("成功")[0]
        ):
            checked.append((actions[current], lineno))
    require({op for op, _ in checked} == set(actions.values()), "商品版本校验依据有变动")
    rules.append(
        dict(
            id="version_check",
            scope="single_entity",
            type="state",
            operations=[op for op, _ in checked],
            targets=["Product"],
            exception="商品版本校验未通过",
            source="功能设计_spec.md " + ", ".join(f"L{line}" for _, line in checked) + " 核对商品版本",
        )
    )
    return dict(constraints=rules)
