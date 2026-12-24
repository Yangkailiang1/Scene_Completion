# 工作台运行与交付

## 启动

项目使用 Python 3.12 以上版本。在已激活的项目虚拟环境中执行以下命令。

```sh
python -m pip install -r requirements-workbench.txt
python -m workbench
```

打开 [本地工作台](http://127.0.0.1:8765)。可用 `--port` 指定其他端口。默认以代码所在项目为根目录，传 `python -m workbench --root .` 则从当前目录读取数据、前端构建和核验记录。服务仅监听本机，使用一个进程。内网 Agent 和工作台需要共享同一份项目目录。浏览器不执行算法。

ZIP 带有 frontend/dist。Git 检出后首次启动前需要先构建静态资源。

```sh
cd frontend
npm ci
npm test
npm run build
cd ..
```

开发时可在另一个终端进入 frontend 运行 npm run dev，代理目标为 8765。前端依赖只用于开发和构建。离线机器可提前准备 Python 依赖包，使用 pip 的 --no-index 和 --find-links 选项安装。

## 跟随与核验

- Agent 按[映射说明](../skills/scene-input-mapping/SKILL.md)准备标准输入并执行七步命令。没有本地运行时可以查看默认黄金基线，基线只读。需要本地商城运行时由 Agent 执行 `python -m scene_completion.cli run`。
- 运行进度页自动跟随，选一个历史版本或进入核验页后固定当前轮。新版本到达时可切回最新进展。无心跳时页面只能确认文件进展。Agent 自报样例见[工作台规格](frontend-spec.md#31-自动跟随内网-agent)。
- 点矩阵的 03 查看跳过与缺输入，点击 07 进入单条场景。按识别或挂载交互筛选。在核验栏标记通过、存疑、误报或撤销。首次保存时冻结沿用版本。冲突时保留草稿并核对最新记录。
- 在 01、03 跳过项、指定交互或仅 GT 行记录漏报。问题抽屉支持修订、撤销和恢复。核验只写入 reviews，备份时保留此目录。跨轮比较用独立选择器，未完成用例不判为消失。
- 三方评审读取[离线评测 Skill](../skills/scene-evaluation/SKILL.md)发布的记录。评审版本绑定冻结的 G。两项比例为相对于所交付证据的场景指标。未评估、部分结果和不适用应分别解读。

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
