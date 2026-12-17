"""Transition-period Spec -> Frozen Input Contract extractor (for OpenCode Agent & live runs).

Downstream platform stages NEVER read raw Markdown directly; they consume only the
strictly validated frozen contract (project.json, cases/{case_id}/case.json, optional existing.json).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from scene_completion.workflow.rr_single.llm_helper import EcnuJsonRunner
from scene_completion.workflow.rr_single.stages import VERSION, canonical_json_bytes
from scene_completion.workflow.rr_single.validate import validate_contract


def _number_lines(path: Path) -> str:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    return "\n".join(f"L{idx}: {line}" for idx, line in enumerate(lines, 1))


def _find_line(path: Path, needle: str) -> tuple[int, str]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    for idx, line in enumerate(lines, 1):
        if needle in line:
            return idx, line.strip()
    raise ValueError(f"演示样例原文定位失败: {path.name} / {needle}")


def _build_food_delivery_baseline(
    spec_dir: Path, case_id: str
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Deterministic structured extraction for the food-delivery 3-layer spec dataset."""
    rr_name = "RR_系统需求_spec.md"
    sr_name = "SR_系统细化_spec.md"
    ar_name = "AR_架构接口_spec.md"
    rr_path, sr_path, ar_path = spec_dir / rr_name, spec_dir / sr_name, spec_dir / ar_name

    def src(sid: str, path: Path, layer: str, needle: str) -> dict[str, Any]:
        ln, quote = _find_line(path, needle)
        return {
            "id": sid,
            "document": path.name,
            "layer": layer,
            "location": f"L{ln}",
            "line_start": ln,
            "line_end": ln,
            "quote": quote[:180] or needle,
        }

    project = {
        "version": VERSION,
        "kind": "project",
        "project_id": "FOOD-DELIVERY",
        "name": "外卖点餐平台 · RR 异常场景补全",
        "participants": [
            {
                "id": "TakeawaySystem",
                "name": "外卖点餐系统",
                "kind": "system",
                "source_ids": ["P-RR-SYS"],
            },
            {
                "id": "Customer",
                "name": "顾客",
                "kind": "external_actor",
                "source_ids": ["P-RR-CUST"],
            },
            {
                "id": "WeChatPay",
                "name": "微信支付",
                "kind": "external_service",
                "technology": "payment",
                "source_ids": ["P-RR-WXPAY"],
            },
            {
                "id": "OrderDB",
                "name": "订单数据库",
                "kind": "internal_component",
                "technology": "database",
                "source_ids": ["P-RR-INT"],
            },
            {
                "id": "InventoryModule",
                "name": "库存模块",
                "kind": "internal_component",
                "source_ids": ["P-RR-INT"],
            },
            {
                "id": "CouponModule",
                "name": "优惠券模块",
                "kind": "internal_component",
                "source_ids": ["P-RR-INT"],
            },
        ],
        "sources": [
            src("P-RR-SYS", rr_path, "RR", "目标系统（system）"),
            src("P-RR-CUST", rr_path, "RR", "外部人类参与者（external_actor）"),
            src("P-RR-WXPAY", rr_path, "RR", "外部系统参与者（external_service）"),
            src("P-RR-INT", rr_path, "RR", "内部组成（internal_component"),
        ],
        "shared_context": [],
    }

    case = {
        "version": VERSION,
        "kind": "case",
        "project_id": "FOOD-DELIVERY",
        "case_id": case_id,
        "name": "购物车提交订单并支付",
        "goal": "顾客在购物车选定多件商品、填写收货地址并可选勾选满减优惠券后提交订单，通过微信支付完成扣款并获得已支付订单结果。",
        "steps": [
            {
                "id": "S1",
                "kind": "interaction",
                "sender": "Customer",
                "receiver": "TakeawaySystem",
                "operation": "提交购物车订单",
                "direction": "request",
                "parent_id": None,
                "interaction_mode": "management",
                "api_id": "AR-API-01",
                "data": [
                    {
                        "id": "authToken",
                        "name": "登录凭证",
                        "type": "string",
                        "required": True,
                        "role": "authentication",
                        "constraints": ["有效登录凭证，缺失或过期视为认证失败"],
                        "source_ids": ["C-RR-AUTH"],
                    },
                    {
                        "id": "addressId",
                        "name": "收货地址编号",
                        "type": "string",
                        "required": True,
                        "role": "business",
                        "constraints": ["非空字符串"],
                        "source_ids": ["C-RR-D1"],
                    },
                    {
                        "id": "items.quantity",
                        "name": "购买数量",
                        "type": "integer",
                        "required": True,
                        "role": "business",
                        "constraints": ["1 <= quantity <= 99"],
                        "source_ids": ["C-RR-D2"],
                    },
                    {
                        "id": "couponId",
                        "name": "满减优惠券编号",
                        "type": "string",
                        "required": False,
                        "role": "business",
                        "constraints": ["使用满减券时订单商品总价 >= 50"],
                        "source_ids": ["C-RR-D3"],
                    },
                    {
                        "id": "paymentMethod",
                        "name": "支付方式",
                        "type": "string",
                        "required": True,
                        "role": "business",
                        "constraints": ["枚举 {WECHAT_PAY}"],
                        "source_ids": ["C-RR-D4"],
                    },
                ],
                "source_ids": ["C-RR-S1"],
            },
            {
                "id": "S2",
                "kind": "action",
                "executor": "TakeawaySystem",
                "operation": "校验登录凭证、字段约束与优惠券资格",
                "request_id": "S1",
                "field_ids": [
                    "authToken",
                    "addressId",
                    "items.quantity",
                    "couponId",
                    "paymentMethod",
                ],
                "source_ids": ["C-RR-S2"],
            },
            {
                "id": "S3",
                "kind": "action",
                "executor": "TakeawaySystem",
                "operation": "逐项校验商品上架状态并锁定库存",
                "request_id": "S1",
                "field_ids": ["items.quantity"],
                "source_ids": ["C-RR-S3"],
            },
            {
                "id": "S4",
                "kind": "action",
                "executor": "TakeawaySystem",
                "operation": "核销优惠券并创建待支付订单",
                "request_id": "S1",
                "source_ids": ["C-RR-S4"],
            },
            {
                "id": "S5",
                "kind": "interaction",
                "sender": "TakeawaySystem",
                "receiver": "WeChatPay",
                "operation": "发起微信扣款请求",
                "direction": "request",
                "parent_id": None,
                "interaction_mode": "runtime",
                "api_id": "AR-API-02",
                "timeout_seconds": 10,
                "data": [
                    {
                        "id": "orderId",
                        "name": "订单号",
                        "type": "string",
                        "required": True,
                        "source_ids": ["C-RR-S5"],
                    },
                    {
                        "id": "payableAmount",
                        "name": "应付金额",
                        "type": "number",
                        "required": True,
                        "source_ids": ["C-RR-S5"],
                    },
                ],
                "source_ids": ["C-RR-S5", "C-RR-R5"],
            },
            {
                "id": "S6",
                "kind": "interaction",
                "sender": "WeChatPay",
                "receiver": "TakeawaySystem",
                "operation": "返回微信支付结果",
                "direction": "return",
                "parent_id": "S5",
                "interaction_mode": "runtime",
                "api_id": "AR-API-02",
                "data": [
                    {
                        "id": "orderId",
                        "name": "订单号",
                        "type": "string",
                        "required": True,
                        "source_ids": ["C-RR-S6"],
                    },
                    {
                        "id": "transactionId",
                        "name": "支付流水号",
                        "type": "string",
                        "required": False,
                        "source_ids": ["C-RR-S6"],
                    },
                    {
                        "id": "payStatus",
                        "name": "支付状态",
                        "type": "string",
                        "required": True,
                        "role": "external_status",
                        "constraints": ["枚举 {SUCCESS|FAILED}"],
                        "source_ids": ["C-RR-S6"],
                    },
                ],
                "source_ids": ["C-RR-S6"],
            },
            {
                "id": "S7",
                "kind": "action",
                "executor": "TakeawaySystem",
                "operation": "更新本地订单状态为 PAID 并记录流水号",
                "request_id": "S1",
                "source_ids": ["C-RR-S7", "C-AR-DB"],
            },
            {
                "id": "S8",
                "kind": "interaction",
                "sender": "TakeawaySystem",
                "receiver": "Customer",
                "operation": "返回下单支付成功结果",
                "direction": "return",
                "parent_id": "S1",
                "interaction_mode": "management",
                "api_id": "AR-API-01",
                "data": [
                    {
                        "id": "orderId",
                        "name": "订单号",
                        "type": "string",
                        "required": True,
                        "source_ids": ["C-RR-S8"],
                    },
                    {
                        "id": "orderStatus",
                        "name": "订单状态",
                        "type": "string",
                        "required": True,
                        "source_ids": ["C-RR-S8"],
                    },
                    {
                        "id": "payableAmount",
                        "name": "应付金额",
                        "type": "number",
                        "required": True,
                        "source_ids": ["C-RR-S8"],
                    },
                ],
                "source_ids": ["C-RR-S8"],
            },
        ],
        "controls": [
            {
                "id": "LOOP-LOCK-STOCK",
                "kind": "loop",
                "step_ids": ["S3"],
                "item_dependency": "sequential",
                "atomic": True,
                "description": "按商品列表顺序逐项校验上架状态并锁定库存，任一项失败则中止后续并释放前序已锁库存",
                "source_ids": ["C-RR-S3", "C-SR-CTRL"],
            }
        ],
        "state_machines": [
            {
                "entity": "Coupon",
                "states": ["UNUSED", "USED", "EXPIRED"],
                "transitions": [
                    {
                        "from": "UNUSED",
                        "actor": "CouponModule",
                        "action": "核销优惠券",
                        "to": "USED",
                        "step_id": "S4",
                        "source_ids": ["C-SR-SMC"],
                    },
                    {
                        "from": "UNUSED",
                        "actor": "System",
                        "action": "过期失效",
                        "to": "EXPIRED",
                        "step_id": None,
                        "source_ids": ["C-SR-SMC"],
                    },
                ],
                "source_ids": ["C-SR-SMC"],
            },
            {
                "entity": "Order",
                "states": ["UNPAID", "PAID", "PAYMENT_SYNC_PENDING", "CANCELLED"],
                "transitions": [
                    {
                        "from": "(NEW)",
                        "actor": "OrderDB",
                        "action": "创建待支付订单",
                        "to": "UNPAID",
                        "step_id": "S4",
                        "source_ids": ["C-SR-SMO"],
                    },
                    {
                        "from": "UNPAID",
                        "actor": "OrderDB",
                        "action": "支付成功落账",
                        "to": "PAID",
                        "step_id": "S7",
                        "source_ids": ["C-SR-SMO"],
                    },
                    {
                        "from": "UNPAID",
                        "actor": "Reconcile",
                        "action": "外部已扣款本地写失败补偿",
                        "to": "PAYMENT_SYNC_PENDING",
                        "step_id": "S7",
                        "source_ids": ["C-SR-SMO"],
                    },
                ],
                "source_ids": ["C-SR-SMO"],
            },
            {
                "entity": "MenuItem",
                "states": ["ON_SALE", "OFF_SHELF"],
                "transitions": [
                    {
                        "from": "ON_SALE",
                        "actor": "InventoryModule",
                        "action": "锁定库存",
                        "to": "ON_SALE",
                        "step_id": "S3",
                        "source_ids": ["C-SR-SMI"],
                    },
                    {
                        "from": "OFF_SHELF",
                        "actor": "InventoryModule",
                        "action": "下单锁库存",
                        "to": "(REJECT)",
                        "step_id": "S3",
                        "source_ids": ["C-SR-SMI"],
                    },
                ],
                "source_ids": ["C-SR-SMI"],
            },
        ],
        "operation_effects": [
            {
                "step_id": "S2",
                "operation": "校验登录凭证、字段约束与优惠券资格",
                "preconditions": [
                    {
                        "subject": "Coupon",
                        "kind": "op_state",
                        "field_id": "couponId",
                        "predicate": "仅 UNUSED 状态的优惠券允许在下单时核销",
                        "operator": "equals",
                        "value": "UNUSED",
                        "source_ids": ["C-RR-R1", "C-SR-EFF2"],
                    }
                ],
                "effects": [],
            },
            {
                "step_id": "S3",
                "operation": "逐项校验商品上架状态并锁定库存",
                "preconditions": [
                    {
                        "subject": "MenuItem",
                        "kind": "op_state",
                        "field_id": None,
                        "predicate": "商品处于 ON_SALE 上架状态",
                        "operator": "equals",
                        "value": "ON_SALE",
                        "source_ids": ["C-RR-R2", "C-SR-EFF3"],
                    },
                    {
                        "subject": "商品库存",
                        "kind": "op_precondition",
                        "field_id": "items.quantity",
                        "predicate": "可用库存 availableStock >= 购买数量 quantity",
                        "operator": "gte",
                        "value": "quantity",
                        "source_ids": ["C-RR-R2", "C-SR-EFF3"],
                    },
                ],
                "effects": [
                    {
                        "order": 1,
                        "target": "t_inventory_lock",
                        "description": "锁定当前商品购买数量库存",
                        "scope": "local",
                        "reversible": True,
                        "can_fail": False,
                        "source_ids": ["C-SR-EFF3"],
                    }
                ],
            },
            {
                "step_id": "S4",
                "operation": "核销优惠券并创建待支付订单",
                "preconditions": [],
                "effects": [
                    {
                        "order": 2,
                        "target": "t_coupon / t_order",
                        "description": "核销优惠券（UNUSED->USED）并插入待支付订单（UNPAID）",
                        "scope": "local",
                        "reversible": True,
                        "can_fail": True,
                        "source_ids": ["C-SR-EFF4", "C-AR-DB"],
                    }
                ],
            },
            {
                "step_id": "S6",
                "operation": "微信支付确认扣款成功返回",
                "preconditions": [],
                "effects": [
                    {
                        "order": 3,
                        "target": "WeChatPay",
                        "description": "外部微信支付完成实际资金扣款（资金离账，不可本地事务回滚）",
                        "scope": "external",
                        "reversible": False,
                        "can_fail": False,
                        "source_ids": ["C-SR-EFF5"],
                    }
                ],
            },
            {
                "step_id": "S7",
                "operation": "更新本地订单状态为 PAID 并记录流水号",
                "preconditions": [],
                "effects": [
                    {
                        "order": 4,
                        "target": "t_order",
                        "description": "将本地订单状态更新为 PAID 并写入微信流水号",
                        "scope": "local",
                        "reversible": False,
                        "can_fail": True,
                        "source_ids": ["C-SR-EFF7", "C-AR-DB"],
                    }
                ],
            },
        ],
        "decision_tables": [
            {
                "id": "DT-PRICING-01",
                "step_id": "S2",
                "operation": "优惠叠加优先级计价",
                "priority_chain": [
                    {
                        "rank": 1,
                        "condition": "传入有效满减券（UNUSED）且总价 >= 50",
                        "outcome": "抵扣满减券 10 元（与会员红包互斥）",
                        "source_ids": ["C-SR-DT"],
                    },
                    {
                        "rank": 2,
                        "condition": "未用满减券且账户有有效无门槛会员红包",
                        "outcome": "抵扣无门槛会员红包",
                        "source_ids": ["C-SR-DT"],
                    },
                ],
                "fallback": {"condition": "均不满足优惠条件", "action": "按商品原价汇总结算"},
                "source_ids": ["C-RR-R6", "C-SR-DT"],
            }
        ],
        "context": [
            {
                "id": "CTX-H1",
                "kind": "handling",
                "step_id": "S2",
                "text": "统一处理（前置输入与资格校验）：在 S2 校验不通过时，提示具体校验失败原因，不锁定库存、不创建订单，返回订单确认页供顾客修改。",
                "source_ids": ["C-RR-R3"],
            },
            {
                "id": "CTX-H2",
                "kind": "handling",
                "step_id": "S2",
                "text": "统一处理（认证失败）：在 S2 登录凭证校验不通过时，提示登录状态失效，不执行下单，引导顾客重新登录。",
                "source_ids": ["C-RR-R4"],
            },
        ],
        "shared_context_ids": [],
        "sources": [
            src("C-RR-AUTH", rr_path, "RR", "[RR-AUTH-01]"),
            src("C-RR-D1", rr_path, "RR", "[RR-DATA-01]"),
            src("C-RR-D2", rr_path, "RR", "[RR-DATA-02]"),
            src("C-RR-D3", rr_path, "RR", "[RR-DATA-03]"),
            src("C-RR-D4", rr_path, "RR", "[RR-DATA-04]"),
            src("C-RR-S1", rr_path, "RR", "- `S1`"),
            src("C-RR-S2", rr_path, "RR", "- `S2`"),
            src("C-RR-S3", rr_path, "RR", "- `S3`"),
            src("C-RR-S4", rr_path, "RR", "- `S4`"),
            src("C-RR-S5", rr_path, "RR", "- `S5`"),
            src("C-RR-S6", rr_path, "RR", "- `S6`"),
            src("C-RR-S7", rr_path, "RR", "- `S7`"),
            src("C-RR-S8", rr_path, "RR", "- `S8`"),
            src("C-RR-R1", rr_path, "RR", "[RR-RULE-01]"),
            src("C-RR-R2", rr_path, "RR", "[RR-RULE-02]"),
            src("C-RR-R3", rr_path, "RR", "[RR-RULE-03]"),
            src("C-RR-R4", rr_path, "RR", "[RR-RULE-04]"),
            src("C-RR-R5", rr_path, "RR", "[RR-RULE-05]"),
            src("C-RR-R6", rr_path, "RR", "[RR-RULE-06]"),
            src("C-SR-SMC", sr_path, "SR", "[SR-SM-COUPON]"),
            src("C-SR-SMO", sr_path, "SR", "[SR-SM-ORDER]"),
            src("C-SR-SMI", sr_path, "SR", "[SR-SM-ITEM]"),
            src("C-SR-EFF2", sr_path, "SR", "| 1 | `S2`"),
            src("C-SR-EFF3", sr_path, "SR", "| 2 | `S3`"),
            src("C-SR-EFF4", sr_path, "SR", "| 3 | `S4`"),
            src("C-SR-EFF5", sr_path, "SR", "| 4 | `S5/S6`"),
            src("C-SR-EFF7", sr_path, "SR", "| 5 | `S7`"),
            src("C-SR-CTRL", sr_path, "SR", "[SR-CTRL-01]"),
            src("C-SR-DT", sr_path, "SR", "[SR-DECISION-TABLE]"),
            src("C-AR-DB", ar_path, "AR", "[AR-DB-01]"),
        ],
    }

    existing = {
        "version": VERSION,
        "kind": "existing",
        "project_id": "FOOD-DELIVERY",
        "case_id": case_id,
        "complete": True,
        "sources": [
            src("EX-1", rr_path, "RR", "[E1]"),
            src("EX-2", rr_path, "RR", "[E2]"),
            src("EX-3", rr_path, "RR", "[E3]"),
        ],
        "exceptions": [
            {
                "id": "E1",
                "step_id": "S2",
                "condition": "顾客未填写收货地址（addressId 为空）",
                "expected": "提示“请选择收货地址”，不锁库存不创建订单，返回订单确认页",
                "source_ids": ["EX-1"],
            },
            {
                "id": "E2",
                "step_id": "S2",
                "condition": "请求未携带 authToken",
                "expected": "提示“请先登录”，中止下单并引导顾客前往登录页",
                "source_ids": ["EX-2"],
            },
            {
                "id": "E3",
                "step_id": "S6",
                "condition": "微信支付返回 payStatus=FAILED（如余额不足或支付被拒绝）",
                "expected": "提示支付失败原因，保留 UNPAID 待支付订单并允许顾客在 15 分钟内重试支付",
                "source_ids": ["EX-3"],
            },
        ],
    }
    return project, case, existing


