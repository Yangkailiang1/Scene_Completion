# 外卖点餐平台 · AR 架构与接口规格说明（Architecture & Interface Spec）

> 版本：`v1.0` ｜ 层级：`AR` ｜ 追溯上游：`SR_系统细化_spec.md`、`RR_系统需求_spec.md`

## 1. 对外接口契约：`POST /v1/orders/checkout`（[AR-API-01]，对应 `S1` / `S8`）

### 1.1 请求头与请求体
- Header：`Authorization: Bearer <authToken>`（必填，JWT 令牌，有效期 2 小时，对应 `[RR-AUTH-01]`）
- Body（JSON）：
```json
{
  "addressId": "ADDR-9001",
  "items": [
    { "itemId": "SKU-BURGER-01", "quantity": 1 },
    { "itemId": "SKU-COLA-01", "quantity": 1 }
  ],
  "couponId": "CPN-50-10-001",
  "paymentMethod": "WECHAT_PAY"
}
```

### 1.2 字段校验规则（与 `[RR-DATA-01..04]` 一一对应）
- `addressId`：`string`，必填，非空字符串（长度 `1..64`）。
- `items`：`array`，必填，最小长度 `1`；子项 `itemId` 必填字符串，`quantity` 必填整数且 `1 <= quantity <= 99`。
- `couponId`：`string`，可选；存在时需校验对应记录 `status == UNUSED` 且 `subtotalAmount >= 50.00`。
- `paymentMethod`：`string`，必填，枚举 `{WECHAT_PAY}`。

### 1.3 成功响应（`200 OK`）
```json
{
  "orderId": "ORD-20261217-0001",
  "orderStatus": "PAID",
  "payableAmount": 48.00,
  "transactionId": "WX-TX-88990011"
}
```

---

## 2. 外部第三方支付接口：`POST /wxpay/v3/transactions`（[AR-API-02]，对应 `S5` / `S6`）

- **调用方**：`TakeawaySystem` → **接收方**：`WeChatPay`（外部服务）
- **超时约定**：连接超时 3 秒，读取超时 **10 秒**（对应 `[RR-RULE-05]`）。
- **请求字段**：`orderId`（必填字符串）、`payableAmount`（必填数值，`> 0`）、`paymentMethod`（`WECHAT_PAY`）。
- **响应契约**：
  - `orderId`（必填字符串）
  - `transactionId`（成功时必填字符串）
  - `payStatus`（必填枚举：`SUCCESS` | `FAILED`）
  - `failReason`（`FAILED` 时返回，如 `INSUFFICIENT_BALANCE`、`RISK_REJECTED`）

---

## 3. 存储表与本地事务边界（[AR-DB-01]）

| 数据表 | 所属内部模块 | 写入步骤 | 事务边界说明 |
|---|---|---|---|
| `t_inventory_lock` | `InventoryModule` | S3（逐项锁库存） | 逐项执行；中途某项失败时由应用层统一释放前序 `lock_id` |
| `t_coupon` / `t_order` | `CouponModule` & `OrderDB` | S4（核销券 + 建 `UNPAID` 单） | 同库 ACID 本地事务；任一写失败则整体回滚并触发释放库存 |
| `t_order` | `OrderDB` | S7（更新 `PAID` + `transaction_id`） | **位于外部 `WeChatPay` 扣款成功之后**：若此处 DB 写入失败，微信资金已扣款，不可回滚外部资金，必须写入对账补偿表 `t_pay_reconcile_task` 并标记订单 `PAYMENT_SYNC_PENDING` |
