# 工作台运行与交付

## 启动

项目使用 Python 3.12 以上版本。在已激活的项目虚拟环境中执行以下命令。

```sh
python -m pip install -r requirements-workbench.txt
python -m workbench
```

打开 [本地工作台](http://127.0.0.1:8765)。可用 `--port` 指定其他端口。默认以代码所在项目为根目录，传 `python -m workbench --root .` 则从当前目录读取数据、前端构建和核验记录。服务仅监听本机，使用一个进程。内网 Agent 和工作台需要共享同一份项目目录。浏览器不执行算法。

Git 分支及 ZIP 都带有 frontend/dist。以下命令仅用于联网开发机修改前端后的重新构建。

```sh
cd frontend
npm ci
npm test
npm run build
cd ..
```

开发时可在另一个终端进入 frontend 运行 npm run dev，代理目标为 8765。前端依赖只用于开发和构建。离线机器可提前准备 Python 依赖包，使用 pip 的 --no-index 和 --find-links 选项安装。

## 跟随与核验

- Agent 按[映射说明](../skills/scene-input-mapping/SKILL.md)准备标准输入并执行七步命令。没有本地运行时可以查看默认黄金基线，基线只读。需要本地商城运行时由 Agent 执行 `python -m observability.run run`。
- 运行进度页自动跟随，选一个历史版本或进入核验页后固定当前轮。新版本到达时可切回最新进展。无心跳时页面只能确认文件进展。Agent 自报样例见[工作台规格](frontend-spec.md#31-自动跟随内网-agent)。
- 点矩阵的 03 查看跳过与缺输入，点击 07 进入用例全图。按识别或挂载交互筛选。在核验栏标记通过、存疑、误报或撤销。首次保存时冻结沿用版本。冲突时保留草稿并核对最新记录。
- 在 01、03 跳过项、指定交互或仅 GT 行记录漏报。问题抽屉支持修订、撤销和恢复。核验只写入 reviews，备份时保留此目录。跨轮比较用独立选择器，未完成用例不判为消失。
- 三方评审读取[离线评测 Skill](../skills/scene-evaluation/SKILL.md)发布的记录。评审版本绑定冻结的 G。两项比例为相对于所交付证据的场景指标。未评估、部分结果和不适用应分别解读。

## 用例 SSD

选择 UC-003，点“目标实体 · 商品”查看 7 条异常。点击左侧异常展开一个 alt，右侧依次列出已执行步骤、条件、系统处理和结果。未执行消息只作对照。点击交互正文检查 03，Esc 收起分支。全项目搜索按用例和场景定位。跨轮对比可只看有变化的用例，消失的场景在基准图中只读查看。

以 `R=/api/v1/projects/{pid}/runs/{ref}` 为前缀，GET R/progress 返回每例的 scenario_count、pending_count。GET R/cases/{cid}/ssd 取已提交 01 和同版名称，返回 actors、entities、interactions、source_status、stage_07_ready 和 published。只有本轮已校验的原文定位表能提供 step_label。GET R/scenarios 和 GET R/diff 可带 compact=true。GET R/scenarios/{sid} 的 scenario 是原记录，display 是统一文字路径。旧版没有同版输入时仅显示有依据的信息，跨轮无法确认的路径不沿用核验。

## Agent 分析命令

以实际运行 ID 替换 RUN。命令返回 JSON。项目内自定义输出只写 exports 下的 JSON 文件。

```sh
python -m workbench.cli stats --project mini-mall --run "$RUN"
python -m workbench.cli diff --project mini-mall --base baseline --run "$RUN"
python -m workbench.cli review_digest --project mini-mall --run "$RUN" --out exports/issues.json
```

问题摘要带有证据原值，留在内网处理。原输入已变更且没有对应冻结版本时只提供引用和错误，不能把新输入解释为旧运行依据。

## 验证

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
ruff check .
ruff format --check .
python -m pip install playwright
python -m playwright install chromium
python -m frontend.smoke
```

端到端测试需先构建前端。可设置 CHROMIUM 指向已有浏览器可执行文件。测试使用临时目录和独立证据，不改本地运行或正式评测。

## 七步耗时
默认使用 `python -m observability.run run`。支持原入口的全部命令、筛选项和退出码，独立运行脚本及旧快照无计时时标记未采集。启动前失败记录保存在 `telemetry/_attempts/`。本地运行在 `telemetry/<project>/<run>/` 保存计时。步骤 0 是用例缓存查找，步骤 1–7 是实际生成与校验，写文件等开销独立于步骤耗时。展开「执行耗时」可选历史运行，比较时请注意运行范围和复用比例。复用格点击查看原始耗时，后者不计入本轮。

## 原文修订

由 Agent 按[原文定位说明](../skills/scene-evaluation/references/rr-revision.md)准备建议集。进入「原文修订」，选择用例，在中栏查看新增位置，右栏微调文案后接受，或拒绝、恢复待定。可从场景详情直接定位。通过、存疑、误报依旧只影响算法核验。待核对项需补齐来源或澄清业务规则，不能强制接受。历史版本只读。

点击「下载本版文档」获取带标记的审阅稿、仅含接受项的采纳稿和差异。决定在 `reviews/<project>/<run>/rr/`，对应版本的文档在 `exports/<project>/<run>/rr/<短版本>/<短发布号>/`。导出失败时保留决定，重试成功后再下载。备份应同时保留源文件、评审批次、运行、决定和交付目录。

Windows 下直接打开命令输出目录里的 review 或 accepted。两个短目录默认各用 8 位摘要，碰撞时延长。过深的原文会使用短文件名，请按 manifest.json 的 source_paths 查原文相对路径。工作台显示原文名，下载使用短名。历史长目录仍可读取。旧版因 WinError 206 只写出 bundle.json 时，用原来的完整版本号重试导出即可。若仓库所在目录本身就接近资源管理器的路径上限，可以在工作台直接下载到较短的本地目录。

API 沿用运行前缀 `/api/v1/projects/{project}/runs/{run}`。GET /timing 提供本轮和各用例计时。GET /rr-revisions 返回版本列表与最新统计。以 /rr-revisions/{version} 为前缀，GET /cases/{case_id} 读取原文、证据和决定，PUT /suggestions/{id} 提交 status、revision、suggestion_digest 及可选 edited_text 和 note，冲突返回 409。GET /exports 获取当前发布清单，附加 release 和 file 查询参数下载指定文件。POST /exports 用于重试。接口只监听本机，不向公网暴露。
