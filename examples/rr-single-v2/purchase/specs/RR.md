# Mini 商城系统需求规格说明 · 用户购买商品

本文件为 RR 演示用合成数据。顾客是外部人类 Actor，MiniMallPlatform 是被测商城，外部 LLM、外部商品数据库和第三方支付系统均独立于商城。LLM 只解析意图，商城根据商品数据库的单价和库存生成报价。

## UC-006 用户购买商品
- 目标为顾客确认商品和报价后完成支付并获得购买结果。
- 接口：API-RR-06-01 POST /v1/purchases/intent；source_layer=RR
- 接口：API-RR-06-02 POST /v1/purchases/intent/parse；source_layer=RR
- 接口：API-RR-06-05 GET /v1/products/lookup；source_layer=RR
- 接口：API-RR-06-03 POST /v1/purchases/confirm；source_layer=RR
- 接口：API-RR-06-04 POST /v1/payments；source_layer=RR

### 请求参数
- body.intent（必填；类型: string；长度 1-200）
- body.quoteId（必填；类型: string）
- body.quantity（必填；类型: integer；quantity >= 1；不得超过可用库存）
- body.addressId（必填；类型: string）
- body.paymentMethod（必填；类型: string；枚举 {CARD|WALLET}）

### 主成功场景
S1. （API-RR-06-01）顾客向 MiniMallPlatform 提交购买需求，body.intent 为“我想买两件蓝色 M 码的 T 恤”。
S2. （API-RR-06-02）MiniMallPlatform 向外部 LLM 发送购买需求文本和目标 JSON 格式，请求解析购买意图。
S3. （API-RR-06-02）外部 LLM 向 MiniMallPlatform 返回 JSON，必填字段为商品名称、颜色、尺码、数量。商品名称、颜色、尺码为字符串，数量为整数。本例为 T 恤、蓝色、M、2。
S4. （API-RR-06-05）MiniMallPlatform 向外部商品数据库查询符合商品名称、颜色、尺码的商品及可用库存。
S5. （API-RR-06-05）外部商品数据库向 MiniMallPlatform 返回商品名称、颜色、尺码、SKU、单价和可用库存。本例单价 99 元，库存 8 件。
S6. （API-RR-06-01）MiniMallPlatform 向顾客展示订单摘要，包含报价编号、商品名称、颜色、尺码、SKU、数量、单价及应付金额。本例共 2 件，应付 198 元。
S7. （API-RR-06-03）顾客向 MiniMallPlatform 确认购买，提交报价编号、购买数量、地址编号和支付方式。商城校验后按确认的报价创建待支付订单。
S8. （API-RR-06-04）MiniMallPlatform 向第三方支付系统提交订单编号、应付金额和支付方式，发起支付。
S9. （API-RR-06-04）第三方支付系统向 MiniMallPlatform 返回订单编号、支付流水号和支付状态。支付状态 SUCCESS 表示成功，FAILED 表示失败，失败原因可为余额不足或支付被拒绝。
S10. （API-RR-06-03）MiniMallPlatform 向顾客返回购买结果，包含订单编号、订单状态和支付结果。

### 业务规则
- 数据库必须可用
- 统一处理（输入校验）[API-RR-06-01]：提示购买需求校验失败及具体原因；不执行商品查询；返回需求输入步骤
- 统一处理（输入校验）[API-RR-06-03]：提示订单校验失败及具体原因；不创建订单；返回订单确认步骤
- 统一处理（字段约束）[API-RR-06-03]：提示订单校验失败及具体原因；不创建订单；返回订单确认步骤
- 统一处理（LLM 响应解析）：提示解析失败；停止本次查询；返回需求输入步骤，请顾客重新描述
- 统一处理（支付结果）：提示支付失败；保留待支付订单；允许顾客重试支付
