# 逐步排查与扩展

所有命令从项目根目录运行。以下命令使用默认商城输入。改用客户目录时，在每条命令中使用相同的 --input、--runs 和筛选参数。

## 用例和步骤

```sh
python -m scene_completion.cli run
python -m scene_completion.cli run --step 2
python scene_completion/steps/04_build_candidates/run.py --case UC-003
python -m scene_completion.cli run --case UC-003 --from-step 5
python -m scene_completion.cli run --case UC-003 --interaction RR-003-REQ --concern misuse
python -m scene_completion.cli run --template request_invalid
python -m scene_completion.cli run --rule business.version_check
```

独立 run.py 与 --step N 等价。仅 01 可从零开始。02–07 要求已有上一阶段的可用分片，缺失时执行 --until N 补齐上游。--from-step N 会复核上游版本，必要时先补齐失效步骤。全量和 --case 可复用相同用例的分片。若最新快照只跑到 02，排查 04 或 06 时会继续查找更早且上游完整的快照。同一前缀来自同一轮。未选中用例保持 pending 和步骤 0。关注点、交互、模板或规则筛选改变后需重新准备上游。--interaction 按识别步骤筛选，需同时指定用例。--template 与 --rule 筛选第 03 步之后的结果。外部调用异常使用预期返回步骤 ID。

## 核对输入校验

先对照 01 的 `input_fields` 与接口表。02 的 `sources` 和 03 的 `evidence` 应逐项指向命中字段。04 的 `validation_source` 显示选用的来源。以 UC-004 为例，用户只选择商品，`checks` 中只应有 `path.productId`。版本冲突另查 `business.version_check`。

## 沿同一条异常定位

以更新商品的未修改提交为例。先打开[最终输出](../datasets/mini-mall/baseline/20261225T042443-83668dcd/07_scenarios.json)，搜索 no_change 和 UC-003。进入[该用例的运行目录](../datasets/mini-mall/baseline/20261225T042443-83668dcd/cases/UC-003/)。

| 步骤 | 排查字段 | 正常结果 |
|---|---|---|
| 01 | step_id、operations、response_id | RR-003-REQ 的 U 保留三个属性目标，配对 RR-003-RES |
| 02 | input_id、sources | human / misuse 指向本用例步骤及参与者 |
| 03 | decision_id、status、explanation | no_change 与 unsaved_exit 分别启用，confirm_action 跳过 |
| 04 | decision_ids、candidate_id、targets | 多属性归并为一个 Product 未修改候选 |
| 05 | mount_step_id、slot、branch | 挂在 RR-003-RES 的 receiver，alt 替代成功返回 |
| 06 | source_id、action、response | response.no_change、stop，提示未修改任何内容 |
| 07 | prefix、scenario_id | 仅保留 RR-003-REQ，不先执行成功返回 |

查漏时先定位首个产生错误的文件。输入错误回到项目映射工具，取数错误查 02，操作范围查 concerns 和 03，异常原因查 templates/exceptions 和 04，时序查 05，提示查 templates/responses 和 06，最终拼接查 07。更改规则时同时更新契约和测试。

## 基线与本地运行

[锁定快照](../datasets/mini-mall/baseline/20261225T042443-83668dcd/)保留原 run_id。使用其 input 子目录和索引中的代码版本执行 verify。工作台的跨目录发现与 CLI 的上游复用是两件事。全新检出没有本地缓存，先执行全流程或 `--until`，再在相同的 `--runs` 下单步排查。不要修改基线来修复本地运行。

## 恢复与验证

- 运行被中断后，保持输入与筛选范围并再次执行 run。每一步先写临时文件并原子改名，再提交清单。最后完成步骤之后的文件不能当成已提交结果。
- 完整输入未变时复用已校验分片。单个用例版本变化重算该例。共享模型变化重算全项目，响应模板变化从 06 开始。汇总从当前有效分片重建。较早用例尚未交付时暂缓确定全局认证位置。
- verify 按当前源码和输入重新执行对应步骤，逐项比较中间结果及汇总，代码或输入变更后应新建运行。复核历史运行需要对应版本。
- 失败记录见 manifest.json 的 error。优先修复引用和映射，禁止把空文件视作无异常证据。零命中的正常步骤允许空 JSONL。
- 01–06 输出携带 run_id，跨轮比较业务结果用 scenario_id 和 07 的 scenarios 数组。相同 ID 不意味着输入版本相同。
