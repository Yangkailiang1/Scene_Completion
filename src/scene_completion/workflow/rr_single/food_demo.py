"""Example policies used only with the explicitly marked food delivery fixture."""

from typing import Any


def _field(value: str, origin: str, source_ids: list[str], policy_id: str | None) -> dict[str, Any]:
    return {
        "value": value,
        "origin": origin,
        "source_ids": source_ids if origin != "default_policy" else [],
        "policy_id": policy_id if origin == "default_policy" else None,
    }


def demo_path(
    case: dict[str, Any],
    cause: dict[str, Any],
    committed: list[dict[str, Any]],
    impact: str,
) -> dict[str, Any]:
    ckey = cause["concern_key"]

    # Algorithmically grounded default policies based strictly on failure_impact_level
    if impact == "external_irreversible":
        return {
            "response": _field(
                "提示支付结果同步中/系统处理异常，切勿重复支付",
                "default_policy",
                [],
                "rr-policy-external-irreversible-v1",
            ),
            "flow": _field(
                "中止正常成功返回，转入异步对账补偿任务",
                "default_policy",
                [],
                "rr-policy-external-irreversible-v1",
            ),
            "state": _field(
                "外部微信支付已扣款（不可回滚），本地订单标记为 PAYMENT_SYNC_PENDING",
                "default_policy",
                [],
                "rr-policy-external-irreversible-v1",
            ),
            "recovery": _field(
                "禁止重复扣款；通过异步对账补偿或人工介入核对流水号并补更新为 PAID",
                "default_policy",
                [],
                "rr-policy-external-irreversible-v1",
            ),
            "status": "ready",
        }

    if ckey == "operation.exec.batch_item_failure":
        loop_ctrl = next(
            (
                c
                for c in case.get("controls", [])
                if c["kind"] == "loop" and cause["phase_step_id"] in c["step_ids"]
            ),
            None,
        )
        atomic = loop_ctrl.get("atomic", True) if loop_ctrl else True
        if cause.get("variant") == "loop_first_item":
            state_txt = "尚无已锁库存，不创建订单"
        elif atomic:
            state_txt = "释放前序已锁定商品库存，整单不核销优惠券、不创建订单"
        else:
            state_txt = "前序已成功项状态待确认，后续项不再执行"
        return {
            "response": _field(
                "提示具体缺货或已下架商品名称", "default_policy", [], "rr-policy-loop-sequential-v1"
            ),
            "flow": _field(
                "中止后续商品锁库存，返回购物车页面",
                "default_policy",
                [],
                "rr-policy-loop-sequential-v1",
            ),
            "state": _field(state_txt, "default_policy", [], "rr-policy-loop-sequential-v1"),
            "recovery": _field(
                "顾客调整购物车商品后重新提交订单",
                "default_policy",
                [],
                "rr-policy-loop-sequential-v1",
            ),
            "status": "ready",
        }

    if impact == "local_rollbackable":
        return {
            "response": _field(
                "提示系统下单繁忙/内部处理失败", "default_policy", [], "rr-policy-local-rollback-v1"
            ),
            "flow": _field(
                "中止下单流程，不发起外部微信支付",
                "default_policy",
                [],
                "rr-policy-local-rollback-v1",
            ),
            "state": _field(
                "本地事务回滚并释放已锁定库存，优惠券保持 UNUSED",
                "default_policy",
                [],
                "rr-policy-local-rollback-v1",
            ),
            "recovery": _field(
                "顾客可直接重试提交订单", "default_policy", [], "rr-policy-local-rollback-v1"
            ),
            "status": "ready",
        }

    if ckey == "actor.service.reject":
        return {
            "response": _field(
                "提示微信支付失败及具体失败原因",
                "default_policy",
                [],
                "rr-policy-external-payment-reject-v1",
            ),
            "flow": _field(
                "停止进入已支付流程，停留在待支付订单页",
                "default_policy",
                [],
                "rr-policy-external-payment-reject-v1",
            ),
            "state": _field(
                "订单保持 UNPAID 状态，已锁库存与已核销优惠券随待支付单保留（待确认超时释放规则）",
                "default_policy",
                [],
                "rr-policy-external-payment-reject-v1",
            ),
            "recovery": _field(
                "顾客可在有效期内重新发起支付或取消订单",
                "default_policy",
                [],
                "rr-policy-external-payment-reject-v1",
            ),
            "status": "ready",
        }

    if ckey == "actor.service.timeout":
        return {
            "response": _field(
                "提示微信支付响应超时，正在确认支付结果",
                "default_policy",
                [],
                "rr-policy-external-timeout-v1",
            ),
            "flow": _field(
                "停止即时返回成功，等待异步查单/回调确认结果",
                "default_policy",
                [],
                "rr-policy-external-timeout-v1",
            ),
            "state": _field(
                "订单暂保持 UNPAID（支付结果未知），不立即重复发起扣款",
                "default_policy",
                [],
                "rr-policy-external-timeout-v1",
            ),
            "recovery": _field(
                "系统异步查询微信支付结果；确认未扣款后再允许顾客重试支付",
                "default_policy",
                [],
                "rr-policy-external-timeout-v1",
            ),
            "status": "ready",
        }

    return {
        "response": _field("提示请求处理失败", "default_policy", [], "rr-policy-generic-v1"),
        "flow": _field("中止当前业务操作", "default_policy", [], "rr-policy-generic-v1"),
        "state": _field("保持系统原有业务状态不变", "default_policy", [], "rr-policy-generic-v1"),
        "recovery": _field("修正条件后重试", "default_policy", [], "rr-policy-generic-v1"),
        "status": "ready",
    }
