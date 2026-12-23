# RR 异常场景补全 V2

从前置模型映射出一份项目共享表和按用例拆分的 RR/SR 输入，再用七个本地步骤补全 RR 异常。生成阶段只读取标准输入，无需大模型、网络服务或旧项目代码。

[本次验收](docs/acceptance.md) · [33 条输出](datasets/mini-mall/baseline/20261223T075949-b1b6cc33/07_scenarios.json) · [开发规格](SPEC.md) · [字段字典](contracts/README.md) · [逐步排查](docs/debugging.md) · [前端核验工作台设计](docs/frontend-spec.md) · [客户映射 Skill](skills/scene-input-mapping/SKILL.md)

## 首次运行

在项目根目录执行，使用 Python 3.12 或更高版本。当前工作区已创建 .venv，其他机器重新创建环境。内网安装可将 pip 参数改为 `--no-index --find-links <对应平台的离线包目录>`。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python datasets/mini-mall/tools/map_input.py
python -m scene_completion.cli validate
python -m scene_completion.cli run
python -m scene_completion.cli verify --input datasets/mini-mall/baseline/20261223T075949-b1b6cc33/input --snapshot datasets/mini-mall/baseline/20261223T075949-b1b6cc33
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
python -m scene_completion.cli run --input /path/to/customer/input --runs runs/customer
```

商城专用工具支持 `--source`、`--out`、`--case UC-003` 或 `--part actors|interfaces|model|constraints|cases`。第一次单例映射会建立全部共享表并保留完整用例清单。已有用例转换失败时，旧文件改为 .invalid，避免陈旧结果参与生成。修复来源后重跑指定用例。共享输入发生实质变化后建议重跑全部映射。

## 结果与续跑

默认写入 `runs/<run_id>/`，多项目可指定 `--runs runs/customer`，生成 `runs/customer/<run_id>/`。同一项目续跑时保持相同的 `--runs`。CLI 仅在指定根目录查找可复用分片，规划中的工作台同时发现这两层，按清单内 project_id 归属。

`runs/` 只存本机输出。[商城黄金基线](datasets/mini-mall/baseline/index.json)锁定了当时的标准输入、算法提交、38 份快照文件和校验摘要，供回归对比。运行时不要把 baseline 设为输出目录。算法版本变化后，用索引记录的代码版本复核旧基线，当前算法另起一轮比较。

每轮写入独立的 runs 子目录。manifest.json 记录每个用例状态，checkpoint.json 记录执行范围、步骤版本、校验摘要和复用状态。cases 下的 01–06 为 JSONL，单用例 07 为场景数组。根目录 07_scenarios.json 汇总有效用例，complete 表明项目是否完整处理。

全量与单用例运行可互相复用同一用例的有效分片。关注点、交互、模板和规则筛选需一致。较新的浅层快照不会阻断向前查找，`--fresh` 忽略缓存。程序不会向旧结果追加。未映射的用例保留 pending，其他有效用例可以先运行。校验及运行命令退出码 0 表示指定工作完成，1 表示出错，2 表示缺少预期用例。局部排查的 complete 固定为 false。

## 测试

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
ruff check scene_completion tests skills datasets/mini-mall/tools
```

当前实现覆盖七步推理、数据契约与前置适配。前端核验工作台已形成[设计规格](docs/frontend-spec.md)，尚未实现。[三方评审](docs/evaluation-spec.md)规划在独立离线模块，只按异常场景对齐 E、G 与 GT，计算场景漏报率和生成有效率。生成阶段不接触 E / GT 评测数据，不进行联合交易推理或在线模型调用。
