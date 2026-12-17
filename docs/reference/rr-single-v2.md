# RR 单用例补全方案与接入契约 v2

## 要做的判断

在一张 SSD 内，寻找会让外部参与者看到不同结果、或改变业务状态的失败分支。上游负责读懂文档并提供有出处的正向证据。平台判定哪些条件能在当前步骤被违反，补全返回，挂载关注点，形成 G。先冻结 G，再独立对照原文异常 E。跨用例时序、跨层冲突、实现是否违背已写规则和测试 GT 均不参与本轮生成。

一个关注点表示在某条交互上要检查什么。原因说明具体如何触发。场景描述触发后系统怎样响应、业务状态怎样变化、用户怎样恢复。三者分别计数。候选仍需业务确认。

## 00 前置 Agent 交付

交付包的 references/ 下包含完整 JSON Schema 和 examples/。仓库位置为 src/scene_completion/workflow/rr_single/schemas/rr-single-v2.schema.json 和 examples/rr-single-v2/。同一项目中三份 JSON 的 version 均为 rr-single-v2。原有 v1 输入继续按其版本执行。

| 文件或字段 | 交付语义 | 缺证据时 |
|---|---|---|
| project.json | 一个 system，以及外部用户和外部系统。系统角色由 RR 边界决定 | 内部数据库、定时器及组件不得列为 Actor |
| cases/用例ID/case.json 的 steps | 请求、返回按 parent_id 配对。内部动作通过 request_id 和 field_ids 绑定原请求和被校验的字段 | 无法绑定时列待确认，保留原文位置 |
| data | 字段的 required、type、role、rules 和适用条件 guard_id | 未声明必填或类型则不检查对应项。纯文本约束需要先结构化 |
| preconditions | 当前操作要求的正向条件，含 step_id、subject、operator、value、source_ids，可选 entity、attribute、guard_id、scope | 未写限制就不推断禁止。语义不清可列 reviews |
| effects | 成功操作产生的业务变化、顺序、确认时机、可见性、可逆性、能否失败 | 只校验不写效果。可逆性与可失败性未知填 null |
| state_machines | 状态域、入口集合、迁移起止、执行者、条件、发生步骤和来源 | 不凭枚举补边。域不完整时不穷举非法状态 |
| controls、guards、decision_tables | 循环与分支限定事实的适用范围。决策表记录优先级和兜底 | 正常分支不自动生成异常。若有必要准入条件另作 preconditions |
| policies | 当前步骤、事件、可选主体及适用的统一处理，四项可分别填写 | 缺项使用标明来源的默认建议 |
| reviews | 给定引文、步骤、问题和候选解释。一次仅涉及一种前置条件或处理规则 | 无候选解释或原文未给出依据，就记录问题 |
| sources、specs | 引用 ID，原文文件、位置、引文。文字标行号，图表标页码、图号、区域和节点 | 无法读图须明示 |
| cases/用例ID/existing.json | 独立异常 E。使用与正向谓词相同的 subject、operator、value 标识违反了哪条约束 | 文件可省略。清单不完整标 complete=false |

原文统一处理与具体 E 分开。若引用公共规则，前置 Agent 需先确认它适用于当前用例，再绑定到字段、必要条件或处理策略。未结构化 context 只留待确认。客户无需重复运行文档抽取。

## 各关注点何时启用

以下 13 项为检查清单。**所有挂载和触发条件展开都由脚本完成，单项检测不调用模型。** 01 的语义复核只解决下表 A2 或 O1 等必要条件的适用性，05、07 另有独立的复核条件。

| 编号 | 前置 Agent 提供 | 脚本检测、位置和原因 | 额外语义复核 |
|---|---|---|---|
| A1 身份认证 | 认证角色字段和必填、有效性 | 校验失败返回，缺失或失效 | 无 |
| A2 角色权限 | 明确 permission 条款 | 对应请求的失败返回，认证不能自行推出授权 | 仅当 01 提供授权条件候选 |
| A3 外部服务可用性 | 独立外部服务、requires_result 或明确 timeout_seconds | 请求的预期应答位置标 ×，无应答。明示阈值才写秒数，超时归入本项 | 无 |
| A4 外部返回结果 | 实际返回字段的 failure_in、parse、必填或类型 | 已有返回交互，命中失败值或不满足解析契约 | 无 |
| D1 数据完整性 | required 或 present | 输入校验失败返回，必填字段缺失 | 无 |
| D2 数据类型 | type | 同上，已提供字段类型错误 | 无 |
| D3 数据格式 | matches | 同上，不符合指定格式 | 无 |
| D4 数据长度 | length 两端点 | 同上，小于下界或超过上界 | 无 |
| D5 数据大小 | size 及单位 | 同上，超过容量 | 无 |
| D6 数据范围 | between 或 gt、gte、lt、lte | 同上，对边界取反，保留开闭关系 | 无 |
| D7 数据合法性 | in、unique、eq、ne、组合表达式 | 同上，非法枚举、范围内重名、不可变字段变化、组合条件取反 | 无 |
| O1 操作前置条件 | 资源存在、归属、状态或业务限制 | 当前动作对应的失败返回。逐项分析入口与迁移，排除必然满足的条件 | 仅当 01 有带引文的歧义 |
| O2 操作执行失败 | 可观察的本地变更 | can_fail=true 明示，null 主动推导候选，false 禁用。挂到失败返回。已确认外部成功作为后续影响证据 | 检测无。处理范围可由 05 复核 |

