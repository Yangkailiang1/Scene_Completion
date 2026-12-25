# RR 异常场景补全开发规格 v1.0

2026-12-23　｜　Scene_completion_v2　｜　已交付核心算法、商城映射工具、内网 Agent Skill 及测试，见 [运行说明](README.md)

**输入一份项目的正向需求模型，输出每个用例可追溯到 SSD 交互位置的候选异常场景。** 例如，开发者创建记忆策略时只操作 `Policy`。算法沿 E-R 图发现两个祖先对象，再从业务约束表找到“所属记忆库必须启用”。这三条异常都挂在创建策略的交互上。

[项目结构与流程](#structure) · [脚本划分与排查](#scripts) · [输入格式与客户侧映射](#input) · [各步字段字典](contracts/README.md) · [最终输出 Schema](contracts/07_scenarios.schema.json) · [附录 A · 机器可读输入规范](#schema)

## 1. 边界与交付

| 责任方 | 交付或执行内容 |
|---|---|
| 客户内网 Agent | 读取客户已有的模型与抽取结果，统一术语和 ID，判断 E-R 关系是否紧密并将紧密关系映射为 `contains / binds`，将业务约束转换为可挂载规则。按“1 份 `project.json` + 分用例 `cases/<case_id>.json`”生成符合 v1.0 的输入包，修复校验失败的映射。源文件格式不影响本项目 |
| 本项目 | 校验项目共享表与各用例文件结构和引用，遍历 SSD，按 `contains / binds` 等预定义模板识别关注点，挂载、合并，构造 RR 层异常场景。全流程本地执行 |
| 下游评估 | 先锁定 G，再由内网 Agent 独立抽取 E 与 RR 级系统测试 GT，只按 G 异常场景对齐。关注点仅用于生成与排查，不参与三方匹配或计分。离线模块执行[三方评审和场景指标](docs/evaluation-spec.md)。生成阶段不读取评估集 |

首版支持一次交互中的多个独立操作目标，以及一次明确的双端绑定。**不推导联合操作的顺序、产出依赖、事务或补偿**。不传 `depends_on`，不将同时出现的目标自动配对。若同一步有多个可能的绑定组合，需要前置侧按原文中的独立交互消歧，不能从原文确定时记录映射缺口。

<a id="structure"></a>

## 2. 对照参考图划分执行脚本

**沿左侧步骤从上到下执行，沿同一列追踪一条关注点的处理过程。** 例如排查“绑定了广告策略却提示联运策略不存在”，先查哪一步首次出现了联运策略，再检查该步使用的关系和模板。

| 参考图中的位置 | 在项目中表示什么 | 绑定广告策略的例子 |
|---|---|---|
| 左侧每一行 | 执行步骤，决定运行哪个脚本 | 启用条件、候选关注点、交互挂载分别运行 |
| 上方分组及各列 | 分析哪一类交互、沿哪条关注点路径处理 | 跨用例 · 关联依赖 → 实体间约束异常 → E-R 模板 |
| 关注点下的规则与模板 | 用什么依据识别哪种具体异常 | `binds` → 被绑定对象不存在 |
| 某次命中的结果 | 针对当前交互填入实际对象 | 目标广告策略不存在 |

```mermaid
flowchart TB
  P[前置抽取 · 客户侧 Agent] --> S1[01 关联 SSD]
  S1 --> S2[02 输入 · 按关注点取数]
  S2 --> S3[03 启用条件]
  S3 --> S4[04 候选关注点]
  S4 --> S5[05 交互挂载]
  S5 --> S6[06 后续处理推导]
  S6 --> S7[07 场景生成]
  G[关注点目录与适用范围] -.-> S2
  G -.-> S3
  T[异常识别模板] -.-> S4
  R[后续处理模板] -.-> S6
```

<a id="scripts"></a>

### 2.1 一步一个可单独执行的脚本

前置抽取由客户侧 Agent 交付第 3 章的项目包。本项目从“关联 SSD”开始。每步独立交付本步产物，并更新续跑清单。产物格式按[字段字典](contracts/README.md)及相应 Schema 验收。01–06 按 JSONL 逐行校验，07 按 JSON 整体验收。

| 图中步骤 | 执行脚本 | 读入与本步职责 | 可检查的产物 |
|---|---|---|---|
| 01 关联 SSD | `01_link_ssd/run.py` | 校验项目包，按用例遍历主成功路径，保留操作与目标原配对。关联请求、预期响应、可选 SR 事件，标记全局首个人类请求 | [`01_interactions.jsonl`](contracts/01_interactions.schema.json)，每行一个交互及其关联 ID |
| 02 输入 | `02_collect_inputs/run.py` | 根据交互方向及所属列，取出第 2.2 节指定的表项。保留来源 ID 和缺失项 | [`02_inputs.jsonl`](contracts/02_inputs.schema.json)，每行一个交互在一条分析路径上的输入 |
| 03 启用条件 | `03_check_applicability/run.py` | 根据操作、对象、角色、接口和关系等事实，逐条判断路径是否适用，记录依据和跳过原因 | [`03_decisions.jsonl`](contracts/03_decisions.schema.json)，包含启用、跳过及命中的来源 |
| 04 候选关注点 | `04_build_candidates/run.py` | 对已启用项应用异常识别模板或取原文约束的异常描述。聚合输入原因，合并同一次重复命中，保留来源 | [`04_candidates.jsonl`](contracts/04_candidates.schema.json)，含关注点、模板、规则、具体对象和异常假设 |
| 05 交互挂载 | `05_attach/run.py` | 确定挂到哪个四元组元素、异常在主路径哪一步前/后分出，保留系统返回给用户的 alt 位置，记录辅助定位的 SR 事件。此步不写提示文案 | [`05_attachments.jsonl`](contracts/05_attachments.schema.json)，含交互、元素、事件及分支位置 |
| 06 后续处理推导 | `06_resolve_response/run.py` | 取原文指定处理或填充预定义处理模板，记录处理来源。保持上一步的位置 | [`06_responses.jsonl`](contracts/06_responses.schema.json)，含处理来源、提示与后续动作 |
| 07 场景生成 | `07_build_scenarios/run.py` | 沿主成功路径截取前缀，拼接异常原因和后续处理。每个挂载结果独立生成场景 | [`07_scenarios.json`](contracts/07_scenarios.schema.json)，格式见第 5 章 |

**“输入”和“启用条件”有不同的排查价值。** 例如 02 应能看到流量位关联的广告、联运两条边。03 根据这次请求的两个 Bind 端点只选广告边。04 才把“目标 B 不存在”具体化为“目标广告策略不存在”。这里的启用条件是图中的算法步骤，客户提交的规则仍采用“操作 × 操作对象 × 异常”，无需新增 `trigger_condition`。

### 2.2 按参考图的列组织关注点

同一列从 02 贯穿到 07。`group` 记录图中的分组，`concern` 记录关注点，`template_id` 记录该关注点下的具体模板，`rule_id` 记录命中的规则。关注点目录负责声明取数和适用规则，具体执行由各步骤完成。

| 图中分组 | 02 取哪些输入 | 03–04 产生的关注点 | 下属模板或规则示例 |
|---|---|---|---|
| 单用例 · Actor · 人类用户 | 认证标记、首个请求、认证事件 | 身份认证 `authentication` | 认证失败 |
| 同上 | 角色权限矩阵 | 垂直越权 `vertical` | 无操作权限 |
| 同上 | 本次操作实体的隔离标记 | 水平越权 `horizontal` | 操作其他用户的隔离对象 |
| 同上 | 人类请求的操作与目标实体 | 用户误操作 `misuse` | 未改动提交、高危操作二次确认、中途退出未保存 |
| 单用例 · Actor · 外部系统 | 外部调用及预期响应 | 外部服务不可用 `unavailable` | 等待响应超时 |
| 同上 | 外部 LLM 参与者类型与响应步骤 | 输入数据异常 `input` | LLM 返回格式不合规 |
| 单用例 · 数据 · 目标实体 | 人类请求、接口字段、目标实体输入约束与可选校验事件 | 输入数据异常 `input` | 按接口、实体、通用提示依次取值，每个请求一条 |
| 同上 | 操作及目标实体 | 目标对象 `target_object` | 指定对象不存在、列表查询为空 |
| 同上 | 单实体原文约束表 | 实体约束异常 `single_entity` | 唯一性、状态、实体内部属性关系 |
| 跨用例 · 关联依赖 | E-R 图实体关系及本次操作 | 实体间约束异常 `inter_entity` | 关系模板 contains、binds，见第 4.3 节 |
| 同上 | 跨实体原文约束表 | 实体间约束异常 `inter_entity` | 关联属性、同类流量位互斥 |
| 单用例 · 系统内部处理 | SR 数据库事件与对应 RR 请求 | 内部数据库执行失败 `database` | 数据库操作失败 |

图中两处“输入数据异常”共用关注点，按不同的交互和模板分别处理。SR 中的输入校验和身份认证为已有关注点提供返回位置。系统内部处理仅新增数据库执行失败场景。

### 2.3 目录职责

```text
Scene_completion_v2/
├── SPEC.md、README.md
├── datasets/mini-mall/                 商城来源、专用映射工具和标准输入
├── skills/scene-input-mapping/          内网 Agent 映射指引和校验工具
├── runs/                               本地运行快照，验收基线另存 datasets/<项目>/baseline/
├── contracts/                          输入、01–06 行级 Schema、07 输出与续跑清单 Schema、字段字典
├── examples/contract/                  贯穿各步的静态对照样例
├── docs/、tests/                       开发说明与验收
└── scene_completion/
    ├── cli.py、engine.py、common/           命令行、续跑调度和跨文件校验
    ├── steps/                             执行顺序，每步一个 run.py
    │   ├── 01_link_ssd/
    │   ├── 02_collect_inputs/
    │   ├── 03_check_applicability/
    │   ├── 04_build_candidates/
    │   ├── 05_attach/
    │   ├── 06_resolve_response/
    │   └── 07_build_scenarios/
    ├── concerns/                          按图中分组存放关注点定义
    │   ├── human/
    │   ├── external/
    │   ├── data/
    │   ├── relations/
    │   └── internal/
    └── templates/
        ├── exceptions/                    具体异常模板，按 concern 归属
        │   └── inter_entity/              两个关系模板及业务约束类型
        └── responses/                     后续处理模板
```

修改“哪些请求需要检查关系”看 03 与 `concerns/relations/` 的适用规则。修改“级联删除后什么情况算异常”看 `templates/exceptions/inter_entity/`。只改失败提示时看 06 的处理来源。客户侧补充某个项目的业务规则时更新输入约束表，保留现有执行顺序。

### 2.4 用同一次绑定逐步排查

以 UC20 为例，仅展示关系和业务约束两列。两种来源进入同一 inter_entity 关注点，各自保留规则和证据。

| 步骤 | E-R 紧密关系 | 原文明示的业务约束 |
|---|---|---|
| 01 关联 SSD | 保留 `Bind × Slot` 与 `Bind × Ad` | 共享同一交互 |
| 02 输入 | 取出 `Slot binds Ad` 和 `Slot binds Joint` | 取出广告策略互斥规则 B5 |
| 03 启用条件 | 两端同时匹配，选中广告边，跳过联运边 | 规则要求 `Bind × Ad` 且关联 Slot，匹配 |
| 04 候选关注点 | `inter_entity / binds / builtin.bind_missing`，目标广告策略不存在 | `inter_entity / mutex`，流量位已被其他广告策略绑定 |
| 05 交互挂载 | 挂在本次绑定的 Slot，关联 Ad | 挂在同一步的 Ad，关联 Slot |
| 06 后续处理推导 | 套用对象不存在的提示模板 | 取 B5 的“阻止提交并弹窗提示” |
| 07 场景生成 | 从绑定请求分出目标不存在场景 | 同一请求另分出互斥场景 |

**定位原则是找第一份错误的中间结果。** 02 缺广告边先查映射及取数。02 有两条边而 03 错选联运，查端点匹配。03 正确但 04 异常原因错误，查识别模板。04 正确但挂错步骤查 05。文案错误查 06，成功路径截断错误查 07。

### 2.5 单步执行与断点续跑

按项目维护[续跑清单](contracts/manifest.schema.json)。客户内网 Agent 先交付带完整 `case_order` 的 project.json，再逐个用例写入临时文件并原子改名。缺用例可先跑其他用例。客户侧负责语义提取与映射，算法侧只验证文件、引用和步骤之间是否一致。内网 Agent 使用[映射 Skill](skills/scene-input-mapping/SKILL.md)适配项目。

1. 按用例从同项目快照中选择最新且可覆盖所需上游步骤的有效记录。浅层运行或分片损坏时继续向前查找。若无完整上游，自动续跑使用单轮最长有效前缀，单步排查报告缺失步骤。在 `runs/<run_id>/cases/<case_id>/` 按步保存 01–06 与 07 的单用例分片，07 分片是场景对象数组，按 07 的 `$defs.scenario` 逐项验收。每步校验通过并原子提交后才更新 `runs/<run_id>/manifest.json`。失败从最后成功步骤的下一步继续，损坏或缺失的产物从最早受影响步骤重建。
2. 比较共享输入、单用例和规则模板版本。共享输入改动默认从 01 重算全部，用例内容改动从 01 重算该用例，仅返回模板改变则重跑 06–07。版本来源和复用记录见[字段字典](contracts/README.md)。允许指定步骤、用例、交互、关注点、模板或规则排查，局部重跑存入独立目录，不覆盖全量结果。全量与单用例可互用同一用例的分片，须同时满足关注点、交互、模板、规则四项筛选一致，输入、首请求标志、阶段版本及分片校验通过。未选中的用例保持 pending、last_completed_step=0，不写版本和复用来源。
3. 每轮在过滤前按完整清单和用例内步骤顺序定位首个人类请求。若更早的用例尚未交付或无效，暂缓认证判定，其他关注点照常运行。首个位置确定后，受影响用例从 01 刷新首请求标志及下游认证结果。原文已有认证异常则全局不补，否则只补一次。没有人类请求时不生成。
4. 重新汇总当前有效分片，依清单顺序发布 `runs/<run_id>/07_scenarios.json`。仅纳入本轮有效且已完成的用例，删除失效候选，不向旧结果追加。复用时换成本轮公共元数据，保留稳定 ID。清单未齐、执行有误、阻塞性输入不足或仅运行局部时 `complete=false`。项目级认证再核对一次，严禁产生两个认证场景。

<a id="input"></a>

## 3. 输入清单

[标准输入、原文追溯与评审提速规格](docs/v2.1-input-trace-spec.md)定义了独立原文定位表。现行 v1.0 算法输入及附录 A 保持不变。

一个项目对应一个输入目录，拆分为 **1 份项目共享文件 `project.json`** 与 **按用例拆分的 `cases/<case_id>.json`**，便于客户侧 Agent 逐用例生成、崩溃后断点续跑：

```text
<input_dir>/
├── project.json              # 全局共享模型（参与者、权限、数据模型、接口、约束、认证标记、完整用例顺序）
└── cases/
    ├── UC04.json             # 单用例行为模型（RR 主成功步骤 + 可选 SR 辅助事件）
    ├── UC08.json
    ├── UC09.json
    ├── UC11.json
    └── UC20.json
```

权限、约束、关系、接口及单用例的 `sr_events` 允许明确的空集合。空集合表示已确认无可用条目，不能用空集合掩盖映射失败。

| # | 文件与键 | 要解决的问题 |
|---|---|---|
| 1 | `cases/<case_id>.json` · `id / name / steps` | 哪个用例、哪次 RR 请求、哪个操作和对象、正常返回在何处 |
| 2 | `cases/<case_id>.json` · `sr_events` | 可选。按本用例 RR 请求对齐的内部辅助事件（校验、认证、数据库），缺失仅跳过 SR 相关逻辑 |
| 3 | `project.json` · `actors` | 谁是人类、目标系统、普通外部系统、外部 LLM，人类对应哪个角色 |
| 4 | `project.json` · `permissions` | 可选。相同操作和实体下，哪些角色允许、哪些拒绝 |
| 5 | `project.json` · `data_model` | 哪些实体按用户隔离、有哪些属性、客户侧已判定为紧密关系的 `contains` 或 `binds` 边 |
| 6 | `project.json` · `interfaces` | 交互报文中人类发往目标系统的请求字段受什么限制 |
| 7 | `project.json` · `constraints` | 原文明示的业务规则转换成哪些可挂载异常 |
| 8 | `project.json` · `version / project_id / auth_exception_present / case_order` | 契约版本、项目身份、原文是否已有认证失败异常，以及必填的全局用例顺序 |

关注点、模板和候选记录的标识由算法侧维护，客户侧只需提供上述文件及其原有标识。RR 人类请求存在接口约束时引用接口，响应回指请求。SR 事件仅用于辅助判定 RR 层异常及确定切点位置，我们补全的是 RR 层异常，不关心或复用 SR 层的异常分支。不另建数据库分类和库表映射。误操作、关系展开与通用返回模板由程序维护。项目级认证标记是唯一用于抑制生成的原文异常信号。

### 3.1 交付字段与跨表约定

项目内使用稳定 ID，显示名可用中文。实体 ID、属性名内不含点号，点号只用于表示 `实体.属性`。用例文件名必须与文件内 `id` 一致（`cases/<id>.json`），且 `project_id` 与 `project.json` 一致。表内 ID 唯一，RR 步骤 ID 与 SR 事件 ID 在用例内唯一。Schema 约定结构，以下规则约定跨表语义。

| 数据 | 映射要求 |
|---|---|
| 项目 | `version` 固定为字符串 `1.0`。`auth_exception_present` 仅在原文明写认证失败异常时为真，正向认证步骤不算。必填 `case_order` 为全部预期用例 ID 的有序去重清单。清单外文件报映射错误，缺少的文件记 pending |
| 参与者 | `id / name / kind`。一个 `system` 代表目标系统，`human` 额外带 `role`。普通外部系统填 `external`，外部模型填 `llm` |
| 单用例 RR | 每个 `cases/<id>.json` 含 `id / name / steps`。步骤按主成功路径排列，`sender` 与 `receiver` 引用 `project.json` 中的参与者 ID。请求带操作目标集合；人类发往目标系统的请求若有接口表定义则填 `interface_id`（须存在于 `interfaces`），无接口表或外部服务调用可省略。响应通过 `reply_to` 引用本用例中更早的反向请求。每条请求须有唯一配对的正常响应，外部调用也保留预期返回位置，缺失时由内网 Agent 补齐映射。首版不处理外部主动发起的请求 |
| 操作 | 读操作 R 必须细分为 `R.R_list`（列表）或 `R.R_detail`（详情）。输入、权限、约束及产物统一用完整二级名称，拒绝裸 R 与旧的无前缀写法。其余操作为 `C / U / D / Bind / Publish / Offline / Unbind / HighRisk` 或原文明确的业务动作。操作名区分大小写，业务动作不含点号。无实体操作传空数组。绑定用两个 Bind 目标，唯一匹配有向 binds 边 |
| 单用例 SR | 可选 `sr_events`，每条事件以 `request_id` 定位本用例的 RR 用户请求。`kind` 为 `validation / authentication / database`。`after_step_id` 可标明发生在对应 RR 请求发出后、成功响应之前的哪一步之后，缺省为请求本身。SR 仅辅助判定与定位，不提取 SR 异常分支 |
| 权限 | 每条给出 `role / operation / entity / allowed`。同一组合不能矛盾。未能明确抽取时省略 permissions 或交空数组，03 记录 skipped，禁止推断拒绝 |
| 数据模型 | `entities` 中 `isolated` 必填，取 true、false 或 "unknown"，`attributes` 为属性名到类型的映射。可选 `field_constraints[]` 仅列明确适用于用户输入的属性约束，结构同接口字段，path 引用本实体的属性名，若提供类型，须与 attributes 一致。客户侧内网 Agent 负责判断 E-R 图关系是否紧密，仅将紧密关系映射为 `contains`（父指向子）或 `binds`（绑定发起端指向被绑定端）写入 `relations`，其他非紧密关系前置过滤。父子链不能形成环 |
| 交互输入 | 仅人类请求可带 `input_fields`，按本次 RR 交互列出用户实际填写或选择的业务字段路径，去重并保留原顺序。保留所选商品 ID 等用户选择值。路径可无接口约束，不要求对应实体属性。省略该字段兼容原输入，显式 `[]` 表示不使用接口字段 |
| 接口 | 仅收人类向目标系统提交的业务字段约束。纯认证凭据头（如 `header.Authorization`、Token）归身份认证关注点处理，自动幂等键和系统维护的版本号也从 `request_fields` 与 `input_fields` 中排除。显式版本业务规则可单独保留。每个接口含 `id` 与 `request_fields`，字段须有 path 和至少一条明确约束，如必填、类型、格式、长度、最大字节数、数值上下界或枚举。未知项省略，不补造类型或必填性。仅知可选且无其他限制时不列入约束数组。`min_length=0` 不计长度下限，它和 `max_bytes=0` 均不能单独支撑有效约束。数值下限 0 和长度上限 0 有效。不对交互返回数据字段做校验或挂载关注点；外部 LLM 只要存在返回步骤即挂载异常，不检查返回字段。无接口定义时 interfaces 可填 []。接口字段无须与实体属性一一对应，实体兜底只标实体路径 |
| 约束 | 每条规则的 `targets` 属于同一主实体，多属性表示任一命中均可。`operations` 是适用操作集合。`exception` 为已转换的异常描述，`response` 可空。跨实体规则另列 `related_entities`。单实体类型为唯一性、状态、内部属性关系，跨实体类型为关联属性或互斥。抽取依据可写入 `source` |

### 3.2 两个映射示例

创建记忆策略时，RR 步骤只表达用户操作，验证码属于接口请求约束。上级对象由 `Instance → Memory → Policy` 关系链提供。

```json
{
  "id": "s1", "kind": "request", "text": "创建记忆策略",
  "sender": "dev", "receiver": "sys", "interface_id": "createPolicy",
  "operations": [{"operation": "C", "target": "Policy"}]
}
```

绑定广告策略时，同一请求的 `operations` 写为下列两项。对应的 E-R 边为 `Slot binds Ad`。

```json
[{"operation":"Bind","target":"Slot"},{"operation":"Bind","target":"Ad"}]
```

客户侧将原文的同类流量位互斥规则映射成下列约束行。其操作对象为广告策略，关联实体为流量位。联运策略使用独立规则 ID。

```json
{
  "id": "B5", "scope": "inter_entity", "type": "mutex",
  "operations": ["Bind"], "targets": ["Ad"], "related_entities": ["Slot"],
  "exception": "流量位已被其他广告策略绑定",
  "response": "阻止提交并弹窗提示"
}
```

## 4. 规则执行语义

### 4.1 匹配的单位

SSD 四元组的操作和数据通过 `operations[]` 成对表达。每项都是用户实际执行的 `操作 × 实体或实体.属性`。接口报文独立走可选的 `interface_id`。操作名只用于规则匹配，不作为挂载位置。多目标按原配对遍历，禁止把操作列表与目标列表做笛卡尔积。

1. 先按 `(操作, 实体)` 分组，保留显式属性集合。`U × Instance.name` 同时查实体级和该属性级规则。`U × Instance` 不遍历全部属性。
2. 沿用创建特例。`C × Instance` 允许命中已明确声明 `C` 的 `Instance.name` 唯一性等属性规则。若仅创建部分属性且原文明确区分，传具体属性目标。
3. 在 `Bind` 组内查一对确切的 E-R 端点，方向来自 E-R 图。单独检查每个目标上的业务规则。普通目标无绑定动作时不推断绑定。
4. 所有匹配都产生假设的异常分支。无需线上数据或运行时求值。业务规则的异常文本和返回文案不参与匹配。

### 4.2 关注点与识别模板的对应关系

`concern` 决定分析哪类问题。`template_id` 在该关注点下标识具体异常模式。`rule_id` 区分同一模板的不同规则，例如广告和联运两条互斥规则。表中第三列由 03 和 04 完成，第四列由 05 定位，第五列由 06 决定。

| 关注点 `concern` | 模板 `template_id` | 适用对象与异常假设 | 挂载点 | 默认处理 |
|---|---|---|---|---|
| authentication | auth_failed | 原文未写认证异常时，项目首个人类请求一次 | 系统返回给人类的 receiver，有认证事件时按事件切入 | 提示重新认证 |
| vertical | role_denied | 有明确权限表，且同一操作与实体同时有允许和拒绝。否则跳过。每个明确拒绝的角色一条 | sender | 用拒绝角色替换正向角色，提示无权限 |
| horizontal | out_of_scope | 先限定 R.R_detail、U、D、Bind，再判定 isolated。true 启用，false 跳过，unknown 记非阻塞 missing_input | data.entity | 拒绝访问 |
| misuse | no_change | 人类向目标系统执行 U，未修改直接提交 | 系统返回给人类的 receiver，提交后 | 提示未修改任何内容 |
| misuse | confirm_action | 人类误触删除、发布、下线、解绑或其他明确高危操作 | 系统返回给人类的 receiver，执行前切入 | 触发二次确认，确认才执行，取消则不执行 |
| misuse | unsaved_exit | 人类在 C 或 U 过程中误退出且有未保存内容 | 系统返回给人类的 receiver，提交前切入 | 提示内容未保存，询问是否确认离开 |
| unavailable | timeout | 等待外部系统或 LLM 超时 | 预期响应的 sender | 提示稍后再试 |
| input | llm_data | 外部 LLM 返回给目标系统的交互（不依赖返回字段表） | 响应 data | 提示重试 |
| input | request_invalid | 每条人类发往目标系统的 RR 请求，详见 §4.4 | 请求 data | 一条场景，列出原因，提示重新输入 |
| target_object | not_found | R.R_detail、U、D 指定对象不存在 | data.entity | 提示目标对象不存在 |
| target_object | empty_list | R.R_list 没有匹配项 | data.entity | 作为异常场景返回空结果 |
| single_entity | unique、state、attribute_relation | 单实体约束命中，原文类型对应模板 | data.entity，保留属性路径 | 优先采用规则返回 |
| inter_entity | contains、binds | 操作命中 E-R 关系模板 | data.entity，保留另一端 | 提示依赖对象或残留关系 |
| inter_entity | related_attribute、mutex | 原文跨实体属性规则或互斥规则命中 | data.entity，保留关联实体 | 优先采用规则返回 |
| database | database_failure | 每条已映射的 SR 数据库操作 | 用户请求的 receiver 与 SR 事件 ID | 提示对应操作失败，不凭空承诺回滚 |

#### 用户误操作的三种模板全部启用

仅分析人类 Actor 发往目标系统的操作。对同一请求按实际操作和主实体逐组匹配，每个适用模板独立产出候选。三个模板共用 `human / misuse`，不会新增关注点、脚本或客户侧误操作表。

| 操作 | 03–04 的命中 | 05 的位置 | 06 的动作 |
|---|---|---|---|
| U | `no_change` 与 `unsaved_exit` 各一次 | 返回交互处（提交后）、提交前各一个分支 | `stop`（提示未修改任何内容）、`confirm_leave` |
| C | `unsaved_exit` | 提交前 | `confirm_leave` |
| D、Publish、Offline、Unbind、HighRisk | `confirm_action` | 执行前 | `confirm_action` |

对一次修改，未改动提交和编辑后误退出是假设不同的两条路径。多属性命中同一模板时合并，两个模板之间不得合并。执行前切入时，`step_id` 仍指向该请求，`prefix` 只保留之前已发生的正常步骤。若请求是第一步，`branch.after_step_id` 为 null，`prefix` 为空。`Unbind` 的二次确认与删除策略时仍有流量位绑定的 `binds / builtin.unbind` 是不同规则。

### 4.3 实体间约束的两个 E-R 模板

关系边与原文业务规则分开取证，同走 `relations / inter_entity`。02 分别取 `data_model.relations` 和 `constraints`，03 把命中的有向边按下表转换为“操作 × 实体 × 异常”。04 的关系模板只有 `contains`、`binds` 两个，每个模板有两条规则。原文业务规则仍用 `related_attribute / mutex` 并保留业务规则 ID。

| 模板与方向 | 规则 rule_id | 匹配的操作与目标 | 异常假设 |
|---|---|---|---|
| A contains B | builtin.parent_missing | C、R.R_detail、R.R_list、U × B | 向上查祖先，每个不同祖先缺失一条 |
| A contains B | builtin.cascade | D × A | 系统自动级联后仍有 B 未删除，每种直接子项一条。删除前有子项本身正常 |
| A binds B | builtin.bind_missing | 同一请求 Bind × A 和 Bind × B | 在 A 上挂载所选的 B 不存在，禁止扩展到未选策略 |
| A binds B | builtin.unbind | D × B | 删除 B 时仍有 A 绑定，挂在 B 并保留关联 A |

例如删除记忆库时只沿 contains 向下查记忆策略残留，不能同时向上查记忆实例缺失。流量位与广告策略的互斥由业务规则 B5 提供，不能从 binds 推断。一般跨实体属性约束只要求操作主目标，例如创建策略要求所属库启用，Memory 仅在 related_entities 中出现。绑定互斥还要核对实际绑定的另一端。

**各规则独立匹配。** D 同时是删除和高危操作，因而可分别命中目标不存在、二次确认及相应关系规则。Publish、Offline、Unbind、HighRisk 只凭高危身份命中二次确认。非 CRUD 操作可按原操作名匹配明确声明的业务约束，Bind 可直接匹配绑定模板。例如原文规定“所属记忆库启用后才可发布策略”，内网 Agent 可提供 `operations=["Publish"]`、`targets=["Policy"]`、`related_entities=["Memory"]` 的 related_attribute 规则。发布时分别生成二次确认和记忆库未启用两条场景，不额外生成对象缺失。

### 4.4 输入数据、SR 辅助与异常合并

每条人类发往目标系统的 RR 请求只生成一条 `data / input / request_invalid`。下游三方评审将同一用例、同一 RR 请求的输入校验失败聚合为一个场景，按该场景匹配。参数及约束明细不参与匹配，generic 同样适用。按请求整体选择第一个有适用约束的来源，停止向下查找。多个目标、字段、维度和 SR 校验均不增加场景数。

| 顺序 | validation_source | 02–04 规则 |
|---|---|---|
| 1 | interface | 02 按 path 精确匹配本次 input_fields 和关联接口 request_fields，按接口表顺序保留命中字段的逐项引用，04 据此生成 checks。省略 input_fields 时使用接口表全部业务字段。即使只有部分字段受约束，也不混入实体字段 |
| 2 | entity | 未引用接口、字段数组为空或无匹配路径时，只查本次实际目标的 field_constraints。实体目标取其显式输入约束，属性目标只取指定属性，合并所有匹配目标。保留 Entity.attribute 路径，不推断表单字段或上级实体 |
| 3 | generic | 两处都没有可用约束，仍生成“输入数据校验失败”，省略 checks |

checks 汇总完整性（required 为真）、类型、格式、长度、大小、范围（上下界或枚举）。单纯的属性类型表、唯一性、状态和互斥规则不充当字段输入约束。无效 interface_id 属引用错误，不能悄悄降级。LLM 返回异常走 external / input，不受此优先级影响。

无 SR 时，RR 规则仍执行，跳过数据库执行失败。SR 只接受 validation、authentication、database。前两种仅为对应请求的输入异常、全局认证异常定位，按原序取首个对应事件。每个数据库事件生成一条数据库执行失败。事件切点取 after_step_id，缺省为请求。全部分支均补在 RR 层，不读取 SR 异常分支。

同一主实体的多个属性命中同一条规则时，合并属性、判定 ID 与证据。共同祖先去重，不同关联对象、不同拒绝角色或不同数据库事件分别保留。两条规则即使提示相同也不合并。稳定 ID 算法见[字段字典](contracts/README.md)。

### 4.5 识别步骤、交互挂载和 alt 分支

`step_id` 用于回溯识别异常的原交互，`mount_step_id + slot` 指向实际挂载的四元组元素，`branch.after_step_id` 决定保留的正常前缀。三个位置可以不同。所有异常分支以 SSD 的 alt 表达，操作名只参与匹配。

以 UC04 为例，s1 为用户提交修改，s2 为系统返回用户。未改动提交与认证失败均以 s1 识别，挂在 s2 的人类接收方。异常提示与正常成功响应互斥，绝不能先展示成功再提示失败。高危确认和未保存退出也挂在人类返回端，提示在执行或提交前出现，s2 仅提供方向和接收方。

```mermaid
sequenceDiagram
    actor U as 用户
    participant S as 目标系统
    U->>S: s1 提交修改
    alt 未修改任何内容
        S-->>U: 提示未修改任何内容
    else 正常修改
        S-->>U: s2 修改成功
    end
```

**联调只校验已给出的事实。** 例如 UC11 的 DB1 必须属于 UC11 的 s1、类型为 database，04 的 event_id、05 的 branch.event_id 和 07 两处 ID 均须相同。即使 V1 是合法字符串，也不能把 UC04 的校验事件 V1 挂到 UC11 的删除分支。发现不一致报告文件、步骤和引用，不重新阅读需求或自行猜测对应事件。

## 5. 输出与验收

以[最终输出 Schema](contracts/07_scenarios.schema.json)为准，配套[完整示例](examples/contract/07_scenarios.json)。根对象包含 `version`、`project_id`、`run_id`、`input_revision`、`template_revision`、`complete`、`scenarios[]`。`complete` 表示完整项目是否按 §2.5 完成。主路径在输入中只保存一次。新版根和每条场景含 `scenario_format="rr-path-v2"`。分片为数组。按[完整路径](docs/v2.2-scenario-spec.md)输出 case_name、trigger、steps 和 outcomes。历史场景按 prefix 只读恢复。[用例 SSD](docs/v2.2-use-case-ssd-spec.md) 用 01 画全图、07 叠加分支。`vertical` 场景以 `role` 为异常分支的实际角色。

| 场景字段 | 含义 |
|---|---|
| `scenario_id`、`case_id`、`step_id`、`mount_step_id`、`slot` | 场景 ID、用例、识别步骤、挂载交互及元素 |
| `candidate_id`、`decision_ids`、`group`、`concern` | 追溯候选、已启用的判定、参考图分组和关注点 |
| `template_id`、`rule_id` | 具体异常模板和规则来源，原文规则带 `business.` 前缀 |
| `reason`、`response`、`action` | 异常假设、后续处理文案和处理动作 |
| `response_source`、`source_id` | 处理来自约束或响应模板及其对应 ID |
| `prefix`、`branch.position`、`branch.after_step_id` | 保留的主路径步骤和 alt 切入处。认证失败、未改动提交及超时不保留成功返回，`branch.replaces` 记录被替换的预期响应 |
| 按场景类型提供 | `event_id`、`branch.event_id`、`operation`、`targets`、`related`、`role`、`validation_source` 或 `checks` |

### 核心验收样例

UC20 的绑定缺失和业务互斥分别保留 `binds / builtin.bind_missing`、`mutex / business.B5`。UC11 的父依赖只保留 03 跳过记录。以下含静态样例与扩展验收用例。

| 用例 | 应当出现 | 不应出现 |
|---|---|---|
| UC12 创建策略 | 库缺失、实例缺失、库状态不允许、一次输入异常（关联 SR 校验事件） | 把上级当成本次创建对象，或为验证码创建实体属性 |
| UC20 绑定广告 | 目标广告策略不存在、广告策略互斥、一次实体字段输入异常 | 联运策略异常 |
| UC04 修改实例 | 有名称唯一性规则时生成名称重复。另有一次目标不存在、一次未修改提交和一次中途退出 | 先返回成功再提示未改动、仅修改描述时命中名称重复，或把两种误操作合并 |
| UC12 创建表单 | 未保存退出提示 | 误挂未改动提交 |
| 高危操作 | 删除、发布、下线、解绑分别在操作前提示二次确认 | 先执行再确认 |
| UC11 删除记忆库 | 级联后策略残留、一次通用输入异常 | 上级实例缺失，或因删除前有策略而拒绝级联 |
| UC08 / UC09 | 列表为空、详情不存在各走自身规则 | 同一次查询同时触发两种结果 |
| UC17 调试 | 超时路径截止调用步骤，返回不合规路径保留模型响应 | 已收到成功响应后再模拟未响应 |
| UC23 修改起止时间 | 两个字段共同命中 B3，只生成一次 | 每个字段各生成一条 B3 |

<a id="schema"></a>

## 附录 A · 机器可读输入规范

独立契约文件 [`project.schema.json`](contracts/project.schema.json)、[`case.schema.json`](contracts/case.schema.json) 与下方内嵌 Schema 一致。跨文件与跨表引用须同时遵循第 3.1 节。

<details>
<summary>展开项目级共享输入 project.json v1.0（JSON Schema Draft 2020-12）</summary>

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Scene_completion_v2 · 项目级共享输入 project.json v1.0",
  "type": "object",
  "properties": {
    "version": {
      "const": "1.0"
    },
    "project_id": {
      "type": "string",
      "pattern": "^[^\\s.]+$"
    },
    "auth_exception_present": {
      "type": "boolean"
    },
    "case_order": {
      "type": "array",
      "items": {
        "type": "string",
        "pattern": "^[^\\s./]+$"
      },
      "minItems": 1,
      "uniqueItems": true
    },
    "actors": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/actor"
      },
      "minItems": 2,
      "uniqueItems": true
    },
    "permissions": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/permission"
      },
      "minItems": 0,
      "uniqueItems": true
    },
    "data_model": {
      "type": "object",
      "properties": {
        "entities": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/entity"
          },
          "minItems": 0,
          "uniqueItems": true
        },
        "relations": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/relation"
          },
          "minItems": 0,
          "uniqueItems": true
        }
      },
      "required": [
        "entities",
        "relations"
      ],
      "additionalProperties": false
    },
    "interfaces": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/api"
      },
      "minItems": 0,
      "uniqueItems": true
    },
    "constraints": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/constraint"
      },
      "minItems": 0,
      "uniqueItems": true
    }
  },
  "required": [
    "version",
    "project_id",
    "auth_exception_present",
    "actors",
    "data_model",
    "interfaces",
    "constraints",
    "case_order"
  ],
  "additionalProperties": false,
  "$defs": {
    "actor": {
      "type": "object",
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "name": {
          "type": "string",
          "pattern": "\\S"
        },
        "kind": {
          "enum": [
            "system",
            "human",
            "external",
            "llm"
          ]
        },
        "role": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        }
      },
      "required": [
        "id",
        "name",
        "kind"
      ],
      "additionalProperties": false,
      "allOf": [
        {
          "if": {
            "properties": {
              "kind": {
                "const": "human"
              }
            }
          },
          "then": {
            "required": [
              "role"
            ]
          },
          "else": {
            "not": {
              "required": [
                "role"
              ]
            }
          }
        }
      ]
    },
    "permission": {
      "type": "object",
      "properties": {
        "role": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "operation": {
          "type": "string",
          "pattern": "^(?:R\\.R_(?:list|detail)|(?!R(?:_list|_detail)?$)[^\\s.]+)$"
        },
        "entity": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "allowed": {
          "type": "boolean"
        }
      },
      "required": [
        "role",
        "operation",
        "entity",
        "allowed"
      ],
      "additionalProperties": false
    },
    "entity": {
      "type": "object",
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "name": {
          "type": "string",
          "pattern": "\\S"
        },
        "isolated": {
          "enum": [true, false, "unknown"]
        },
        "attributes": {
          "type": "object",
          "propertyNames": {
            "type": "string",
            "pattern": "^[^\\s.]+$"
          },
          "additionalProperties": {
            "type": "string",
            "pattern": "\\S"
          }
        },
        "field_constraints": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/field"
          },
          "minItems": 0,
          "uniqueItems": true,
          "description": "可选。path 仅填本实体对应输入属性名，须在 attributes 内。"
        }
      },
      "required": [
        "id",
        "name",
        "isolated",
        "attributes"
      ],
      "additionalProperties": false
    },
    "relation": {
      "type": "object",
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "type": {
          "enum": [
            "contains",
            "binds"
          ]
        },
        "source": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "target": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        }
      },
      "required": [
        "id",
        "type",
        "source",
        "target"
      ],
      "additionalProperties": false
    },
    "field": {
      "type": "object",
      "properties": {
        "path": {
          "type": "string",
          "pattern": "\\S"
        },
        "required": {
          "type": "boolean"
        },
        "type": {
          "type": "string",
          "pattern": "\\S"
        },
        "format": {
          "type": "string",
          "pattern": "\\S"
        },
        "min_length": {
          "type": "integer",
          "minimum": 0
        },
        "max_length": {
          "type": "integer",
          "minimum": 0
        },
        "max_bytes": {
          "type": "integer",
          "minimum": 0
        },
        "minimum": {
          "type": "number"
        },
        "maximum": {
          "type": "number"
        },
        "values": {
          "type": "array",
          "items": {
            "type": [
              "string",
              "number",
              "boolean"
            ]
          },
          "minItems": 1,
          "uniqueItems": true
        }
      },
      "required": [
        "path"
      ],
      "additionalProperties": false,
      "anyOf": [
        {
          "required": [
            "required"
          ],
          "properties": {
            "required": {
              "const": true
            }
          }
        },
        {
          "required": [
            "type"
          ]
        },
        {
          "required": [
            "format"
          ]
        },
        {
          "required": [
            "min_length"
          ],
          "properties": {
            "min_length": {
              "minimum": 1
            }
          }
        },
        {
          "required": [
            "max_length"
          ]
        },
        {
          "required": [
            "max_bytes"
          ],
          "properties": {
            "max_bytes": {
              "minimum": 1
            }
          }
        },
        {
          "required": [
            "minimum"
          ]
        },
        {
          "required": [
            "maximum"
          ]
        },
        {
          "required": [
            "values"
          ]
        }
      ]
    },
    "api": {
      "type": "object",
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "request_fields": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/field"
          },
          "minItems": 0,
          "uniqueItems": true
        }
      },
      "required": [
        "id",
        "request_fields"
      ],
      "additionalProperties": false
    },
    "constraint": {
      "type": "object",
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "scope": {
          "enum": [
            "single_entity",
            "inter_entity"
          ]
        },
        "type": {
          "enum": [
            "unique",
            "state",
            "attribute_relation",
            "related_attribute",
            "mutex"
          ]
        },
        "operations": {
          "type": "array",
          "items": {
            "type": "string",
            "pattern": "^(?:R\\.R_(?:list|detail)|(?!R(?:_list|_detail)?$)[^\\s.]+)$"
          },
          "minItems": 1,
          "uniqueItems": true
        },
        "targets": {
          "type": "array",
          "items": {
            "type": "string",
            "pattern": "^[^\\s.]+(\\.[^\\s.]+)?$"
          },
          "minItems": 1,
          "uniqueItems": true
        },
        "related_entities": {
          "type": "array",
          "items": {
            "type": "string",
            "pattern": "^[^\\s.]+$"
          },
          "minItems": 1,
          "uniqueItems": true
        },
        "exception": {
          "type": "string",
          "pattern": "\\S"
        },
        "response": {
          "anyOf": [
            {
              "type": "string",
              "pattern": "\\S"
            },
            {
              "type": "null"
            }
          ]
        },
        "source": {
          "type": "string",
          "pattern": "\\S"
        }
      },
      "required": [
        "id",
        "scope",
        "type",
        "operations",
        "targets",
        "exception"
      ],
      "additionalProperties": false,
      "allOf": [
        {
          "if": {
            "properties": {
              "scope": {
                "const": "inter_entity"
              }
            }
          },
          "then": {
            "required": [
              "related_entities"
            ],
            "properties": {
              "type": {
                "enum": [
                  "related_attribute",
                  "mutex"
                ]
              }
            }
          },
          "else": {
            "not": {
              "required": [
                "related_entities"
              ]
            },
            "properties": {
              "type": {
                "enum": [
                  "unique",
                  "state",
                  "attribute_relation"
                ]
              }
            }
          }
        }
      ]
    }
  }
}
```

</details>

<details>
<summary>展开单用例输入 cases/&lt;case_id&gt;.json v1.0（JSON Schema Draft 2020-12）</summary>

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Scene_completion_v2 · 单用例输入 cases/<case_id>.json v1.0",
  "type": "object",
  "properties": {
    "version": {
      "const": "1.0"
    },
    "project_id": {
      "type": "string",
      "pattern": "^[^\\s.]+$"
    },
    "id": {
      "type": "string",
      "pattern": "^[^\\s./]+$"
    },
    "name": {
      "type": "string",
      "pattern": "\\S"
    },
    "steps": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "$ref": "#/$defs/request"
          },
          {
            "$ref": "#/$defs/response"
          }
        ]
      },
      "minItems": 2,
      "uniqueItems": true
    },
    "sr_events": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/event"
      },
      "minItems": 0,
      "uniqueItems": true
    }
  },
  "required": [
    "version",
    "project_id",
    "id",
    "name",
    "steps"
  ],
  "additionalProperties": false,
  "$defs": {
    "operation": {
      "type": "object",
      "properties": {
        "operation": {
          "type": "string",
          "pattern": "^(?:R\\.R_(?:list|detail)|(?!R(?:_list|_detail)?$)[^\\s.]+)$"
        },
        "target": {
          "type": "string",
          "pattern": "^[^\\s.]+(\\.[^\\s.]+)?$"
        }
      },
      "required": [
        "operation",
        "target"
      ],
      "additionalProperties": false
    },
    "request": {
      "type": "object",
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "sender": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "receiver": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "kind": {
          "const": "request"
        },
        "text": {
          "type": "string",
          "pattern": "\\S"
        },
        "interface_id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "operations": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/operation"
          },
          "minItems": 0,
          "uniqueItems": true
        },
        "input_fields": {
          "type": "array",
          "items": {
            "type": "string",
            "pattern": "\\S"
          },
          "uniqueItems": true,
          "description": "本次人类请求实际填写或选择的业务字段路径。缺省沿用接口业务字段，空数组跳过接口约束。"
        }
      },
      "required": [
        "id",
        "sender",
        "receiver",
        "kind",
        "text",
        "operations"
      ],
      "additionalProperties": false
    },
    "response": {
      "type": "object",
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "sender": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "receiver": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "kind": {
          "const": "response"
        },
        "text": {
          "type": "string",
          "pattern": "\\S"
        },
        "reply_to": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        }
      },
      "required": [
        "id",
        "sender",
        "receiver",
        "kind",
        "text",
        "reply_to"
      ],
      "additionalProperties": false
    },
    "event": {
      "type": "object",
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "request_id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        },
        "kind": {
          "enum": [
            "validation",
            "authentication",
            "database"
          ]
        },
        "text": {
          "type": "string",
          "pattern": "\\S"
        },
        "after_step_id": {
          "type": "string",
          "pattern": "^[^\\s.]+$"
        }
      },
      "required": [
        "id",
        "request_id",
        "kind",
        "text"
      ],
      "additionalProperties": false
    }
  }
}
```

</details>
