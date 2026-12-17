---
name: rr-exception-completion
description: 将 RR 需求、用例和图表整理为 rr-single-v2 单用例输入，供规则脚本补全异常返回、关注点和场景。适用于客户前置抽取与工作台接入。
---

# 交付 RR 单用例输入

首次接入先读交付包 references/rr-single-v2.schema.json 和 references/examples/blog。源码仓库对应 src/scene_completion/workflow/rr_single/schemas/rr-single-v2.schema.json 和 examples/rr-single-v2/blog。复杂循环和外部服务参照 food，检查口径见 references/rr-single-v2.md 或仓库 docs/reference/rr-single-v2.md。历史 v1 输入可原样运行。

## 只读取一次

- 优先复用上游的系统边界、用例、SSD 和交互四元组。输入只有散乱需求点或界面时，按外部发起者、业务目标和可观察结果归组，每个独立目标一条用例、一张有序 SSD。保留原编号。
- 检查 Word 正文、表格、图形与嵌入图，Markdown 正文、Mermaid、表格和引用图片。核实箭头、条件、执行者与方向。不可读的节点、缺失边界、无法确定的交互方向单列在交付说明，禁止臆造。
- 仅用本项目 RR 与 SSD。SR、AR、测试和其他用例中的实现不能填补当前 RR 条件。拆分正向规定、统一处理和已经写出的具体异常分支。保存原文引用，以便脚本按 ID 获取证据。
- 使用 UTF-8。每个来源包含 id、document、layer、location 和可核对的 quote。文本提供从 1 起算的 line_start、line_end。图像提供页码、图号和区域。将可展示的摘录保存到 specs/*.md，保留原始位置。项目、用例与 E 的来源 ID 避免重复。

## 交付目录

1. project.json 含 version=rr-single-v2、kind=project、project_id、name、participants、sources。恰好一个 system。Actor 仅包含 external_actor、external_service。按产品边界识别数据库和模型，内部模块不列入参与者。
2. cases/<case_id>/case.json 含同版本、kind=case、project_id、case_id、name、sources、steps。interaction 提供 sender、receiver、operation、data，direction 为 request 或 return。请求 parent_id 为空值，返回指向原请求。内部校验用 action，executor 为当前系统，request_id 指向原请求，field_ids 仅列实际校验的字段。缺失异常返回由脚本补。禁止把“没收到消息”填成真实返回。
3. 如需对照，在 cases/<case_id>/existing.json 隔离具体异常 E，kind=existing。按触发位置标 step_id，记录 condition、expected、source_ids。subject、operator、value 对齐所违反的正向条件，另写原文明确的 handling。仅覆盖一部分标 coverage=subset。摘录不全用 complete=false。没有可靠清单可直接省略文件。

## 语义只整理一次

- 在 data 中写明有依据的 required、type、rules。把枚举、唯一和组合约束都放在字段上。认证标 role=authentication，明确授权才写 permission。外部服务请求显式依赖应答时标 requires_result，明示秒数才填 timeout_seconds。返回字段的失败值用 failure_in，解析要求用 type、required 或 parse。
- 在 preconditions 记录当前操作必须满足的正向条件。仅有状态枚举不能推导哪些操作被禁止。state_machines 保留 states、entry_states、transitions 和 domain_complete。迁移写明 from、to、action、step_id、executor、source_ids，执行主体不明时不要替系统做决定。
- 在 effects 按发生顺序写明业务变更、local 或 external、完成时机和 observable。未声明可失败性、可逆性时 can_fail、reversible 用 null。只有校验的步骤可以没有效果。发出请求不能证明对方执行成功。
- 条件用 guards 绑定到对应 precondition、字段或 effect。例如选券才核销，支付成功才落账。controls 保留 loop、alt、opt 等范围。逐项条件用 scope=loop_item，逐项效果用 item_scoped=true。执行顺序、失败策略和整批原子性分别取证。决策表保留正常优先级及兜底。
- 通用或本用例统一处理用 policies，挂在适用步骤与事件，只填原文明确的 response、flow、state、recovery。不要造出默认策略。仅对有引文但适用性不清的必要条件或处理填写 reviews，列出问题与有据可查的结构化 alternatives。无从判断时单列待确认。
- 不生成关注点、原因、异常分支和场景。直接交付冻结输入及未决问题。若仓库可用，运行 python tools/rr_single_pipeline.py validate --input-dir INPUT --case CASE_ID。上游工作到此完成。

## 客户试跑

用户要求试跑时，继续执行交付包内的《客户试跑提示词.md》，仓库对应 docs/reference/rr-agent-pilot.md。交付包以 RULE_ONLY 文件标识。包内已附同版脚本，直接从包根目录运行。首次运行先生成 G，run --g-only 内置正向校验，无需提前读取 E。禁止用外卖演示抽取器处理客户项目。

## 完整仓库复核

仅当用户要求运行补全时按参考方案执行 run。默认 rule-only，获准语义复核时用 ecnu-max。先生成并冻结 G，再单独运行 diff。多个用例独立运行，用 publish --case all 一次发布同一项目。不要把密钥、账本或原始运行目录放入交付包。