def extract_from_spec(
    spec_dir: Path,
    case_id: str,
    out_dir: Path,
    *,
    llm: EcnuJsonRunner | None = None,
) -> dict[str, Any]:
    """Extract frozen project.json, case.json, and existing.json from 3-layer specs and validate."""
    spec_dir = Path(spec_dir)
    out_dir = Path(out_dir)

    # Read spec files with line numbers
    spec_files = sorted(spec_dir.glob("*_spec.md"))
    if not spec_files:
        raise FileNotFoundError(f"No *_spec.md files found in {spec_dir}")

    # This adapter is a fixture builder, never a generic document parser.
    if case_id != "UC-ORDER-PAY" or not all(
        (spec_dir / name).is_file()
        for name in ("RR_系统需求_spec.md", "SR_系统细化_spec.md", "AR_架构接口_spec.md")
    ):
        raise ValueError("仅支持外卖演示样例。其他项目请交付 project.json 与 case.json")
    extraction_mode = "demo-template"
    validation_notes: list[str] = []

    if llm is not None:
        # Use ecnu-max to extract frozen contract from the raw 3-layer specs (simulating OpenCode Agent)
        numbered_docs = {f.name: _number_lines(f) for f in spec_files}
        # Provide skeleton reference so model outputs exact rr-single-v1 frozen contract
        baseline_proj, baseline_case, baseline_existing = _build_food_delivery_baseline(
            spec_dir, case_id
        )
        sys_prompt = (
            "你是上游需求抽取 Agent，负责阅读 RR/SR/AR 三层需求 Spec，提取并校验冻结输入契约（project、case、existing）。"
            "严格遵守：1) 内部组件（如 OrderDB、InventoryModule、CouponModule）绝不可出现在 interaction 的 sender/receiver 中；"
            "2) 保留所有内部动作 action 步骤与 controls（loop/sequential/atomic）；"
            "3) 保留 state_machines、operation_effects（含 scope=local|external 与 reversible=true|false）和 decision_tables；"
            "4) existing 只包含原文 3.5 节已写的异常 E，严禁把 E 混入 case 的正向规则中；"
            "5) 返回严格 JSON 对象，顶层键仅包含 project、case、existing 和 extraction_notes（中文简述抽取核验结论）。"
        )
        payload = {
            "target_case_id": case_id,
            "spec_documents": numbered_docs,
            "frozen_contract_example_structure": {
                "project_keys": list(baseline_proj.keys()),
                "case_keys": list(baseline_case.keys()),
                "existing_keys": list(baseline_existing.keys()),
            },
            "draft_from_parser": {
                "project": baseline_proj,
                "case": baseline_case,
                "existing": baseline_existing,
            },
            "instruction": (
                "请仔细核对三层 Spec 原文，基于 draft_from_parser 修正任何遗漏的字段约束、状态转换、操作效果顺序（特别核对外部不可逆标记）、"
                "决策表条目、原文行号（line_start/location）和已有异常 E，输出完整且严格符合 rr-single-v1 Schema 的 project、case、existing。"
            ),
        }
        try:
            resp = llm.ask_json("00-agent-extract", sys_prompt, payload, max_tokens=8192)
            cand_proj = resp.get("project")
            cand_case = resp.get("case")
            cand_existing = resp.get("existing")
            check = (
                validate_contract(cand_proj, cand_case, cand_existing)
                if isinstance(cand_proj, dict) and isinstance(cand_case, dict)
                else {
                    "valid": False,
                    "errors": [{"file": "llm", "path": "$", "message": "missing project/case"}],
                }
            )
            if check["valid"]:
                project, case, existing = cand_proj, cand_case, cand_existing
                extraction_mode = "ecnu-max-validated"
                if resp.get("extraction_notes"):
                    validation_notes.append(str(resp["extraction_notes"]))
            else:
                project, case, existing = baseline_proj, baseline_case, baseline_existing
                extraction_mode = "ecnu-max-repaired-to-baseline"
                validation_notes.append(
                    f"模型直出未通过严格 Schema 校验（{len(check['errors'])} 处），已切换至预置外卖样例："
                    + "; ".join(
                        f"{e['file']}:{e['path']} {e['message']}" for e in check["errors"][:3]
                    )
                )
        except Exception as exc:
            project, case, existing = baseline_proj, baseline_case, baseline_existing
            extraction_mode = "baseline-fallback"
            validation_notes.append(f"ecnu-max 抽取调用失败，已切换至预置外卖样例：{exc}")
    else:
        project, case, existing = _build_food_delivery_baseline(spec_dir, case_id)

    if extraction_mode != "ecnu-max-validated":
        case["demo_profile"] = "food-delivery"
    if llm and getattr(llm, "calls", None):
        adopted = extraction_mode == "ecnu-max-validated"
        llm.calls[-1].update(
            adopted_ids=["project", "case", "existing"] if adopted else [], fallback=not adopted
        )
    final_check = validate_contract(project, case, existing)
    if not final_check["valid"]:
        raise ValueError(f"Frozen contract validation failed: {final_check['errors']}")

    case_dir = out_dir / "cases" / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "project.json").write_bytes(canonical_json_bytes(project))
    (case_dir / "case.json").write_bytes(canonical_json_bytes(case))
    if existing is not None:
        (case_dir / "existing.json").write_bytes(canonical_json_bytes(existing))

    # Copy source spec files into out_dir/specs/ so workbench can always render original lines
    specs_out = out_dir / "specs"
    specs_out.mkdir(parents=True, exist_ok=True)
    for sf in spec_files:
        (specs_out / sf.name).write_text(sf.read_text(encoding="utf-8-sig"), encoding="utf-8")

    meta = {
        "extraction_mode": extraction_mode,
        "validation": final_check,
        "notes": validation_notes,
        "spec_files": [sf.name for sf in spec_files],
    }
    (out_dir / "extraction_meta.json").write_bytes(canonical_json_bytes(meta))
    return meta
