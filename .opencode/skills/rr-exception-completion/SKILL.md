---
name: rr-exception-completion
description: Normalize RR use cases, requirement fragments and diagrams into rr-single-v1 and run the single-use-case rule pipeline before optional E comparison.
---

# RR 系统级异常场景补全（OpenCode 接管 Skill）

## 上游输入约定

先检查是否已有同学交付的 UC、SSD、交互四元组或标准 JSON。保留其 ID、步骤顺序和原文定位，复用已核验结果，只补缺失证据。每份材料读一次，按项目共用边界和规则。默认串行，客户确认后最多 3 并发。

### 1. 从需求材料整理用例

- 阅读 RR 正文、附表、原型、状态机图和背景材料。SR、AR 只补充可关联到当前 RR 的依据。冲突以 RR 为准。全程隔离测试用例和 GT。
- 已有用例按原编号接入。只有需求点、界面或截图时，先按外部发起者、业务目标和可观察结果归组。一个独立目标对应一个 UC、一张有序 SSD。把分散描述的同一操作归到同一 UC。不要按接口数、字段数或截图数拆用例。
- 缺少可证实的边界、交互方向、关键步骤顺序时，在单独的交付说明中列未决项和出处。不要编造顾客、定时器、请求、返回、角色权限或超时值。不要用内部任务单独构造对外消息。
- Word 检查正文、表格、嵌入图片和图形。Markdown 检查正文、表格、内嵌图、相对路径引用的图片及 Mermaid 等图源。先读可用文本和图源，再看图片。OCR 只能辅助识字，逐条核对箭头方向、起止节点、动作和条件。看不到图片或无法判定的边列为未决，不能按状态枚举补齐迁移。
- 在 sources 中保留 id、document、layer、location，可加 quote。Word 用章节、页码、图号和图中节点定位，Markdown 用行号、图路径和图中节点定位。需要工作台逐行展示时，将可核验摘录另存到 specs/*.md，保留原文件名和位置映射。

### 2. 输出冻结输入

按仓库 src/scene_completion/workflow/rr_single/schemas/rr-single-v1.schema.json 写入以下文件。可选证据有依据才提供。不能把内部组件当作 RR Actor。

- project.json 声明恰好一个 system。Actor 仅为 external_actor 和 external_service。内部实现可省略，也可用 internal_component 留作依据，但不能充当交互发送方或接收方。数据库、消息队列或模型是否外部以 RR 边界为准。
- cases/<case_id>/case.json 只写正向用例。steps 按主成功流顺序排列。interaction 保留 sender、receiver、data、operation，请求和返回用 direction 和 parent_id 配对。action 保留内部校验等动作，用 request_id 指向原请求，已知校验字段用 field_ids。异常返回由平台补全，禁止上游生成 A、关注点或 G。
- 有依据的字段类型、必填、枚举、范围放到 data，返回码及格式放在返回字段约束上。外部服务的明确超时阈值换算为秒写到请求 timeout_seconds。认证字段标注 role=authentication。缺少授权依据时禁止推断权限规则。
- state_machines 按实体记录 states 和 transitions。每条迁移写 from、action、to、source_ids，可关联 step_id。迁移的执行者不自动成为外部 Actor。只有状态列表时 transitions 写空数组。只记录能核实且适用于本用例的正向迁移。迁移条件有原文时另附约束及来源，不能假设未列出的迁移都禁止。
- operation_effects 按 step_id 记录 operation、preconditions 和 effects。原文明确的状态或准入条件可结构化为 op_state 或 op_precondition。前置条件识别和异常展开由平台负责，无法结构化的原文保留在 context。只有校验时 effects 为空。效果按实际执行顺序记录 order、target、description、scope、reversible、source_ids，若明确可失败或不可失败则填 can_fail。发出外部请求不等于外部已成功执行。
- controls 记录 loop、alt、opt、async、scheduled、sequence 的作用步骤 step_ids。loop 的 item_dependency 取 sequential、independent 或 unknown。atomic 仅在明确时填写。在 description 和原文证据中分别写清失败后是继续还是停止，以及已完成项的保留、回滚或补偿。顺序执行不等于失败即停，整体原子也不能单独推出恢复方式。
- decision_tables 只在明确存在优先级与兜底分支时填写。保留 priority_chain 和 fallback。未命中优惠而按原价结算属于正常分支。
- context 存放当前用例未被上述结构表达的规则或通用处理约定，注明适用 step_id 和 source_ids。公共规则放入 project.shared_context，仅由适用的用例通过 shared_context_ids 引用。不能将具体已有异常改写成通用约定混入 G。
- cases/<case_id>/existing.json 只放独立的原文异常 E，冻结 G 后再对照。禁止复制到正向输入。另列需要人工确认的项目，不向标准 JSON 塞入未定义字段。

例如确认订单支付成功落账的图中迁移，可以在 case.json 的 state_machines 数组放入如下对象。S7 和 FIG1 应替换为真实步骤及图文来源 ID。

```json
{
  "entity": "Order",
  "states": ["UNPAID", "PAID"],
  "transitions": [
    {"from": "UNPAID", "action": "支付成功落账", "to": "PAID", "step_id": "S7", "source_ids": ["FIG1"]}
  ],
  "source_ids": ["FIG1"]
}
```

### 3. 平台职责与能力边界

默认 rule-only。01 识别当前操作准入条件、字段、参与者和效果事实。02 配对请求并补全挂载位置。03 将 Actor、Data、Operation 关注点挂到交互。04 展开具体失败条件。05 检查失败时已产生的影响，区分原文处理、建议和待确认。06 同一挂载点、影响级别、响应、流程、业务状态、恢复方式均一致才归并。07 单独做 E 对照。

当前脚本可校验状态迁移，但只利用状态集合辅助准入判断。决策表只存为事实。顺序循环区分首项和中途失败，尚不能通用执行所有停止或补偿语义。输出交付说明时指出这些限制。未匹配的文本留待确认。经授权可在 01、05、07 选择模型补充，无须为结构化字段重复调用模型。

## 标准执行步骤

先准备正向输入，验证并生成 G。下列示例以 UC-DEMO 为例，替换输入目录和用例 ID 后执行。validate 会同时校验已存在的 E，若 E 尚在整理，使用 run --g-only 自带的正向校验。

```sh
python tools/rr_single_pipeline.py validate --input-dir INPUT --case UC-DEMO
python tools/rr_single_pipeline.py run --input-dir INPUT --case UC-DEMO --out-dir OUTPUT/run --mode rule-only --g-only
```

如需对照，在 G 冻结后交付或更新 existing.json，单独执行 diff。无 E 时跳过此命令。

```sh
python tools/rr_single_pipeline.py diff --input-dir INPUT --case UC-DEMO --out-dir OUTPUT/run --mode rule-only
```

本地发布和查看时执行以下命令。

```sh
python tools/rr_single_pipeline.py publish --input-dir INPUT --case UC-DEMO --out-dir OUTPUT/run --data-dir OUTPUT/workbench --name "RR 单用例验证"
python serve.py --port 8769 --data-dir OUTPUT/workbench
```

extract-from-spec 仅供仓库外卖演示 UC-ORDER-PAY 使用。客户项目不得走该入口或使用 demo_profile。

## 质量红线检查

- 未经用户明确授权不要调用付费模型；严禁将 `.env`、密钥、账本或 `OUTPUT/` 提交到 Git。
- 当 `failure_impact_level == "external_irreversible"`（如微信支付已扣款后本地更新状态失败），严禁生成“回滚扣款”或“引导重新支付”的处理建议。
- `01–06` 生成过程严禁读取 `existing.json`；替换 `existing.json` 后重跑 `diff`，`06-generated.json` 的 SHA-256 必须保持完全不变。
