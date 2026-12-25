# RR 异常场景补全 V2

从前置模型映射出一份项目共享表和按用例拆分的 RR/SR 输入，再用七个本地步骤补全 RR 异常。生成阶段只读取标准输入，无需大模型、网络服务或旧项目代码。

[本次验收](docs/acceptance.md) · [33 条输出](datasets/mini-mall/baseline/20261225T064740-4fc28e0d/07_scenarios.json) · [开发规格](SPEC.md) · [字段字典](contracts/README.md) · [逐步排查](docs/debugging.md) · [前端核验工作台设计](docs/frontend-spec.md) · [客户映射 Skill](skills/scene-input-mapping/SKILL.md)

Windows 用户若遇到旧版 RR 导出报 WinError 206，可在工作台重试导出，沿用已保存的业务决定。新版使用短目录，路径与原文的对应关系见[交付说明](docs/workbench.md)。

## Windows x64 内网交付

客户下载 GitHub Release 的 **Scene_completion_v2-win64-offline.zip**，解压至短路径，双击 start_workbench.bat，打开 http://127.0.0.1:8765/ 。包内有 Python 3.12.10、预装依赖、离线 wheels 和前端静态文件。内网 Agent 只使用 `.\runtime\python\python.exe -X utf8`，严禁安装 Node 或联网装包。详见 [Windows 操作手册](README_WINDOWS.txt)。

Scene_completion_v2.zip 是不含运行时的源码包，同样带有已构建前端。两份包都从已提交的 Git 版本生成。发行维护流程见[构建与验收](docs/windows-bundle.md)。

## V2.2 完整场景与用例 SSD

新版 [07 场景](docs/v2.2-scenario-spec.md) 自带步骤、触发条件、反馈与可选结果。打开「场景核验」选择用例，在[完整 SSD](docs/v2.2-use-case-ssd-spec.md)上点击挂载标记筛选异常，或从左侧异常直接定位分支。对比模式支持查看基准中已消失的用例。历史快照无需重跑即可浏览。

## 核验工作台

Git 分支和两种 ZIP 均已包含前端。以下命令仅供使用自备 Python 的联网开发环境安装和启动。

```sh
python -m pip install -r requirements-workbench.txt
python -m workbench
```

