# 外卖点餐平台 · RR 系统需求规格说明（System Requirements Spec）

> 版本：`v1.0` ｜ 层级：`RR` ｜ 业务域：外卖点餐订单与支付

## 1. RR 系统边界与参与者定义（[RR-BOUNDARY]）

- **目标系统（system）**：`TakeawaySystem`（外卖点餐平台整体）。
- **外部人类参与者（external_actor）**：`Customer`（顾客），通过外卖 App 发起结算下单并查看最终支付结果。
- **外部系统参与者（external_service）**：`WeChatPay`（微信支付），独立于本平台，负责执行实际资金扣款并返回扣款结果。
- **内部组成（internal_component，非 RR 外部 Actor）**：`OrderDB`（订单数据库）、`InventoryModule`（库存模块）、`CouponModule`（优惠券模块）、`PricingEngine`（优惠计价模块）。

## 2. 用例目录

- `UC-ORDER-PAY`：购物车提交订单并支付

---

## 3. UC-ORDER-PAY 购物车提交订单并支付（[RR-UC-01]）

### 3.1 业务目标
顾客在购物车选定多件商品（例如“汉堡×1 + 可乐×1”）、填写收货地址并可选勾选满减优惠券后提交订单，通过微信支付完成扣款，获得已支付订单结果。

### 3.2 外部交互与正向输入约束（[RR-INPUT]）
- `[RR-AUTH-01]` 顾客发起提交订单请求时必须携带有效的登录态凭证 `authToken`（缺失或过期视为认证失败）。
- `[RR-DATA-01]` `addressId`（收货地址编号）：必填，字符串类型，不能为空。
- `[RR-DATA-02]` `items`（购物车商品列表）：必填，非空数组；每项包含 `itemId`（必填字符串）与 `quantity`（必填整数，范围 `1 <= quantity <= 99`）。
- `[RR-DATA-03]` `couponId`（满减优惠券编号）：可选字符串；若填写，则订单商品总价 `subtotalAmount` 必须满足满减门槛 `subtotalAmount >= 50`（单位：元）。
- `[RR-DATA-04]` `paymentMethod`（支付方式）：必填字符串，当前仅支持枚举 `{WECHAT_PAY}`。

### 3.3 主成功场景（[RR-FLOW]）
- `S1`（请求，`Customer -> TakeawaySystem`）：顾客提交购物车订单，携带 `authToken`、`addressId`、`items`（汉堡×1、可乐×1）、`couponId`（满50减10券）及 `paymentMethod=WECHAT_PAY`。
- `S2`（内部动作，`TakeawaySystem`）：系统校验登录凭证 `authToken`、收货地址与商品数量等输入字段，并校验所选优惠券状态为 `UNUSED` 且满足满减金额门槛，随后按优惠优先级计算应付金额。
- `S3`（内部动作，`TakeawaySystem`，循环控制 `LOOP-LOCK-STOCK`：按顺序逐项处理 `items`，整体原子）：系统依次校验每件商品处于 `ON_SALE` 上架状态且可用库存满足购买数量，并锁定该商品库存。
- `S4`（内部动作，`TakeawaySystem`）：系统在本地事务中核销优惠券（状态变更为 `USED`）并创建订单记录（初始状态 `UNPAID`）。
- `S5`（请求，`TakeawaySystem -> WeChatPay`）：系统向微信支付发起扣款请求，携带 `orderId` 与 `payableAmount`。
- `S6`（返回，`WeChatPay -> TakeawaySystem`）：微信支付返回 `orderId`、`transactionId` 与 `payStatus`（枚举 `{SUCCESS|FAILED}`，`FAILED` 时携带 `failReason`，如余额不足或风控拒绝）。
- `S7`（内部动作，`TakeawaySystem`）：系统将本地订单状态从 `UNPAID` 更新为 `PAID` 并记录支付流水号 `transactionId`。
- `S8`（返回，`TakeawaySystem -> Customer`）：系统向顾客返回下单支付成功结果，包含 `orderId`、`orderStatus=PAID` 及 `payableAmount`。

### 3.4 正向业务规则与统一处理约定（[RR-RULE]）
- `[RR-RULE-01]` 仅状态为 `UNUSED`（未使用）的优惠券允许在下单时核销；`USED` 或 `EXPIRED` 状态的优惠券不可使用。
- `[RR-RULE-02]` 仅状态为 `ON_SALE`（上架中）且可用库存 `availableStock >= quantity` 的商品允许锁定库存。
- `[RR-RULE-03]` 统一处理（前置输入与资格校验）：在 `S2` 校验不通过时，提示具体校验失败原因，不锁定库存、不创建订单，返回订单确认页供顾客修改。
- `[RR-RULE-04]` 统一处理（认证失败）：在 `S2` 登录凭证校验不通过时，提示登录状态失效，不执行下单，引导顾客重新登录。
- `[RR-RULE-05]` 微信支付调用存在网络超时风险（超时阈值 10 秒），需明确结果未知时的处理策略。
- `[RR-RULE-06]` 优惠叠加遵循单次下单最优优先级规则：优先匹配满足门槛的店铺满减券，其次匹配无门槛会员红包，均不满足则按原价结算。

### 3.5 原文已有异常分支（[RR-EXISTING]，仅用于 E 对照，严禁参与 G 生成）
- `[E1]`（对应 `S2`）：顾客未填写收货地址（`addressId` 为空）时，系统提示“请选择收货地址”，不锁库存不创建订单，返回订单确认页。
- `[E2]`（对应 `S2`）：请求未携带 `authToken` 时，系统提示“请先登录”，中止下单并引导顾客前往登录页。
- `[E3]`（对应 `S6`）：微信支付返回 `payStatus=FAILED`（如余额不足或支付被拒绝）时，系统提示支付失败原因，保留 `UNPAID` 待支付订单并允许顾客在 15 分钟内重试支付。
