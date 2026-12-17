# Agent Takeover Guide (`Scene_Completion`)

本项目支持由 OpenCode 等自主编码 Agent 接管执行 **RR 系统级异常场景补全**流水线。

## 核心入口
- **主 Skill**：`.opencode/skills/rr-exception-completion/SKILL.md`（同步镜像见 `.agents/skills/rr-exception-completion/SKILL.md`）
- **冻结输入契约 Schema**：`src/scene_completion/workflow/rr_single/schemas/rr-single-v2.schema.json`（兼容已有 v1 输入），见 `docs/reference/rr-single-v2.md`
- **标准化流水线 CLI**：`tools/rr_single_pipeline.py`
- **基准三层 Spec 样例**：`datasets/food-delivery/输入文件/`（`RR_系统需求_spec.md`、`SR_系统细化_spec.md`、`AR_架构接口_spec.md`）
- **仓库既有工程约束**：执行任何代码修改或回归前请先阅读 `CLAUDE.md`，不要修改历史 `.cac/**/*.md` 与 `domain/prompts/**/*.md`。

## 快速接管流程
1. 阅读 `.opencode/skills/rr-exception-completion/SKILL.md`。
2. 按冻结 Schema 从需求原文整理 `project.json`、`cases/<case_id>/case.json`、`cases/<case_id>/existing.json` 并执行 `validate`。
3. 调用 `python tools/rr_single_pipeline.py run ...` 生成 `01–07` 全阶段产物并发布到工作台。
4. 启动 `python serve.py --port 8769 --data-dir <data_dir>` 在前端核验每步数据结构与最终 E/G 对照结果。
