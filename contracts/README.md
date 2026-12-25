# RR 各步骤数据契约 v1.0

[开发规格](../SPEC.md) · [全部契约](../contracts/) · [连贯示例](../examples/contract/)

客户侧按“1 份 `project.json` + 分用例 `cases/<case_id>.json`”交付输入目录。其余文件是算法内部和下游的交付约定，当前提供静态示例。每份 Schema 可单独按 JSON Schema Draft 2020-12 离线校验。对 `project.json`、每个 `cases/<case_id>.json` 和 `07` 校验整个对象，对 `01`–`06` 逐行校验一个 JSON 对象。文件编码为 UTF-8，JSONL 不放外层数组、注释或空白行。零条记录允许空文件。07 即使没有命中也输出根对象和空 `scenarios` 数组。

| 对象 | 机器可读契约 | 可对照的样例 | 记录单位 |
|---|---|---|---|
| 项目级共享输入 | [project](project.schema.json) | [project.json](../examples/contract/project.json) | 一个项目 |
| 单用例输入 | [case](case.schema.json) | [cases/UC04.json](../examples/contract/cases/UC04.json) 等 | 一个用例文件 |
| 续跑清单 | [manifest](manifest.schema.json) | [manifest.json](../examples/contract/manifest.json) | 每轮一份，覆盖全部预期用例 |
| 01 关联 SSD | [01](01_interactions.schema.json) | [01_interactions.jsonl](../examples/contract/01_interactions.jsonl) | 每个 RR 步骤，包括正常响应 |
| 02 取数 | [02](02_inputs.schema.json) | [02_inputs.jsonl](../examples/contract/02_inputs.jsonl) | 一个交互的一条关注点路径 |
| 03 判定 | [03](03_decisions.schema.json) | [03_decisions.jsonl](../examples/contract/03_decisions.jsonl) | 每次模板或规则判断，包括未命中 |
| 04 候选 | [04](04_candidates.schema.json) | [04_candidates.jsonl](../examples/contract/04_candidates.jsonl) | 合并后的一个异常假设 |
| 05 挂载 | [05](05_attachments.schema.json) | [05_attachments.jsonl](../examples/contract/05_attachments.jsonl) | 每个候选一处挂载 |
| 06 处理 | [06](06_responses.schema.json) | [06_responses.jsonl](../examples/contract/06_responses.jsonl) | 每个候选一份处理决定 |
| 07 输出 | [07](07_scenarios.schema.json) | [07_scenarios.json](../examples/contract/07_scenarios.json) | 一个项目或指定范围的场景集合 |

## 共同约定

下文未标可选的字段均必填。字段类型以各 Schema 为准，未声明的键一律拒绝。可选字段不适用时省略，只有显式允许 `null` 的字段可以写空值。所有 ID 都是非空字符串，区分大小写。数组按原文及步骤顺序保持稳定，集合类数组去重。

| 出现位置 | 字段及类型 | 含义 |
|---|---|---|
| 01–06 每行、07 根 | `version` 字符串，固定 `1.0`，`project_id` 字符串 | 来自同一输入包 |
| 同上 | `run_id`、`input_revision`、`template_revision` 均为字符串 | 运行标识、输入快照版本与包含规则及模板的版本，由算法侧记录。整次运行一致 |
| 01–06 每行、07 每个场景 | `case_id`、`step_id` 字符串 | 联合指向原始 RR 用例和步骤，不随分支切点变化。外部超时也指向预期响应 |
| 02–04、07 场景 | `group`、`concern` 字符串 | 取值与组合见开发规格 §2.2。`data / input` 表示人类请求，`external / input` 表示外部 LLM 响应 |
| 03–07 | `template_id` 字符串 | 同一关注点下的具体异常模板，枚举见 §4.2–4.3 |
| 03、04、07 场景 | `rule_id` 字符串 | 关系规则用 §4.3 的四个内置 ID，其他内置规则用 `builtin.<模板ID>`，业务规则用 `business.<输入约束ID>`。模板和项目规则分开追溯 |
| 04–07 | `candidate_id` 字符串 | 同一候选贯穿四步，05、06 仅保存增量信息。07 合并时不能按行号或仅凭步骤 ID 对齐 |

**执行依赖**。01 读项目包。02 读 01 和项目包。03 读 02、01 和被引用的输入表。04 读 03 及来源材料。05 读 04 与 01、SR 索引。06 读 05，按候选 ID 取 04 的异常和输入规则文案。07 读 04、05、06 及原始 RR 路径。单步排查需要固定这些输入及模板版本。更改了返回模板时，可以复用上游语义未变的结果，写入新运行时同步更新版本及运行标识，禁止直接拼接版本不一致的行。

