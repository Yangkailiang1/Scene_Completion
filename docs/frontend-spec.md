# RR 异常场景核验工作台 · 前端设计规格

本文定义 V2 页面、工作台服务、离线评审边界与验收条件。[评审与指标分册](evaluation-spec.md)与本文共同构成开发规格。当前仓库已实现[七步算法](../SPEC.md)与[数据契约](../contracts/README.md)。页面和服务的启动、验收命令见[工作台手册](workbench.md)。示例数据来自[商城验收快照](../datasets/mini-mall/baseline/20261223T075949-b1b6cc33/07_scenarios.json)。

V2.2 的场景核验、历史对比和 SSD 交互依照[用例级 SSD 规格](v2.2-use-case-ssd-spec.md)执行，覆盖本文旧版按场景绘图的约定。

## 1. 设计目标与旧版取舍

内网 Agent 负责转换、运行、重跑与分析。页面自动观察进展，用户只需看结果、做标记、把问题交给 Agent。首版不提供手动导入、启动、重跑或修复按钮。打开页面应能回答五个问题。

1. 七个步骤做到了哪里，哪些用例已有可看的结果？
2. 这条异常发生在正常路径的哪一步，系统应该怎样返回？
3. 为什么生成它，为什么另一条没有生成？
4. 哪些结果已经看过，哪些需要回到数据或算法排查？
5. 新一轮改了哪些场景，原文缺失的测试异常中还有多少没有补出来？

旧版采用 React、TypeScript、Vite。核对了本地旧版的工作区、结果页代码及交互对照、业务链路验收截图。下表给出 GitHub 旧版固定版本的对应入口，方便开发时查阅。