D 类优先对准校验动作。没有独立校验时按原请求和反馈依据定位。仅在没有返回且未要求反馈的原始请求上保留请求定位。原文明确无需反馈时列待确认。一个校验动作的多个字段可共用一个返回和同类关注点。未选券不触发选券资格校验。已明确成功时才考虑支付之后的本地落账失败。

## 从 01 到 07

| 产物 | 主要字段及下游用途 |
|---|---|
| 01-facts.json | facts 绑定 request_id、step_id、field_id、正向 predicate、guard、source_ids。状态检查还保留 states_before、applied_transitions 与排除理由 |
| 02-anchors.json | anchors 按请求与失败位置配对。existing 复用、derived_return 补全、expected_return 表示未收到应答。不会读取 E |
| 03-concerns.json | 同一 anchor_id 与 key 共用一条关注点，保存全部 fact_ids。audit_matrix 列全部启用情况 |
| 04-causes.json | 每条原因保留直接 fact_ids、concern_id、条件、event、variant 和 phase_step_id |
| 05-paths.json | 每条原因一条处理，记录失败前的效果与影响级别。四项独立保留 value、origin、policy_id、source_ids |
| 06-generated.json | 同一挂载位置和影响级别内，规范化后的响应、流程、状态、恢复四项全部相同才合并。保留 cause_ids、concern_ids、path_ids、unresolved 及输入摘要 |
| 07-diff.json | 按具体原因对照。明确条件与四项处理齐备为已覆盖，部分条件、缺项或仅有统一处理为部分覆盖。完整清单未匹配为新增候选。歧义或清单不完整则待确认 |
| trace.json | 使用 record_type 与 record_id 联合寻址。input_refs 只连直接来源，另存 method、rule_id、model_call_id、reason 和 source_ids。模型调用记录在 run-meta.json |

循环按逐项证据和 sequential 区分首项与已有前序成功的中途失败。atomic 只约束结果，停止、继续或跳过需独立的 failure_policy。未知策略保留待确认。05 在每个处理字段优先使用主体专用条款，再使用同一步骤的统一条款，缺项采用默认建议。处理冲突不进入确定场景。已确认的外部效果不假定可回滚。对重复外部操作或逆操作，应在 policy 中标明 recovery_action 以便安全检查。

## ECNU-max 的职责

默认 rule-only。开启 ecnu-max 时仍然只提交有引文的歧义，每阶段批量一次，单进程模型并发为 1。只接收候选编号和原文连续摘录，核对来源、编号和原文片段。引文校验能检查出处，不能证明语义一定正确。不得把测试、SR、AR 或未冻结的 E 送入生成阶段。

- **01** 只提交 reviews 标注的必要条件问题、局部交互、关联动作、状态机、分支、引文和候选解释。未知则保留待确认，不产生无依据的限制。
- **05** 仅当触发原因匹配某条待复核处理时，提交具体失败条件、已发生的效果、影响级别和候选处理依据。模型只选有据可查的解释，不能自由填写策略。原文完全没有处理时直接走默认策略。
- **07** 仅对同一位置无法确定覆盖关系的既有异常，提交原因、预期处理、候选 E 和 E 引文。未确认时维持待确认，绝不修改 G。
- **00、02、03、04、06** 脚本零模型请求。调用失败、调用成功但证据不足、结果被采用分别审计。模型不能替需求方决定谁应撤回或如何补偿。

## 本地复现

在项目根目录运行。示例中的 run 不启用模型。可将输入和用例 ID 换成 blog 下的 BLOG-AUTO、BLOG-MANUAL 或 BLOG-UNKNOWN。

```sh
python tools/rr_single_pipeline.py run --input-dir examples/rr-single-v2/food --case UC-ORDER-PAY --out-dir OUTPUT/v2 --g-only
python tools/rr_single_pipeline.py diff --input-dir examples/rr-single-v2/food --case UC-ORDER-PAY --out-dir OUTPUT/v2
python tools/rr_single_pipeline.py publish --input-dir examples/rr-single-v2/food --case all --out-dir OUTPUT/v2 --data-dir OUTPUT/v2-workbench
```

同一项目的每个用例均已运行后再发布 all。已授权且环境配置妥当时才在 run 或 diff 加 --mode ecnu-max。修改 E 只需重跑 diff。处理合并采用规范化文本相等，未实现通用同义改写、任意状态机守卫求解或跨用例可达性分析。