### 01 · 关联后的交互

| 字段 | 类型 | 定义 |
|---|---|---|
| `ordinal` | 正整数 | 在本用例主路径的顺序，从 1 连续编号 |
| `kind`、`sender`、`receiver` | 枚举和两个 ID | `request` 或 `response`，保留原方向 |
| `request_id`、`response_id` | 两个步骤 ID | 同一请求响应对的两端。请求行的 `step_id` 等于前者，响应行等于后者。响应 `reply_to` 必须回指请求 |
| `interface_id` | 可选 ID | 仅人类请求行按需引用接口。响应行通过 request_id 回查，其他行省略 |
| `input_fields` | 可选、去重的路径字符串数组 | 从人类 RR 请求原样带入。按完整路径筛选接口业务约束，缺省使用接口全部业务字段，空数组跳过接口来源。响应和系统外调请求省略 |
| `operations` | 对象数组 | 原始请求的 `{operation,target}` 配对。正常响应行置 `[]`，避免重复触发。调用方可用 `request_id` 回看 |
| `sr_event_ids` | ID 数组 | 仅请求行列出对应 SR 事件，保持原序。无 SR 或响应行填 `[]` |
| `first_human_request` | 布尔 | 按必填 case_order 与用例内序号，在筛选前确定全局首个人类请求。较早用例未齐且无法确定时暂时均为 false，补齐后刷新 |

### 02 · 关注点输入

`input_id` 是本次运行唯一的行 ID。`sources` 是字符串数组，记录取出的原始材料，`missing` 是字符串数组，列出缺失的必要数据项。两者允许空数组。来源用相对于输入目录的 `文件名#JSON Pointer` 表示，数组下标从 0 开始，键中的 `/` 和 `~` 分别编码为 `~1` 和 `~0`。例如 `project.json#/data_model/relations/2` 指向共享数据模型的第三条边，`cases/UC04.json#/steps/0` 指向 UC04 的首步（不随其他用例增删而改变路径）。来源包括本次 RR 步骤，以及相应接口字段、Actor、实体、权限、认证标记、关系、约束或 SR 事件。允许额外取回之后会被过滤掉的边。

E-R 边和业务约束分开取数，各有独立 input_id，均属 relations / inter_entity。无 SR、无明确权限表及明确空表不记为缺输入，垂直越权无依据时记录 skipped。输入校验仅保留匹配的逐字段指针，如 `project.json#/interfaces/0/request_fields/1`。无匹配时仅取显式目标的实体输入约束，如 `project.json#/data_model/entities/0/field_constraints/0`，再无约束则使用通用原因。03 evidence 保留相应指针。违反输入 Schema 或跨表引用错误在 01 报告，不产出貌似成功的完整结果。02 的 `missing` 处理已通过结构校验、但无法完成特定判定的情况。

### 03 · 启用判定

| 字段 | 类型 | 定义 |
|---|---|---|
| `input_id`、`decision_id` | 字符串 | 回指唯一 02 行，本次判定的唯一 ID。一次取数允许多次判断 |
| `status` | 枚举 | `enabled` 启用，`skipped` 不适用，`missing_input` 证据不足，`error` 判定失败 |
| `explanation` | 非空字符串 | 说明实际匹配项或具体跳过原因。此时尚未生成异常场景 |
| `evidence` | JSON Pointer 数组 | 取自对应 02 的 `sources`。启用时至少有一条，已选边和被跳过的边分别记录 |
| `operation`、`targets`、`related`、`role` | 条件字段 | 见下表。跳过或缺输入时可保留能确定的目标 |

### 04 · 候选异常

仅 `enabled` 进入 04。`decision_ids` 为非空、去重的判定 ID 数组，保留同一候选的所有来源。`reason` 是已填充具体业务对象的非空异常描述。`candidate_id` 按下方合并边界元组确定性生成（在项目快照与跨轮重跑间均保持唯一稳定，不依赖 `run_id`、数组下标或随筛选范围变化的行号），便于客户侧 Agent 崩溃重跑时自动衔接上一轮已有结果。其余字段沿用上文公共约定。

