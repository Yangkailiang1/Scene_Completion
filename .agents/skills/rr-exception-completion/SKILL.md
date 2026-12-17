---
name: rr-exception-completion
description: Extract frozen rr-single-v1 input contracts from RR/SR/AR specs, run the algorithm-first + ecnu-max exception completion pipeline (G generation + E diff), and publish all 00->07 artifacts to the visual workbench.
---

# RR 系统级异常场景补全（OpenCode 接管 Skill）

## 职责边界（务必遵守）

本工作流严格划分为两半：

1. **上游 / Agent 侧职责（你当前接管的前置步骤）**
   - 阅读原始需求文档（RR / SR / AR Spec）。
   - 按照冻结的 `rr-single-v1` JSON Schema（`src/scene_completion/workflow/rr_single/schemas/rr-single-v1.schema.json`）提取并组装 3 个标准文件：
     - `<input_dir>/project.json`：RR 系统边界（恰好 1 个 `system`，外部人与外部系统为 `external_actor` / `external_service`，内部模块标记为 `internal_component`）与原文定位 `sources[]`。
     - `<input_dir>/cases/<case_id>/case.json`：仅包含**正向主成功流** `steps[]`（保留 `interaction` 与内部 `action`）、`controls[]`（保留 `loop` 与 `item_dependency: sequential|independent`、`atomic`）、`state_machines[]`、`operation_effects[]`（按执行顺序标明 `scope: local|external` 和 `reversible: true|false`）、按需 `decision_tables[]` 以及正向统一处理 `context[]`。
     - `<input_dir>/cases/<case_id>/existing.json`（可选）：原文已写的异常分支 `E`。**严禁将 `E` 混入 `case.json` 的正向字段或 `context` 中！**
   - 复制原始 `*_spec.md` 文件到 `<input_dir>/specs/` 以便前端弹窗按行号溯源。
   - **禁止**把 `internal_component` 放进 `interaction` 的 `sender`/`receiver`；**禁止**引入测试逆向 GT。

2. **平台本体职责（算法优先 + 受控 `ecnu-max`）**
   - 平台只消费通过严格 `validate` 校验的冻结输入目录，依次生成：
     - `01-facts.json`：算法抽取约束/状态/效果/循环 + `ecnu-max` 补充未结构化正向规则
     - `02-anchors.json`：纯算法复用外部返回或派生 `derived_return` / `expected_return`
     - `03-concerns.json`：纯算法证据门控挂载 `A1/A2/D/O1/O2` + 维度激活自检表 `audit_matrix`
     - `04-causes.json`：纯算法展开触发原因 + `loop` 首项/中项变体
     - `05-paths.json`：纯算法计算失败前已提交效果（`committed_effects_before_failure` 与 `failure_impact_level`）+ `ecnu-max` 推导四要素处理（受外部不可逆安全约束护栏保护）
     - `06-generated.json`：纯算法四要素归并 + 7 文件 SHA-256 冻结 `G`
     - `07-diff.json`：冻结 `G` 与 `existing.json`（`E`）逐原因对照（`covered` / `partial` / `new_candidate` / `unmatched_exception_ids`，不含 GT）

---

## 标准执行步骤

### Step 1：构造并校验冻结输入目录

若直接由你阅读原文构造，请按 Schema 写入 `<input_dir>/project.json`、`cases/<case_id>/case.json`、`cases/<case_id>/existing.json`；或者对标准三层 Spec 目录先运行抽取器：

```sh
python tools/rr_single_pipeline.py extract-from-spec \
  --spec-dir datasets/food-delivery/输入文件 \
  --case UC-ORDER-PAY \
  --out-dir OUTPUT/food-delivery-input \
  --mode ecnu-max \
  --env-file /Users/yangkailiang/Documents/数据集评估/Scene_Completion/.env
```

然后**必须**执行严格校验（返回码 `0` 且 `valid: true` 才允许进入下一步；若报错按返回的 `file` 与 JSON `path` 修复后重试）：

```sh
python tools/rr_single_pipeline.py validate \
  --input-dir OUTPUT/food-delivery-input \
  --case UC-ORDER-PAY
```

### Step 2：启动平台执行全流程（`01→07`）并发布到前端工作台

```sh
python tools/rr_single_pipeline.py run \
  --input-dir OUTPUT/food-delivery-input \
  --case UC-ORDER-PAY \
  --out-dir OUTPUT/food-delivery-run \
  --mode ecnu-max \
  --env-file /Users/yangkailiang/Documents/数据集评估/Scene_Completion/.env \
  --data-dir OUTPUT/rr-single-demo \
  --name "外卖点餐 RR 异常场景补全"
```

- 离线快速回归或零模型验证时，把 `--mode ecnu-max` 改为 `--mode rule-only` 即可。
- 如需单独重跑某一阶段，可调用子命令 `facts`、`anchors`、`concerns`、`causes`、`paths`、`generate`、`diff`、`publish`。

### Step 3：启动前端工作台展示全阶段数据结构与最终结果

```sh
python serve.py --port 8769 --data-dir OUTPUT/rr-single-demo
```

打开 `http://127.0.0.1:8769/?results=<project_id>` 即可切换查看：
- **全流程阶段数据（00→07）**：每一步的结构化表格、状态机/效果顺序/失败现场残留/激活自检表/E-G 差异，以及原始 JSON 数据结构；
- **最终结果与时序图**：主成功流与补全异常返回分支的时序图、关注点层、场景层以及原文行号弹窗溯源。

---

## 质量红线检查

- 未经用户明确授权不要调用付费模型；严禁将 `.env`、密钥、账本或 `OUTPUT/` 提交到 Git。
- 当 `failure_impact_level == "external_irreversible"`（如微信支付已扣款后本地更新状态失败），严禁生成“回滚扣款”或“引导重新支付”的处理建议。
- `01–06` 生成过程严禁读取 `existing.json`；替换 `existing.json` 后重跑 `diff`，`06-generated.json` 的 SHA-256 必须保持完全不变。