打开 [本地工作台](http://127.0.0.1:8765)。无本地运行时可查看只读基线，Agent 运行后可跟随进度、核对分支、记录问题和对比历史。运行说明及接口见[工作台手册](docs/workbench.md)和[前端规格](docs/frontend-spec.md)。

三方评审先生成 G，再按[评测 Skill](skills/scene-evaluation/SKILL.md)独立抽取原文 E 和 RR 系统测试 GT。离线脚本只匹配异常场景，计算[场景漏报率及生成有效率](docs/evaluation-spec.md)。没有测试证据时显示未评估。

生成默认使用 `python -m observability.run run`。运行进度矩阵展示每步耗时，可展开比较历史运行。原文修订先按[内网 Agent 指引](skills/scene-evaluation/references/rr-revision.md)复用 E 和 G_E，支持无 GT。业务人员在原文旁修改、接受或拒绝建议，工作台保留原件并输出 Markdown 副本。详见[计时和原文修订规格](docs/timing-rr-revision-spec.md)。

## V2.1 原文追溯和评审

详见[输入、追溯及 CLI 契约](docs/v2.1-input-trace-spec.md)。归属不明确的实体填 `isolated: "unknown"`。白名单内的水平越权记为非阻塞缺口。生成时由计时入口将定位表与引用原件归档到本地 provenance_snapshots。历史核验使用当轮版本。

评审按 [评测 Skill](skills/scene-evaluation/SKILL.md) 依次执行 pack、merge、check-packs，核对完成后再 validate、score。用 [draft](skills/scene-evaluation/references/rr-revision.md) 制作初稿，Agent 复核文案后 prepare。无 GT 可单独准备 RR 审阅稿。

## 首次运行

在项目根目录执行，使用 Python 3.12 或更高版本。当前工作区已创建 .venv，其他机器重新创建环境。内网安装可将 pip 参数改为 `--no-index --find-links <对应平台的离线包目录>`。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python datasets/mini-mall/tools/map_input.py
python -m scene_completion.cli validate
python -m provenance.cli validate --project mini-mall
python -m observability.run run
python -m scene_completion.cli verify --input datasets/mini-mall/baseline/20261225T064740-4fc28e0d/input --snapshot datasets/mini-mall/baseline/20261225T064740-4fc28e0d
```

最后一条使用锁定输入复核随项目交付的基线。复核本次运行请用 `python -m scene_completion.cli verify --snapshot <run 打印的目录>`，自定义输入时还需指定原来的 `--input`。默认输入是 datasets/mini-mall/input。项目从源码目录运行，无需全局安装。Windows PowerShell 用 `.\.venv\Scripts\Activate.ps1` 激活环境。

## 适配客户数据

1. 将整个项目交给内网 Agent，提供 [Skill](skills/scene-input-mapping/SKILL.md) 以及客户原始目录。若客户端只发现已安装 Skill，可将 skills/scene-input-mapping 复制到其技能目录，保留项目根路径供工具引用。
2. 每个客户单独维护 datasets 下的映射脚本。工具将共享模型写到 project.json、用例写到 cases 目录，映射依据保存在输入包之外。参考 [商城映射报告](datasets/mini-mall/mapping_report.json) 和 [商城工具](datasets/mini-mall/tools/)。
3. 每次人类请求用 `input_fields` 标明用户填写或选择的业务字段，例如[更新商品](datasets/mini-mall/input/cases/UC-003.json)。接口表只保留业务约束，剔除认证头、自动幂等键与系统版本号。旧请求省略该字段时沿用接口全部业务约束。
4. 客户输入通过同一校验入口后直接运行。校验工具与核心算法共用 contracts，不需要复制 Schema。

```sh
python skills/scene-input-mapping/scripts/inventory.py /path/to/customer/source
python skills/scene-input-mapping/scripts/validate_input.py /path/to/customer/input
python -m observability.run run --input /path/to/customer/input --runs runs/customer
```

商城专用工具支持 `--source`、`--out`、`--case UC-003` 或 `--part actors|interfaces|model|constraints|cases`。第一次单例映射会建立全部共享表并保留完整用例清单。已有用例转换失败时，旧文件改为 .invalid，避免陈旧结果参与生成。修复来源后重跑指定用例。共享输入发生实质变化后建议重跑全部映射。

## 结果与续跑

默认写入 `runs/<run_id>/`，多项目可指定 `--runs runs/customer`，生成 `runs/customer/<run_id>/`。同一项目续跑时保持相同的 `--runs`。CLI 仅在指定根目录查找可复用分片，工作台同时发现这两层，按清单内 project_id 归属。

`runs/` 只存本机输出。[商城黄金基线](datasets/mini-mall/baseline/index.json)锁定了当时的标准输入、算法提交、38 份快照文件和校验摘要，供回归对比。运行时不要把 baseline 设为输出目录。算法版本变化后，用索引记录的代码版本复核旧基线，当前算法另起一轮比较。

每轮写入独立的 runs 子目录。manifest.json 记录每个用例状态，checkpoint.json 记录执行范围、步骤版本、校验摘要和复用状态。cases 下的 01–06 为 JSONL，单用例 07 为场景数组。根目录 07_scenarios.json 汇总有效用例，complete 表明项目是否完整处理。

全量与单用例运行可互相复用同一用例的有效分片。关注点、交互、模板和规则筛选需一致。较新的浅层快照不会阻断向前查找，`--fresh` 忽略缓存。程序不会向旧结果追加。未映射的用例保留 pending，其他有效用例可以先运行。校验及运行命令退出码 0 表示指定工作完成，1 表示出错，2 表示缺少预期用例。局部排查的 complete 固定为 false。

## 测试

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
ruff check .
ruff format --check .
```

生成阶段不接触 E / GT 评测数据，不进行联合交易推理或在线模型调用。
