---
name: scene-input-mapping
description: 将客户已有 RR/SR、SSD、接口表、实体及业务规则映射为 Scene_completion_v2 输入。用于新增客户数据集、编写项目专用转换工具、校验或续接分用例交付。适用于内网 Agent，避免将项目专用知识写入异常生成算法。
---

# 映射客户输入

**Windows 内网便携包** 先读 README_WINDOWS.txt。以下所有示例中的 python 统一替换为 .\runtime\python\python.exe -X utf8，在解压后的项目根目录执行。严禁安装 Node、使用系统 Python 或联网装包。

与 Scene_completion_v2 项目一起使用。先定位项目根目录（包含 SPEC.md 和 contracts/），从该目录执行下列命令。独立安装 Skill 时给脚本传入实际路径，校验工具支持 `--repo`。

1. 运行 `python skills/scene-input-mapping/scripts/inventory.py <原始目录>`。先列出可用材料和缺口。工具仅列文件名，不读取评测答案。为当前项目明确正向材料白名单。外部材料逐个按原始字节只读复制到 `datasets/<项目>/source/`，校验 SHA-256，拒绝越界及符号链接。不得整体复制含测试答案的目录。中间 JSON 优先，证据不足可回查正向 RR/SR 规格。已有异常仅用于确认项目是否已写认证失败。禁止把评估集、历史输出、异常答案当作规则材料。
2. 阅读 `contracts/project.schema.json`、`contracts/case.schema.json` 和 [映射要点](references/mapping.md)。建立稳定的项目、用例、参与者、实体、接口与步骤 ID 映射。保留来源路径、记录位置以及无法判断的字段。先列出完整的 case_order。缺用户归属证据时 isolated 填字符串 "unknown"，明确共享才填 false。
3. 在 `datasets/<项目>/tools/` 编写项目专用转换脚本。参考 [商城实例](references/mini-mall.md)。分离参与者、接口、实体、业务约束和逐用例转换。核实每次人类请求的 input_fields，只保留用户填写或选择的业务字段。接口表同步排除自动传输参数和认证头。语义判断形成有依据的显式映射，重复运行时复用这些规则。不得在核心七步里加入输入文件名判断、中文关键词猜测或客户专属分支。
4. 输出 `input/project.json`，随后逐用例校验并原子提交 `input/cases/<id>.json`，不覆盖有效的其他用例。将来源、待处理清单、错误及决策保存在输入目录外的 mapping_report.json。共享表变更后重新校验全部已交付用例。
5. 按 [定位表契约](../../docs/v2.1-input-trace-spec.md) 写入同名 `provenance/project.json` 和 `provenance/cases/<id>.json`。先搬运已核实的行号，表格用 sheet 或 locator 加 cell_range，不造行号。检查 `python -m provenance.cli validate --project <项目>` 的四类统计。失效来源先修复，合法 gap 可继续。运行 `python skills/scene-input-mapping/scripts/validate_input.py datasets/<项目>/input`。退出码 1 时按文件和字段修复映射，2 表示仍有未交付用例，允许先跑已完成部分。若关键映射的证据冲突，报告具体缺口，不猜测。只为缺失或错误的用例重跑映射。
6. 交付转换命令、输入目录、报告及通过校验的用例数。需要验证异常生成时再调用 `python -m observability.run run --input datasets/<项目>/input`，用 `verify --snapshot <运行目录>` 复核。保持算法契约独立于映射工具。

## 向工作台报告进度

运行目录和输入文件会自动发现。可按 docs/frontend-spec.md §3.1 的结构，原子更新 datasets 下项目目录的 agent_status.json，放在 input 之外。状态只包含可公开给核验者的任务、阶段、进度、时间和简短说明，勿传入原始文档、密钥或内部对话。完成后写 done，失败时写 failed 并指出待修复的文件。评测阶段另用 scene-evaluation。

## V2.2

V2.2 的新字段全部在 07 派生。保持输入契约不变，核对用例名、参与者名称和角色、实体名称及 RR 步骤正文。原文确有步骤标签时在 /steps/{i} 的 source_refs 写 step_label。不要从序号猜标签。