| 条件字段 | 位置 | 含义及何时需要 |
|---|---|---|
| `operation`、`targets` | 03、04、07 | 字符串与非空目标数组。越权、误操作、目标对象、实体关系和业务约束命中时必填。目标形如 `Instance` 或 `Instance.name`。同一主实体的多个属性可落在一个候选内。查询统一填 R.R_list 或 R.R_detail。水平越权 out_of_scope 仅限 R.R_detail、U、D、Bind 且实体隔离 |
| `related` | 03、04、07 | 非空关联实体 ID 数组。关系异常与跨实体业务规则命中时必填，方向依据具体规则 |
| `role` | 03、04、07 | 垂直越权时记录被拒绝的角色 ID |
| `validation_source` | 04、07 | 仅 request_invalid 必填。interface 优先，缺少时取 entity，再取 generic。所有目标合为一条 |
| `checks` | 04、07 | interface、entity 必填，generic 和其他模板禁填。required、type、format、length、size、range 对应非空、去重路径数组。接口路径按原表，实体路径用 Entity.attribute。零长度下限不计入 length |
| `event_id` | 04、07 | 选中的 SR 事件 ID。数据库故障必须有。校验和认证若复用 SR 定位也保留 |

同一用例、交互、分组、关注点、模板、操作、主实体、实际关联对象、规则、被拒绝角色和数据库事件构成合并边界。相同维度合并命中属性和判定 ID。`input / request_invalid` 以请求合并，`authentication` 以项目合并。`misuse` 必须区分三个模板，修改同一对象的多个属性时各模板仍只产出一条。

**ID 计算约定。** 将下列有序数组编码为无空格的紧凑 JSON，字符串保留原 Unicode，UTF-8 编码后计算 SHA-256，取完整小写十六进制。候选加前缀 `c-`，场景加前缀 `s-`。案例中两者一一对应。

- 全局认证键为 `[project_id,"auth_failed"]`。首个请求位置调整时更新挂载位置，保留项目级 ID。
- 其他键为 `[project_id,case_id,step_id,group,concern,template_id,operation,主实体,关联实体数组,rule_id,role,数据库事件ID]`。未用字符串取空串，关联数组缺省 []，按 Unicode 码点排序去重。主实体取 targets 第一项去掉属性后缀。request_invalid 不填操作、目标、角色或数据库事件，字段详略变化不拆分 ID。
- 相同键重复命中时合并；键不同却产生同 ID 时报告冲突。相同 ID 只标识同一场景，不表示可跳过输入版本检查。

### 05 · 交互挂载

`step_id` 为原始识别步骤，`mount_step_id` 为 RR 挂载参照步骤。认证和三种误操作用请求的 response_id 作参照，slot 固定 receiver，指向人类。其余使用 step_id 本身。外部服务超时和 LLM 格式异常从预期外部响应识别。slot 只允许 sender、receiver、data、data.entity。具体组合见开发规格 §4.2。

| branch 字段 | 类型 | 规则 |
|---|---|---|
| fragment | 常量 alt | 同一主路径的各异常独立分支，保留正常分支 |
| position | 枚举 | before 用于确认及编辑退出，after 用于请求或事件后切入及收到 LLM 响应后切入，replace 用于外部超时 |
| after_step_id | 步骤 ID 或 null | before 取请求前一步，首步前为 null。after 取识别步骤或对应 SR 切点。replace 取外部调用请求。不得包含尚未发生的成功返回 |
| event_id | 条件字符串 | database_failure 必填。request_invalid 和 auth_failed 有相应 SR 事件时填，其余禁填。必须与 04 一致 |
| replaces | 条件步骤 ID | auth_failed、no_change 和 timeout 必填且等于 mount_step_id，替代原成功响应。其余禁填。before 仅参照返回方向，确认后仍可执行原操作 |

例：UC04 未改动提交的识别步骤是 s1，挂载参照为 s2，分支为 `{"fragment":"alt","position":"after","after_step_id":"s1","replaces":"s2"}`。同一请求的中途退出分支取 before，after_step_id 为 null，前缀为空。

### 06 · 后续处理

`response` 为非空提示或处理描述。`response_source` 取 `constraint` 或 `template`。`source_id` 指向原文约束 ID（如 `B5`）或响应模板 ID（如 `response.confirm_action`）。单实体或跨实体规则已有非空处理时优先取用，否则使用默认模板。`action` 表达处理语义，避免下游解析文案。

| action | 处理语义 |
|---|---|
| `confirm_action` | 高危操作执行前二次确认。确认后才执行，取消则不执行 |
| `confirm_leave` | 提示未保存。确认离开则放弃本次编辑，取消则留在编辑页 |
| `return_empty` | 返回空查询结果 |
| `stop` | 结束当前异常路径并返回对应异常提示（含未修改任何内容直接提交、校验失败、越权、重试建议等，具体见 `response`） |

### 07 · 最终场景

V2.2 根对象和单条场景均标记 `scenario_format="rr-path-v2"`。分片顶层是数组，空数组合法。[分片示例](../examples/contract/UC04.07.json) 对应 `$defs.shard`。无标识的旧文件继续只读，同轮禁止混用。详情见[步骤字典和示例](../docs/v2.2-scenario-spec.md)。

