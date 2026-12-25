# 前置映射要点

## 共享表

- 用例清单包括尚未完成抽取的用例，顺序取业务目录。项目原文已经写明认证失败才设 auth_exception_present 为真。正向“验证身份”本身不成立。
- 参与者区分 human、system、external、llm。唯一 system 是被测系统。角色不明确时使用有依据的人类参与者分类，不补造允许或拒绝。无权限证据可省略 permissions。
- 实体需要属性类型和用户隔离标志。沿 E-R 图和明确归属规则判断 isolated。true 表示用户隔离，false 表示明确共享。仅 internal、无开发者实体或证据不足时用 "unknown"，记录缺口。只有 R.R_detail、U、D、Bind 产生非阻塞的水平越权缺口。只保留确定的紧密业务关系，父指向子用 contains，发起端指向被绑定端用 binds。模块包含、调用、需求归属等结构边不能直接复制为业务关系。
- interfaces 只收人类在 RR 层填写或选择的业务字段约束，例如 body.captcha、path.productId。纯认证凭据头（如 header.Authorization、Token）归身份认证关注点处理。自动幂等键、系统版本号也不写入 request_fields 或 input_fields。忽略 min_length=0，保留有效上限。min_length=0 或 max_bytes=0 均不足以单独构成约束。未知字段约束省略。无接口定义不填 interface_id。仅在实体属性具有明确输入限制时写 field_constraints，持久化必有不等于用户必填。
- constraints 只收原文明示的业务约束。填写唯一 ID、scope、type、operations、targets、exception，可附正向 source 及明确的 response。相同文案不能替代不同业务规则 ID。

## 业务规则转换

同一商家下商品名不能重复，作用于创建和修改。

```json
{"id":"merchant_name","scope":"single_entity","type":"unique","operations":["C","U"],"targets":["Product.name"],"exception":"同一商家下已存在同名商品"}
```

当流量位已被其他广告策略占用时，阻止提交并弹窗。互斥来自业务原文，不从绑定边推断。

```json
{"id":"exclusive_ad","scope":"inter_entity","type":"mutex","operations":["Bind"],"targets":["Ad"],"related_entities":["Slot"],"exception":"流量位已被其他广告策略绑定","response":"阻止提交并弹窗提示"}
```

仅当所属库已启用才允许创建策略。只将 Policy 写进创建请求，Memory 保留在规则上下文。

```json
{"id":"library_enabled","scope":"inter_entity","type":"related_attribute","operations":["C"],"targets":["Policy"],"related_entities":["Memory"],"exception":"所属记忆库未启用"}
```

## 单用例

- 保留主成功路径，按 Order 还原先后，响应 reply_to 回指唯一反向请求。内部动作不写成 RR 边界交互。外部系统或 LLM 请求保留预期返回。
- 每条人类请求按本次 SSD 数据填写去重的 input_fields，如 `["path.productId", "body.name"]`。与接口表按完整路径匹配，允许存在未定义约束的字段。同一接口可对应不同字段子集。缺省沿用全部接口业务约束，显式 [] 跳过接口。若没有命中，算法继续查询实际操作目标的输入约束，最后采用通用提示。系统外调和响应均省略该字段。
- operations 是操作与目标的原始配对。列表和详情分别为 R.R_list、R.R_detail。U 明确有属性时写 Entity.attribute。纯接口字段不能强制变成实体属性。Bind 仅一对已明确的端点，不自动组合多个目标。
- SR 仅提取 validation、authentication、database。每个事件关联本用例人类请求 request_id，after_step_id 在请求与成功返回之间，缺省为请求。相同数据库操作只记一次。无 SR 省略 sr_events，不推测内部动作。
- 遇到联合操作、多组绑定、无法确认归属或无依据的新规则，先记入映射报告，保留未交付状态。不要为通过校验引入虚假实体、接口或 SR 事件。