| 旧版观察 | V2 决定 |
|---|---|
| [应用外壳](https://github.com/Yangkailiang1/Scene_Completion/blob/eb9b42c/frontend/src/app/App.tsx)左侧是可收起的深色项目栏，顶部有工作区、最终结果、待确认等页签 | 保留项目和版本切换，主导航收敛为「运行进度」「场景核验」。待核验、存疑用预设筛选进入 |
| [执行导航](https://github.com/Yangkailiang1/Scene_Completion/blob/eb9b42c/frontend/src/features/execution/ExecutionNavigator.tsx)按状态筛任务，详情与任务联动 | 固定 7 步用矩阵对齐用例。每个单元格能打开该步记录及来源，省去通用任务依赖图 |
| [交互结果](https://github.com/Yangkailiang1/Scene_Completion/blob/eb9b42c/frontend/src/features/results/ssd/SsdResultsView.tsx)左列选交互，右侧按关注点、场景核对 E / G / GT | 保留交互定位。首屏展示本方法生成的场景、异常路径和系统返回。无评测产物时只看 G，已发布评测时按 G 场景展示 E 与 RR 系统测试 GT |
| [来源弹窗](https://github.com/Yangkailiang1/Scene_Completion/blob/eb9b42c/frontend/src/features/results/ssd/SsdSourceDialog.tsx)支持查阅依据 | 右侧就地展开证据，支持按 ID 回看 01–06。切换证据时保留当前行和滚动位置 |

首版面向内网单人核验。服务与 Agent 共享同一项目目录，浏览器通过本地页面查看。沿用浅色内容区、蓝色选中态和紧凑表格。排除客户前置抽取、在线模型、提示词和费用监控、规则编辑、多人审批。语义抽取与对齐交给内网 Agent，正式指标交给独立离线脚本。

## 2. 页面与导航

统一顶栏显示项目、运行时间及短 ID、全量或局部范围、最近同步时间。默认进入「跟随 Agent」，自动发现新输入和新一轮快照。最新活动为局部排查时，单独保留「最近完整结果」入口，禁止用局部计数覆盖全量基数。首次无快照也要展示输入准备情况。若只有锁定基线，提供只读示例入口，不能把基线当作 Agent 最新进展。

进入场景详情、编辑备注或从历史链接打开时固定当前运行，在顶栏继续更新最新进展。新结果出现时提示「新版已到达 · 查看同一场景」。返回跟随视图后自动追上最新进展。固定版本时运行选择器显示完整 ID、筛选条件、目标步骤和已发布场景数。

路由采用 hash，支持离线刷新与复制定位链接。路径段使用编码后的 ID。以下用尖括号表示变量。

- `#/projects/<project>/live` 默认跟随 Agent
- `#/projects/<project>/runs/<run>/progress?case=UC-003&stage=03`
- `#/projects/<project>/runs/<run>/scenarios?case=UC-003&step=RR-003-REQ&scenario=<id>`

进入详情、切换页签、浏览器后退保留搜索、筛选、用例、步骤和列表位置。换项目清空选择。换运行只在存在相同场景 ID 时保留定位，显示运行已切换。链接失效给出原 ID 和返回列表入口。

### 2.1 运行进度

```text
mini-mall  ▾    跟随 Agent · 输入已齐 5/5   本轮 20261223T075949-b1b6cc33 ▾    全量 · 已汇总
[运行进度]   场景核验           已完成 5/5 用例    已生成 33 条
用例搜索 ______  状态 ▾       仅看失败 □     仅看有判定问题 □

用例                 01关联  02取数  03判定  04候选  05挂载  06返回  07场景
UC-001 创建商品        ✓       ✓       ✓       ✓       ✓       ✓       5 ↗
UC-002 查询商品列表    ✓       ✓       ✓       ✓       ✓       ✓       3 ↗
UC-003 更新商品        ✓       ✓      [18]     ✓       ✓       ✓      11 ↗
UC-004 删除商品        ✓       ✓       ✓       ✓       ✓       ✓       7 ↗
UC-005 发布商品        ✓       ✓       ✓       ✓       ✓       ✓       7 ↗

UC-003 · 03 启用判定     全部 18    启用 11    跳过 7    缺输入 0    错误 0
垂直越权   角色无权操作     跳过    缺少明确的角色允许与拒绝对照     查看依据
```

- 每行一个用例，按 manifest 顺序。单元格用文字、图标和颜色区分已提交、复用、等待、失败、未选中、超出本轮范围。指向或聚焦显示行数和复用来源。07 的数字是场景数，03 的数字是判定行数，禁止混加。
- 点 01–06 在矩阵下方打开明细，默认只看业务字段，可展开 JSON。点 07 数字进入该用例的核验列表。单例 07 已提交即可查看，顶层尚未汇总时标注「分片结果」。结果为零同样可点开查看跳过依据。
- 03 单列「为什么没有生成」。逐行保留 `status / explanation / evidence`。跳过不产生虚拟场景。若本轮按模板或规则过滤，先显示过滤范围，未出现在判定表中的项标为「本轮无记录」，不能猜为跳过。
- 已失败用例保留最后可读步骤和错误原文，其他用例可继续核验。无效输入可能在 01 之前失败，此时显示「输入检查失败」。无 SR、无明确权限表的正常跳过不计失败。

### 2.2 场景核验

```text
mini-mall ▾     本轮 ▾      运行进度   [场景核验]       结果 11 / 33
搜索原因、规则、ID ____   分组 ▾  关注点 ▾  模板 ▾  核验状态 ▾  清空

用例 / RR 交互          场景列表 · 更新商品           详情 · 未修改提交
全部用例          33    用户误操作                     [异常路径] 依据  原始记录
  创建商品         5    > 未修改商品就提交              识别  RR-003-REQ
  查询商品列表     3      未保存退出                    挂载  RR-003-RES · 接收方商家
▾ 更新商品        11    输入数据异常                   商家 ── 更新商品 ──▶ 平台
  请求 · 更新商品        字段校验失败 · 4 个字段         alt 未修改任何内容
  响应 · 更新成功       目标对象异常                   商家 ◀── 提示未修改任何内容
  删除商品         7      指定商品不存在                处理  结束异常路径
  发布商品         7    …                              通过  存疑  误报  备注
```

- 默认先选用例，再按 RR 顺序展示请求与响应。列表按识别步骤 `step_id` 归属，另有「按挂载位置查看」使用 `mount_step_id`。同一场景在一种视图中只出现一次。切到响应节点时可提示另一个视角下的挂载数。
- 中栏以「分组 → 关注点 → 场景」展示，模板作为行内标签。人类输入和外部 LLM 返回虽都叫 input，筛选键包含 group。关系模板 contains、binds 留在 inter_entity 下。支持按实体、操作、规则、异常原因、返回文本和 ID 搜索。筛选在当前运行内取交集，分母为本轮已发布总数。
- 右栏默认回答「发生了什么、系统怎么返回」。展示异常原因、操作对象、四元组、切入点、预期处理与来源。完整 ID 可复制，原始 JSON 按需展开。长字段以列表展示，不截断证据正文。
- 参考桌面宽度 1440 px，左侧 240 px、中栏 380 px，详情占余宽，可拖动分隔条。小于 1100 px 收起左侧导航，详情使用抽屉。窄屏按列表、详情两页切换。矩阵可横滚并固定用例列。键盘可选择行、展开证据、切换上一条和下一条。刷新不得抢占焦点。

### 2.3 在 SSD 上核对异常分支

详情以发送方、目标系统、实际涉及的外部参与者为生命线。RR 是主路径，SR 事件只做可展开的定位注释。四元组中突出显示 `slot` 对应的发送方、接收方、数据或目标实体。操作只作上下文。图与文字路径使用同一组步骤。

1. 按 01 的 ordinal 排列交互，使用 07 的 `prefix` 画已执行的正常步骤。可展开完整主成功路径，未执行部分灰显。历史输入缺失时显示步骤 ID 和方向。
2. 单独标出识别步骤、挂载交互和实际切点。以 `branch.after_step_id` 为切点，null 表示首步之前。按 `position` 绘制 before、after、replace。存在 `replaces` 时，成功响应只出现在对照分支。
3. 在 alt 内显示 `reason` 和 `response`。按 `action` 展示结束、二次确认、确认离开、返回空列表。只有明确给出返回方向才画消息箭头，其他处理以注释表达。不得推断额外成功交互、自动重试、HTTP 状态码或回滚。

| 样例 | 核验重点 |
|---|---|
| UC-003 未修改提交 | 识别为请求，挂载在响应的 receiver。前缀只含 RR-003-REQ，以“提示未修改任何内容”替换 RR-003-RES |
| UC-003 未保存退出 | 仍参照响应接收方，切点在请求前，前缀为空。展示确认离开与取消后继续编辑 |
| UC-004 高危二次确认 | 操作执行前确认，选择取消时未执行删除 |
| UC-002 空列表 | 作为目标对象异常显示，处理为返回空列表 |
| 外部超时 | 在预期外部响应位置标出未收到响应，禁止先画实际成功返回 |

### 2.4 从场景反查依据

| 查看内容 | 关联方式 | 展示内容 |
|---|---|---|
| 07 场景 | run_id、case_id、scenario_id | 异常原因、前缀、分支、处理 |
| 06 返回、05 挂载、04 候选 | 同轮同用例 candidate_id | 处理来源和 source_id、四元组位置、模板与规则、实体及关联实体 |
| 03 判定 | 04.decision_ids 中的每个 ID | 启用理由与命中证据，多个判定逐一保留 |
| 02 关注点输入 | 03.input_id | sources 与 missing，突出显示 03 实际使用的 evidence |
| 01 交互 | step_id、mount_step_id、prefix 中各 ID | 交互方向、请求响应、操作目标、input_fields、SR 事件 ID |
| 标准输入 | 证据中的文件名和 JSON Pointer | 定位到项目表或当前用例的具体字段，显示原值和路径。可选原文来源按文本展示 |

例如[更新商品](../datasets/mini-mall/input/cases/UC-003.json)只生成一条输入异常。显示商品 ID、名称、价格和类型四个字段各自的校验维度及接口依据。标出来源是接口、实体还是通用提示。版本冲突通过独立业务规则查看。不能把整张接口表的其他字段混入本次检查。

普通运行目录默认没有标准输入副本。基线使用随附的 input，普通运行优先查找同版本留存输入。展示项目表前比较 project_revision，展示用例原文前比较 case_revision，分别由后端按现有 digest 计算。缺失或不一致时只展示已保存分片和原指针，明确提示「该版本输入不可用」。不拿新输入解释旧场景。证据断链显示缺失的文件和 ID，保留其余可读结果。

## 3. 进度和数据一致性

后端对[清单](../datasets/mini-mall/baseline/20261223T075949-b1b6cc33/manifest.json)与[检查点](../datasets/mini-mall/baseline/20261223T075949-b1b6cc33/checkpoint.json)做只读投影。UI 不重复运行规则。运行进度、结果完整性、人工核验分开计数。

| 判断依据 | 页面含义 |
|---|---|
| scope.case 指定其他用例 | 本轮未选中，保持 pending，不计入执行分母 |
| 范围内 pending | 尚无已提交步骤。可结合有版本依据的输入状态区分缺用例与等待调度，否则显示待处理 |
| last_completed_step = N | 只展示 01 至 N 的已提交结果。按 checkpoint.steps[用例][步骤].reused 区分计算与复用 |
| requested_until 小于 7 且已达到目标 | 已完成指定步骤。即使 state=running 也停止显示执行动画，后续阶段标为本轮未请求 |
| failed 或判定异常 | failed 显示清单 error。03 的 missing_input 与 error 单列问题，skipped 只说明不适用 |
| 单例 done，根 07 未发布 | 单例结果可查，项目显示未汇总。不能认定全量完成 |
| 根 07 已发布 | complete=true 表示项目完整。false 时展示本轮筛选、未交付、失败或判定问题，局部执行成功仍可为 false |

步骤进度按范围内各用例已提交的目标内步骤数之和除以「范围内用例数 × requested_until」。复用计已完成。分母为零显示无用例。步骤齐全与汇总发布各自判断。场景数以有效 07 为准，未发布前按已完成分片计临时总数，禁止叠加两处记录。

清单与检查点分别原子落盘。读取时先取清单，再读检查点和所需分片，复读清单。跨版本或缺少已提交步骤的摘要时短暂重试，仍不一致则保留上次一致视图并提示。行内容按原 digest 核对。未被清单确认的文件暂不展示。无需在每次刷新时调用全量 verify。

跟随页可见时约每 2 秒请求轻量状态，附带 ETag，未变化时返回 304。无变化或汇总结束后逐步放慢至 10 秒，继续发现下一轮。固定版本页只轮询顶栏进展。切换运行取消旧请求，页面重新可见时立即刷新。断连显示最近成功刷新时间，自动重连。外部 CLI 快照没有进程心跳，只有文件进展可观察。长时间无更新显示「暂无新进展，进程状态未知」，禁止自行标记失败。

### 3.1 自动跟随内网 Agent

首页先显示一行「前置映射 → 七步生成 → 已发布结果」，点任一段定位到相应内容。用文件事实区分三个阶段，无需用户建项目、拼文件或点击同步。

| 数据源 | 可直接显示 | 不能推断 |
|---|---|---|
| datasets 下各项目的 input/project.json、cases/*.json | 按 case_order 统计已校验、尚未交付和无效用例，列出失败原因。无项目表时显示等待共享模型 | 仅凭文件数无法知道 Agent 当前在读哪份文档 |
| 可选 mapping_report.json | 映射依据、已报告错误及缺口。与对应项目及用例摘要匹配后采用 | 报告通常在映射结束时才写入。过期报告不得覆盖实时文件状态 |
| runs 下新出现的 manifest 与 checkpoint | 通过 project_id 归属，按引擎生成的 UTC 运行时间排序。局部运行明确展示 case 和筛选条件 | 上一轮完整结果不能自动归到新输入。相同秒出现多轮时展示并列和各自 ID，不用随机后缀推断先后 |
| 07 与人工记录 | 已发布场景数、待核验、已通过、存疑、误报，以及各用例分布 | 人工标记无法代表未审查记录，也不能直接计算召回率 |

本轮输入与最近发布版本不同，显示「输入已更新，等待新结果」并保留上轮入口。若历史 run 无对应输入，仍按 project_id 列出。项目选择从服务端配置的固定目录自动发现，单项目直接进入，多项目记住上次选择。共享文件变更后重新校验，单个用例变更时只刷新受影响内容。忽略临时文件与未完成写入。

**可选的 Agent 进展文件。** 若希望在首个用例落盘前看到更细的工作进度，后续由映射 Skill 指导 Agent 原子更新 `datasets/<项目>/agent_status.json`，不放入 input、不参与算法摘要。该文件可选，缺失时仍能观察上述阶段。

```json
{
  "project_id": "mini-mall",
  "task_id": "mapping-002",
  "phase": "mapping",
  "state": "active",
  "case_id": "UC-003",
  "message": "正在核对更新商品的接口字段",
  "updated_at": "2026-12-23T07:55:10Z"
}
```

必填项目、任务、阶段、状态与 UTC 更新时间。可选 case_id、run_id 和简短说明。phase 取 mapping、generation、analysis、extract_e、extract_gt、alignment、scoring，state 取 active、waiting、failed、done。按任务与更新时间去重，关联运行时校验项目一致。active 超过 2 分钟无新报告只显示上次报告时间和内容。标明「Agent 自报」，不改变清单、算法计数和核验结论。只接收公开给核验者的进度摘要，不采集对话、推理内容或密钥。

### 3.2 多项目发现与锁定基线

- `workbench/discovery.py` 对配置的 runs 根目录做限深递归，只接受 `runs/<run_id>/manifest.json` 和 `runs/<目录名>/<run_id>/manifest.json`。始终读取清单内的 project_id、run_id，校验 run_id 等于父目录名。目录名仅用于整理。禁止把 cases 下的文件、临时目录或越界符号链接当运行。
- 以 (project_id, run_id) 建索引。两处运行摘要相同去重，内容冲突时列出冲突路径并停止自动选择，不能以后写文件覆盖。清单无效隔离展示，不拖垮其他项目。发现范围不改变 CLI 复用规则，同一项目续跑继续指向原 `--runs`。
- 从 `datasets/<项目>/baseline/index.json` 单独发现 Git 跟踪的基线。索引的 default_run_id 指向 `baseline/<run_id>/`，保留 manifest、checkpoint、cases、根 07 以及冻结的 input。核对项目、运行、版本与 SHA-256 摘要。以「黄金基线」显示，只读、按需比较，不参与最新排序、续跑、核验写入和项目总数。与本地同 ID 的副本只算一次。Git 只锁定合成或已批准的数据。
- [商城索引](../datasets/mini-mall/baseline/index.json)记录代码提交与摘要。基线升级先在 runs 生成全量、完成 verify 和人工验收，再增加版本及更新索引。历史版本保留，不允许用运行命令直接覆盖。黄金基线是已验收的算法产物，不能充当 GT。
- `runs/`、`reviews/`、`exports/`、`datasets/*/agent_status.json` 和离线评测数据保留在内网本地。当前版本在 Git 中只保留规格、算法、映射工具及受控样例。

## 4. 人工核验、漏报与归因

### 4.1 两种入口

**已生成的场景。** 详情支持通过、存疑、误报、撤销标记和备注。记录存入 `reviews/<project_id>/<run_id>/<scenario_id>.json`。字段为 version、project_id、run_id、case_id、scenario_id、content_digest、status、issue_category、note、revision、updated_at。status 为 pending、passed、uncertain、false_positive。存疑和误报可选归因，通过或撤销时归因置空。

**缺少的场景。** 在用例内选择 RR 请求或响应后点「记录漏报」，也可在 03 的 skipped 行点「标记误跳过」。即使 07 为空也保留入口。按 01 选定交互，允许预填对应规则，未定位到具体步骤时先提示选择。列表展示候选异常与漏报的独立计数，漏报不会增加算法生成量。

每个漏报存入 `reviews/<project_id>/<run_id>/missing/<id>.json`。不要求 scenario_id，不为它补造 04 或 07 行。

| 字段 | 约定 |
|---|---|
| version、id、project_id、run_id、case_id、step_id | 版本 1.0。id 为同一新建请求重试时保持不变的 UUID。校验引用同一轮 01 的用例与 RR 步骤 |
| decision_id | 可选。须指向本轮相同用例、相同步骤的 03 skipped 行，展示原 explanation 和 evidence |
| expected_group、expected_concern、expected_exception | 分组可选，期望关注点与异常描述必填。未有定义的关注点允许原文记录，不自动增加算法枚举 |
| status、issue_category、note | open 或 withdrawn。撤销保留记录但移出有效统计。补充可选归因和备注 |
| revision、updated_at | 与场景标记使用相同的修订和并发检查 |

两种记录均只写 reviews。以原子替换保存。revision 首写传 0，成功后由服务递增并记 UTC 时间，冲突返回 409 并保留草稿。备注最多 4000 字符，输入停止 600 ms 自动保存，失败可重试且不切换运行。新建漏报重试同一 ID 不重复计数。跨轮未生成项只提示可能已解决，需核实后再关闭。仅凭文字相近不自动消除。

### 4.2 问题列表

进度页、核验页共用「问题」抽屉，按误报、存疑、漏报、用例、步骤、关注点、归因筛选，显示备注、修订、来源运行与证据。未选归因归为「未归因」，不强迫猜测。点数字进入同一筛选范围，可复制给内网 Agent。工作台不自动改算法，不向外发送记录。

| issue_category | 首查位置 |
|---|---|
| mapping | 标准输入、接口路径和实体关系，回查 datasets 下本项目 tools |
| 03_applicability | 关注点启用条件、操作白名单、跳过理由 |
| 04_template | 异常模板、聚合及去重边界 |
| 05_attach | 四元组元素、挂载交互、alt 切点 |
| 06_response | 返回动作、来源和提示文案 |
| spec_ambiguous | 原始需求歧义，保留原文依据供澄清 |

### 4.3 跨轮对比与结论沿用

「场景核验」顶部增加基准选择器，默认同项目上一轮同范围已发布结果，无可比运行时建议黄金基线。可选任意历史版本或 baseline。支持「仅新增」「仅变更」「仅消失」「未变化」及「全部差异」。左侧显示基准和当前的已发布数、可比范围、输入及模板版本。比较方向固定为基准 → 当前。

`content_digest` 算法版本为 `scenario-content-v1`。仅选取场景中实际存在的下列字段，保留缺失与显式 null 的差异。沿用 [common.io.digest](../scene_completion/common/io.py) 的 UTF-8、键排序、紧凑 JSON、SHA-256 小写十六进制。targets、related、checks 各维度数组按字符串去重排序，prefix 必须保序。其余数组保持原序。文本逐字比较。排除运行元数据、scenario_id、candidate_id、decision_ids 及核验信息。

```text
case_id step_id group concern template_id rule_id operation targets related role
reason validation_source checks event_id mount_step_id slot branch action
response_source source_id response prefix
```

| 分类 | 同一项目按 scenario_id 连接 | 详情及核验 |
|---|---|---|
| added | 只在本轮 | 新场景待核验，列出新命中判定 |
| removed | 只在基准 | 开放基准完整详情与历史结论，反查本轮同 case_id、step_id 下的 03 和输入变化 |
| modified | 两边都有，摘要不同 | 按字段路径展示前后值，突出 checks、切点与处理差异，需要重审 |
| unchanged | 两边都有，摘要相同 | 可沿用上一轮结论并显示来源，可在本轮覆盖 |

- 两个全量完整快照比较全部用例，含确实增删的用例。局部、失败或未发布时只比较双方已提交且完整的共同 07 用例，并应用双方可比的交互、关注点、模板和规则筛选交集。无交集显示「不可比」。其余列为「范围外或证据不足」，不误判 removed。对不同输入版本明确标示。不同项目禁止比较。
- 对 removed 优先按同一分组、关注点、模板、规则、操作与对象找 skipped，其次列出相关候选和 01/02 差异。输入有冻结版本才比较原值，只有摘要时仅提示版本变化。若对应步骤已移除、规则 ID 已换或来源不足则说明限制。ID 改变保持新增与消失两行，允许提示可能关联。
- 展示基准与核验继承分离。当前轮首次核验时固定上一可比运行的核验版本，记录在 `reviews/<project_id>/<run_id>/inheritance.json`，存本次继承的状态、备注、归因、来源 run_id、revision、摘要和时间。只沿用同 ID、同摘要版本且 content_digest 相同的有效结论。若上一轮未保存核验，逐轮回溯同范围已发布快照，直到最近的显式记录或已冻结的继承结果。只有场景 ID 和内容摘要每轮连续一致时才沿用。显式撤销、缺摘要、场景消失或中途内容变化均阻断继承，即使后续内容恢复也需重审。局部未覆盖的用例不参与继承。
- 优先级为本轮显式记录（包括 pending 撤销）、冻结的沿用记录、默认待核验。切换对比基准、后来修改旧轮意见都不改变本轮统计。状态旁区分「本轮」「沿用」。漏报记录按原运行独立保存。沿用结论不能代替 E、GT 重新对齐。

### 4.4 工作台统计与问题摘要

`stats` 提供一轮内的描述性统计。带 project_id、run_id、scope、快照版本、核验修订和生成时间。部分结果明确标记，各阶段展示已提交用例数和缺失范围，未产出用 null，已完成零行用 0。

| 统计块 | 计算规则 |
|---|---|
| 七步漏斗 | 01 交互、02 取数、03 判定、04 候选、05 挂载、06 处理、07 场景各自的记录数。03 分 enabled、skipped、missing_input、error。各步单位不同，不推断逐步流失率 |
| 分布矩阵 | 每个已发布 scenario_id 只计一次，按 case_id × group × concern × template_id 分组。点击回到原列表 |
| 输入来源 | 仅 request_invalid 为分母，按 interface、entity、generic 显示计数和占比。可与基准比较百分点，generic 增多时定位受影响交互，不能直接认定映射错误 |
| 跳过原因 | 03 的 skipped 按 group、concern、template_id 和 explanation 原文计频次，保留 decision_id 和来源 |
| 人工核验 | N 为已发布场景，R=通过+存疑+人工误报，含有效沿用。显示 R/N 和待核验 N−R。人工通过率、存疑率、误报率分别除以 R，零分母显示不适用。分别列出本轮与沿用数 |
| 人工漏报和归因 | 有效漏报按 open 的唯一 ID 计数，单列其中有 decision_id 的误跳过数。按问题类型 × issue_category 交叉计数。漏报不进入 N 或 R，不能用人工标签代替测试集 FP、FN |

`diff` 返回双方版本、可比范围与排除项、四类总数、每个场景分类和字段差异，按 group × concern 列出两侧数量、增减与变更数。基准数=消失+变更+未变，当前数=新增+变更+未变。关注点重分类时同时显示转入、转出。

`review_digest` 每次生成一份结构化 JSON，包含元数据、有效误报、存疑、open 漏报、来源修订和按 ID 去重的记录、证据字典。普通问题串联 07→04/05/06→03→02→01，展开所有 decision_ids。误跳过以 03→02→01 为起点，无判定的漏报列出同交互可用的 01–03 记录。未生成的下游标明 absent，不拼造场景。证据包含相对文件、JSON Pointer、对应版本和原值。证据不足记录具体原因。只读核验所需路径，默认不含整份客户文件或评测集。

### 4.5 按异常场景查看三方评审

核验页增设「生成结果」「跨轮对比」「三方评审」视图。进度栏在 G 发布后可继续展示内网 Agent 的 E 抽取、GT 抽取、对齐及计分状态。没有评测产物时显示「未评估」，不阻塞 G 查看。自动选择与本轮 G 版本一致的最新已发布评审。历史评测可固定版本查阅，仅展示场景结果和相应策略版本。

```text
三方评审    用例交互 ▾     仅看未对应 □
漏报率   分子 / 分母             生成有效率   分子 / 分母
原文已有 E         方法生成 G（主行）    RR 系统测试 GT      对应依据
名称为空拒绝提交   输入校验失败          名称为空             原文已有
                                        价格超过上限         同一请求，原文已有
商品不存在         未生成                商品不存在           仅 GT，原文已有
无                 未生成                无权限               仅 GT，原文缺失
```

三方表只匹配异常场景，不提供层级切换。关注点用于生成结果筛选、数量统计与问题排查。三方表不依赖关注点标签，也不按关注点打分。

同一用例同一 RR 人类请求的输入校验失败聚合成一个场景。即使 G 为 generic、E 与 GT 涉及不同字段，也按请求匹配，参数明细仅供查看。不同请求及外部 LLM 返回分开。

一条 G 场景只占一行，单元格支持多份证据展开和回查真实失败位置。无 G 也保留 GT、独立 E 和待定位条目。展示场景漏报率、生成有效率与未评估数量，点分子分母进入对应明细。可切换「有 G 且有 GT」「仅 G」「仅 GT」，另有 E 独立项和待确认区。详细的 Agent 交付、归组规则、指标分母与手算验收见[三方评审规格](evaluation-spec.md)。人工核验反馈独立保存，由内网 Agent 复核后另发评审版本。

## 5. 项目结构与技术边界

建议采用 React + TypeScript + Vite 构建页面，Python 独立服务提供只读快照查询与核验记录写入。开发时 Vite 代理本地 API，交付时同一服务托管静态资源和 API，运行机无需安装 Node。前端资源、图标和字体均本地提供。SSD 用 HTML 与 SVG 表现有序交互，保留等价文字路径。

**服务端单独放在 workbench/。** 现有 [engine.revisions](../scene_completion/engine.py) 会扫描 scene_completion 下的 Python 文件与 contracts 下的 Schema。把页面服务和核验契约放在这两个目录外，可避免 UI 改动令算法快照失效。

下列为规划结构，保留现有算法目录。每个业务页面负责组合与状态，基础组件只负责显示。

```text
Scene_completion_v2/
├── scene_completion/                  现有七步算法与 CLI
├── contracts/                         现有算法契约
├── datasets/<project>/
│   ├── input/、tools/、source/           映射及标准输入
│   ├── baseline/index.json            锁定运行索引
│   ├── baseline/<run_id>/             只读验收快照及冻结 input/
│   └── agent_status.json              可选心跳，本地忽略
├── runs/[<project>/]<run_id>/         两种深度的本地输出
├── reviews/<project>/<run>/
│   ├── <scenario_id>.json             本轮显式标记
│   ├── inheritance.json                冻结的沿用记录
│   └── missing/<id>.json              人工漏报或误跳过
├── exports/                           可选本地问题摘要
├── evaluation/                        离线评审，禁止生成模块反向依赖
│   ├── schemas/、alignment/            评测契约、Agent 结果校验与归组
│   ├── metrics/、reports/              场景计分、三类清单
│   └── data/、results/                 内网本地数据，默认忽略
├── frontend/
│   ├── package.json、package-lock.json、vite.config.ts
│   ├── src/
│   │   ├── main.tsx
│   │   ├── app/                       顶栏、路由、项目及运行选择
│   │   ├── features/
│   │   │   ├── progress/              Agent 进展、七步矩阵、步骤明细
│   │   │   ├── scenarios/             用例导航、筛选、场景列表和详情
│   │   │   ├── trace/                 SSD 分支、四元组和证据定位
│   │   │   ├── review/                核验标记、漏报、归因和问题列表
│   │   │   ├── comparison/            跨轮场景差异和统计
│   │   │   └── evaluation/            三方证据与指标明细
│   │   ├── shared/                    API 类型、请求、轮询和通用组件
│   │   └── styles/                    布局、颜色和可访问性
│   ├── tests/                         组件与浏览器流程测试
│   └── dist/                          构建输出
├── workbench/
│   ├── __main__.py                    本地服务入口
│   ├── api.py                         路由、参数校验及错误响应
│   ├── discovery.py                   项目发现、输入交付和活动检测
│   ├── snapshots.py                   检查点一致性及已提交分片索引
│   ├── scenarios.py                    分页、筛选和统计
│   ├── trace.py                        ID 关联、版本核对及指针解析
│   ├── reviews.py                      核验、漏报、继承和冲突处理
│   ├── stats.py、diff.py               统计与内容摘要对比
│   ├── review_digest.py                问题摘要与证据拼装
│   ├── evaluation_reader.py            只读已发布的离线评测
│   ├── cli.py                          独立分析入口，与 API 共用服务
│   └── schemas/                        接口、核验记录及 Agent 状态契约
├── tests/workbench/                    API 与文件一致性测试
├── tests/evaluation/                   场景计分、证据隔离与审核样例
└── docs/                              frontend-spec.md、evaluation-spec.md
```

前端仅通过 API 访问数据。服务复用现有 FILES、digest、Schema 和指针解析规范，避免手写第二套规则。静态文件与本地服务一起交付，服务可随内网环境启动，建议入口 `python -m workbench --root .`，由部署方配置。浏览器打开固定地址即可观察后续任务。

### 5.1 最小接口

统一前缀 `/api/v1`，表中 R 代表 `/projects/{project_id}/runs/{run_id}`。所有列表默认按原清单、步骤和场景顺序，基于稳定 ID 定位，分页默认 50 条。详情和原始记录延迟加载。

| 方法及路径 | 主要返回内容 |
|---|---|
| GET /projects | project_id、输入状态、最近活动与最近完整运行 ID |
| GET /projects/{project_id}/live | 输入交付计数、映射问题、可选 Agent 自报、最新运行与最新完整结果、同步时间 |
| GET /projects/{project_id}/runs | 各轮范围、目标阶段、提交进度、发布状态及结果数 |
| GET R/progress | scope、requested_until、complete（未汇总为 null）、逐用例状态、逐步复用标记、问题与核验统计 |
| GET R/cases/{case_id}/stages/{01…07} | 当前阶段已提交记录、总数和分页。03 支持 status 筛选 |
| GET R/scenarios | 支持 case_id、step_id、视角、group、concern、template_id、status、q 筛选。返回总数、匹配数、场景摘要和标记 |
| GET R/scenarios/{scenario_id} | 07 场景、当前核验记录与同 ID 的历史记录摘要 |
| GET R/scenarios/{scenario_id}/trace | 关联的 01–06 行、命中证据、输入可用性及断链提示 |
| PUT R/scenarios/{scenario_id}/review | 只接收 status、issue_category、note、revision，服务端校验并写入内容摘要和新版本 |

接口以现有版本和 ID 为准，复用旧分片时在本轮内追溯。未知资源返回 404，阶段尚未提交或修订冲突返回 409，无效参数返回 422。错误携带 code、message 与相关 ID，避免返回机器绝对路径。限制同源访问，默认仅监听本机回环地址。只在已发现项目、运行与场景中解析 ID，拒绝越界路径及符号链接逃逸。全程按纯文本渲染需求、异常和备注。

### 5.2 核验与多轮分析接口

沿用 R 前缀。运行选择值支持普通 run_id、`baseline`（索引默认项）或 `baseline:<run_id>`。后端按索引解析引用，不接受任意文件路径。所有统计和查询返回本次实际使用的版本及范围。写请求仅针对本地普通运行。

| 方法及路径 | 输入与输出 |
|---|---|
| GET /projects/{project_id}/baselines | 基线版本、默认项、验证状态及来源提交 |
| GET R/missing | 按 case_id、step_id、decision_id、status、issue_category 查询漏报 |
| PUT R/missing/{id} | 按 §4.1 新增、修订、撤销或恢复，返回完整记录及新 revision |
| GET R/issues | 合并误报、存疑、漏报，支持类型、归因和位置筛选，返回核验上下文 |
| GET R/stats | 七步统计、分布、输入来源、跳过频次和人工核验摘要 |
| GET R/diff?base=baseline | R 为当前，base 为基准。可按四类变更、用例和关注点查询。removed 提供基准详情和本轮排查线索 |
| GET R/review_digest | 返回同一修订时点的整份问题摘要，含证据字典和未解析原因，默认不分页 |
| GET R/evaluations | 属于该 G 的离线评审版本、来源版本、阶段进度、可用性 |
| GET R/evaluations/{eval_id}/rows | 按用例、RR 交互、三类清单、未决状态和计分集合查询场景行及原始引用 |
| GET R/evaluations/{eval_id}/metrics | 直接返回 missing_exception_miss_rate 和 generation_validity 两个场景指标对象，含分子分母、未评估原因及下钻键。未发布时只显示进度 |

内网 Agent 通过独立入口读取与页面同一组结果。下列为拟实现命令契约，当前不可执行。常规分析由 Agent 自动调用，页面无启动按钮。

```sh
python -m workbench.cli stats --project mini-mall --run RUN_ID
python -m workbench.cli diff --project mini-mall --base baseline --run RUN_ID
python -m workbench.cli diff --project mini-mall --base OLD_RUN_ID --run NEW_RUN_ID
python -m workbench.cli review_digest --project mini-mall --run RUN_ID --out exports/issues.json
```

命令默认向 stdout 输出一个 UTF-8 JSON 对象，诊断写 stderr。可选 --out 使用原子写入，禁止覆盖算法、基线和评测来源。退出码 0 表示成功，1 表示无法校验或读写，2 表示来源未就绪或无可比范围。API 与 CLI 共用读取及统计函数，不相互调用命令行。

## 6. 验收用例

| 操作 | 可核对的结果 |
|---|---|
| Agent 逐个写入五个用例，随后执行七步 | 页面无需手动刷新，从已交付 1/5 更新到 5/5。首个用例发布后可先核验。新一轮开始后跟随页自动切换 |
| 打开[商城基线](acceptance.md) | 5 个用例共 33 条，依次为 5、3、11、7、7。按组为人类 7、数据 21、内部 5。03 共 90 条判定，启用 33，跳过 57 |
| 点 UC-003 的 03，再查垂直越权 | 18 条判定，11 条启用，7 条跳过。垂直越权显示“缺少明确的角色允许与拒绝对照”，能打开权限表依据 |
| 依次查看 UC-003 未修改提交与未保存退出 | 同一挂载参照，切点和前缀不同。用户提交前退出时没有已执行的更新请求 |
| 核对 UC-003 输入校验与版本规则 | 输入校验仅一条，四项业务字段可逐个反查，版本冲突单列，认证头和幂等键不出现于输入校验 |
| Agent 只排查 UC-003 至 04 | 目标进度 4/4，其余四例未选中。04 候选不记作 07 场景。仍能打开前次完整的 33 条结果 |
| Agent 重跑 UC-003 到 07 | 显示局部运行 11 条，完整性为 false，单例执行可成功。复用步骤和新执行步骤可区分 |
| 从空白核验记录为三条场景各打一个不同标记 | 已核验 3/33，待核验 30。刷新后保留，Agent 可按场景 ID 定位备注。修改前后 runs 文件摘要相同 |
| 编辑时产生新版，或同一条备注在另一个标签页被保存 | 保持当前运行和草稿，提示新版或写入冲突。同 ID 且摘要一致的场景可沿用核验结论，摘要变更则待核验 |
| 输入已变化、证据缺失、清单更新或服务断连 | 不展示错版依据，不清空上次视图，状态恢复后自动同步 |
| 使用[契约样例](../examples/contract/)以及[外部调用测试](../tests/test_pipeline.py)中的 test_external_alt_and_sr_cut 分别产生运行 | 覆盖外部超时、LLM 输入异常、紧密关系和实体间业务约束。能从一条场景追溯全部判定依据 |

### 多轮迭代专项验收

| 用例 | 通过条件 |
|---|---|
| 平铺和两级运行目录、同 ID 重复、错误目录名 | 正确按清单归属，重复去重，冲突提示，基线不抢占实时进度 |
| 旧版 A、B、C，新版 B、C、D。B 只变 decision_ids，C 更改 response | 四类各 1。B 沿用，C 重审，A 可查旧详情和当前跳过证据，D 待核验。切换基准不改统计 |
| 仅重跑 UC-003，其他用例没有本轮 07 | 其他用例均列范围外，不报消失。仅完成 04 时不能给出 07 差异结论 |
| 在 UC-003 垂直越权 skipped 行登记漏报 | 记录定位到 03→02→01，可撤销，问题数增减，场景总数保持 33。跨用例 decision_id 被拒绝 |
| 用商城基线校对 stats | 七步依次为 10、45、90、33、33、33、33。输入来源 interface 为 5/5。无人工标记时人工比率不适用 |
| 页面和 CLI 读取同一修订 | stats、diff、review_digest 内容一致。核验包无伪造分支，输入变动后无错版证据 |
| 按[三方计分样例](evaluation-spec.md)复算 | 场景漏报率为 1/2，生成有效率为 2/3。无 GT 显示未评估 |
| 同一修改交互生成未修改提交和未保存退出，测试仅验证退出 | 两条场景分行，仅退出命中。E 和 GT 无关注点标签也可匹配 |
| 同一请求有多条字段测试，G 只有通用输入校验失败 | 显示一行并展开全部证据。计分一次，页面无关注点匹配入口 |

开发顺序为 workbench、frontend、evaluation。每一步确保算法 CLI、原有回归测试和基线校验继续通过。