| 新字段 | 约定 |
|---|---|
| case_name | 本轮用例名 |
| trigger | condition 等于 reason，before_step_no 等于 prefix 长度加一 |
| steps | 从 1 连续编号的 rr 交互，最后一个 handling 记录系统反馈。越权附带 acting_role。无法唯一定位接收方时 receiver 为 null，recipient_status 为 unresolved |
| outcomes | stop 结束，return_empty 返回空列表，confirm_action 确认恢复或取消结束，confirm_leave 放弃或继续编辑 |


根对象含五个公共版本和运行字段、布尔值 `complete` 及 `scenarios` 数组。`complete` 表示项目清单中的全部用例和全局判定都已完成，局部排查固定为 false，不表示业务异常已穷尽。无 SR 的正常跳过不影响完整性。若 `project.json` 的 `case_order` 中仍有未落盘用例、或存在阻塞性的 `missing_input`、`error` 或缺少应有的下游记录时置假，不伪造场景。仅白名单内 horizontal/out_of_scope 因 isolated="unknown" 产生的 missing_input 为非阻塞缺口，仍允许全量发布、评审和修订。

每个场景复制 04 的候选字段、05 的 `mount_step_id / slot / branch` 和 06 的 `response / response_source / source_id / action`，只在根保留运行字段。另加唯一字符串 `scenario_id` 与有序字符串数组 `prefix`。`prefix` 在同一用例中从首步连续截取至 `branch.after_step_id`，含该步，null 对应 `[]`。它只表示异常发生前的正常路径。后续动作由 `action` 与 `response` 表达，不拼回未实际执行的成功步骤。

## 续跑清单 manifest.json

清单由算法侧维护。每轮使用与 07 相同的五个公共字段。project_revision 标记 project.json 内容版本，input_revision 标记本轮整体输入快照。每个版本由对应文件内容或不可变版本记录确定，不能仅根据文件名或时间推断。template_revision 覆盖规则与各步模板，无法定位版本变化的影响范围时从 01 重算。

| cases[] 字段 | 规定 |
|---|---|
| case_id | 按 case_order 每项恰好一行。包括尚未交付的用例 |
| case_revision | 单用例内容版本。running、done 必填，pending 省略，失败时如能读取则保留 |
| state | pending 尚未交付或本轮未选中（步骤 0，不写 case_revision 或 reused_from），running 处理中，failed 失败，done 七步完成。输入无效计 failed |
| last_completed_step | 已连续完成并校验的最大步骤号。尚无为 0，done 为 7。上游版本失效先回退到仍有效的最后一步 |
| reused_from | 可选，复用已校验产物的来源 run_id |
| error | 仅 failed 必填，含失败步骤、文件、字段位置和原因 |

例如 UC11 在 05 中断，清单记为 running、last_completed_step=4。恢复时验证 01–04 和输入版本后从 05 继续。若 UC11 输入已变，回退至 0。分片全部提交但汇总中断时，重建汇总并重新检查全局认证。示例目录为方便比对，将各用例的 01–06 按阶段合并展示。

## 联调时的跨文件检查

1. 逐文件通过 Schema 校验，再检查跨文件 ID 和语义。JSON Schema 无法判断另一文件中的 ID 是否真实存在。
2. `01 → 02` 以用例和步骤定位。`02 → 03` 用 `input_id`。`03 → 04` 用 `decision_ids` 反查。同一候选下的 `group / concern / template_id / rule_id` 一致，只有启用记录能被引用。
3. 完整运行中，04 至 07 的候选 ID 集合相同且各步内部唯一，`case_id / step_id / template_id` 沿途不变。跨表校验还应比较 `branch` 与事件位置、处理来源与规则、最终路径和 01 原顺序。
4. 在本用例按 reply_to 核对请求响应方向，校验 mount_step_id 与接收方。按 branch.after_step_id 重新截取前缀并比对，replaces 不能已在 prefix 中。事件须属于同一请求，类别和切点匹配。07 同时提供的 event_id 与 branch.event_id 值必须相同。
5. 对照项目清单检查完整性、一次全局认证及每个人类请求一次输入异常。按 §4.4 重新核对来源优先级与 checks 路径。以上均为结构化数据一致性检查，需求理解与关系分类由内网 Agent 完成。
6. [示例](../examples/contract/)展示五个用例的命中结果和部分跳过判定。`UC04/s1` 的 `no_change` 和 `unsaved_exit` 必须分别追溯到两个候选。`UC11/s1` 执行删除前的二次确认、删除后的残留异常互不串联。`UC20/s1` 中联运边仅留下跳过记录。示例是契约样本，不是执行脚本生成的评估数据。
