# 外卖点餐平台 · SR 系统细化规格说明（System Refinement Spec）

> 版本：`v1.0` ｜ 层级：`SR` ｜ 追溯上游：`RR_系统需求_spec.md` (`UC-ORDER-PAY`)

## 1. 内部模块职责细化（[SR-ARCH]）

| 内部模块 | 负责步骤 | 职责说明 |
|---|---|---|
| `AuthValidator` | S2 | 解析并校验 `authToken` 有效性及过期时间 |
| `OrderValidator & PricingEngine` | S2 | 校验请求字段、优惠券状态与满减门槛，按优先级计算实付金额 |
| `InventoryModule` | S3（`LOOP-LOCK-STOCK`） | 按商品列表顺序检查 `ON_SALE` 状态与库存余量并逐项加锁扣减 |
| `CouponModule & OrderDB` | S4, S7 | 核销优惠券、落库 `UNPAID` 订单，以及支付成功后更新订单为 `PAID` |
| `PaymentGatewayAdapter` | S5, S6 | 封装对外部 `WeChatPay` 的扣款请求与同步结果解析 |

---

## 2. 实体状态转换表（[SR-STATE-MACHINE]）

### 2.1 优惠券实体 `Coupon`（[SR-SM-COUPON]）
- 状态全集：`UNUSED`、`USED`、`EXPIRED`

| 当前状态 | 触发角色/模块 | 动作 | 目标状态 | 备注 |
|---|---|---|---|---|
| `UNUSED` | `CouponModule` (S4) | 核销优惠券 | `USED` | 仅 `UNUSED` 允许核销 |
| `UNUSED` | 系统定时任务 | 超过有效期 | `EXPIRED` | `EXPIRED` 不可核销 |
| `USED` | `OrderDB` (超时取消) | 订单取消返还 | `UNUSED` | 仅在订单未支付取消时返还 |

### 2.2 订单实体 `Order`（[SR-SM-ORDER]）
- 状态全集：`UNPAID`、`PAID`、`PAYMENT_SYNC_PENDING`、`CANCELLED`

| 当前状态 | 触发角色/模块 | 动作 | 目标状态 | 备注 |
|---|---|---|---|---|
| `(新建)` | `OrderDB` (S4) | 创建待支付订单 | `UNPAID` | 有效期 15 分钟 |
| `UNPAID` | `OrderDB` (S7) | 支付成功落账 | `PAID` | 依赖 `WeChatPay` 返回 `SUCCESS` |
| `UNPAID` | 异步对账补偿 | 外部已扣款但本地写 `PAID` 失败 | `PAYMENT_SYNC_PENDING` | 禁止重复扣款，需对账或人工核查 |
| `UNPAID` | 顾客 / 超时任务 | 取消未支付订单 | `CANCELLED` | 释放已锁库存并返还优惠券 |

### 2.3 商品实体 `MenuItem`（[SR-SM-ITEM]）
- 状态全集：`ON_SALE`、`OFF_SHELF`

| 当前状态 | 触发角色/模块 | 动作 | 目标状态 | 备注 |
|---|---|---|---|---|
| `ON_SALE` | `InventoryModule` (S3) | 锁定库存 | `ON_SALE` | 要求 `availableStock >= quantity` |
| `OFF_SHELF` | `InventoryModule` (S3) | 下单锁库存（非法） | `(拒绝)` | 已下架商品不可下单 |

---

## 3. 操作契约与效果顺序表（[SR-OP-EFFECTS]）

> 下表按主成功流执行先后顺序定义每步的前置准入条件与已提交副作用，是推导「失败现场」与恢复策略的核心依据。

| 顺序 | 步骤 | 操作 | 前置准入条件（Precondition） | 已提交效果（Effect） | 作用域 | 是否可本地回滚 |
|---:|---|---|---|---|---|---|
| 1 | `S2` | 凭证与下单资格校验 | `authToken` 有效；字段满足 `[RR-DATA-01..04]`；若传 `couponId` 则 `Coupon.status == UNUSED` | 无持久化副作用 | `local` | — |
| 2 | `S3` | 逐项校验上架并锁库存（`loop_sequential`） | 每项商品 `MenuItem.status == ON_SALE` 且 `availableStock >= quantity` | 锁定第 `i` 项商品的购买数量库存 | `local` | **是**（可释放已锁库存） |
| 3 | `S4` | 核销优惠券并创建订单 | `S3` 全部商品锁库存完成 | ① `Coupon.status -> USED`；② 插入 `Order(status=UNPAID)` | `local` | **是**（本地事务回滚并释放库存） |
| 4 | `S5/S6` | 调用外部微信支付扣款 | `Order.status == UNPAID` 且 `payableAmount > 0` | **外部微信支付完成实际资金扣款** | **`external`** | **否（资金已离账，不可本地事务回滚）** |
| 5 | `S7` | 更新订单状态为已支付 | `WeChatPay.payStatus == SUCCESS` | `Order.status -> PAID` 并写入 `transactionId` | `local` | **否**（因前序外部扣款已提交，严禁简单回滚后引导重付） |

---

## 4. 控制结构细化（[SR-CONTROL]）

- `[SR-CTRL-01]` `LOOP-LOCK-STOCK`（覆盖 `S3`）：类型 `loop`，项间依赖 `sequential`（强顺序且整单原子：只要购物车中第 `k` 件商品下架或库存不足，必须中止后续商品锁库存，并释放前 `1..k-1` 件已锁定的库存，提示具体缺货商品名称，返回购物车修改）。

---

## 5. 优惠叠加优先级决策表（[SR-DECISION-TABLE]）

挂载步骤：`S2`（`PricingEngine` 优惠计价）：

| 优先级 | 命中条件 | 计价动作 | 不满足时去向 |
|---:|---|---|---|
| 1 | 传入有效 `couponId`（`UNUSED`）且 `subtotalAmount >= 50` | 抵扣满减券 10 元（与会员红包互斥） | 顺延检查优先级 2 |
| 2 | 未用满减券，且顾客账户存在有效无门槛会员红包 | 抵扣无门槛会员红包 | 顺延至兜底 |
| 兜底 | 均不满足优惠条件 | 按商品原价汇总作为 `payableAmount` | — |
