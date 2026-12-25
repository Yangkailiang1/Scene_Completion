---
name: scene-evaluation
description: 在 Scene_completion_v2 中独立抽取需求异常 E 和 RR 系统测试 GT，按冻结的 G 异常场景定位、匹配、核算漏报率与生成有效率。适用于三方评审、更新证据或复核已有计分。
---

# 三方场景评审

**Windows 内网便携包** 先读 README_WINDOWS.txt。以下所有示例中的 python 统一替换为 .\runtime\python\python.exe -X utf8，在解压后的项目根目录执行。严禁安装 Node、使用系统 Python 或联网装包。

在 V2 项目根目录执行。先读 docs/evaluation-spec.md、evaluation/schemas 下的三份契约。按用例交付，保留来源版本、定位和原义。允许通过 datasets 下的 agent_status.json 报告进度，勿放原文、密钥或评测答案。

## 固定生成版本

先让七步算法发布 G，再准备独立批次。原文、GT、历史指标与人工意见均不得进入生成或映射输入。用实际 ID 替换示例变量。只做基线对比时可用 baseline，项目正式报告选择完整快照。

```sh
python -m evaluation.cli prepare --project "$PROJECT" --run "$RUN" --batch "$BATCH"
```

批次位于 evaluation/data 下的项目子目录。重复 prepare 不覆盖已填证据。冻结后不得修改 frozen.json。换运行时用新的批次。

## 先独立抽取，再查看 G

1. 使用隔离上下文只读 RR 需求原文。把明确的失败条件和处理写入 e.jsonl，缺失处理写“原文未说明”。正常字段定义、成功步骤不能代替异常。
2. 换独立上下文，只从 RR 系统测试提取 gt.jsonl。必须保存 test_id 与测试出处，正常前置步骤只作定位。不要按 G 裁剪任何一方的范围。
3. 两份来源齐备后读 frozen.json 的 interactions，回填 case_id 和 step_id。保留 refs 和原始证据，定位到响应也可以。未定位、语义不清的项标 pending 并写 reason，范围外标 excluded 并写理由。按稳定 id 原子替换文件，续跑时先读原文件，不重复追加。
4. 同一原句包含多个独立失败时拆分 id，共用 source_id。多份证据描述同一独立失败时，同一请求内指定相同 unit_id。单字段合规问题或笼统参数错误填 input_validation，不填 unit_id。唯一性、对象状态、跨字段关系、关联对象、互斥、目标缺失、权限失败、外部模型返回异常均作为 independent。泛称“提交失败”无法归类时保留 pending。

示例仅说明格式，不要拷贝为真实证据。

```jsonl
{"id":"e-1","source_id":"rr-7","case_id":"UC-003","step_id":"RR-003-REQ","kind":"input_validation","condition":"名称过长","expected":"提示输入错误","refs":["RR-v2.md#L75"]}
{"id":"t-2","source_id":"suite-4","test_id":"TC-208","case_id":"UC-003","step_id":"RR-003-RES","kind":"independent","condition":"名称已存在","expected":"拒绝提交","refs":["tests-v3.xlsx#更新!B27:F27"]}
```

## 判断并发布

```sh
python -m evaluation.cli pack --project "$PROJECT" --batch "$BATCH"
# 按下方规则交付 decisions 后，每个包合并一次
python -m evaluation.cli merge --project "$PROJECT" --batch "$BATCH" --pack "$PACK_ID"
python -m evaluation.cli check-packs --project "$PROJECT" --batch "$BATCH"
# 全集核对通过并确认 completion 后
python -m evaluation.cli validate --project "$PROJECT" --batch "$BATCH"
python -m evaluation.cli score --project "$PROJECT" --batch "$BATCH" --eval-id "$REV"
```

- 默认先 pack，原 candidates 保留用于核对。先定好 service_groups 和来源证据。按批次下 packs/manifest.json 的 packs 字典取 PACK_ID 和 path。读取 cases 下对应包及 cross_case.json（若有），每个三元数组依次为 pair、left_id、right_id。只从同一批次 packs/units.json 按渠道、ID 取所需条目。同一正文只需传一次。manifest 中的 automatic 不交给 Agent。
- 在 packs/decisions/<PACK_ID>.jsonl 按下方单行格式为每个独立候选写一项。临时写完再原子改名。合并后等值重跑安全，漏项在 check-packs 返回 2 并列出剩余数量。格式错误或冲突返回 1，按提示修正。pending 复判须递增 revision，已确认结论变更须新建批次。禁止把未审项默认判为 none。
- 新批次可给 pack 加 `--reuse-batch 上一批次`，仅复用同项目、范围、内容、上下文和分组未变的已确认项。读取本批次 matches.jsonl 跳过已复用的键。变动、未确认或新候选独立复审。任何输入改变均需新批次，勿编辑旧包。
- candidates 对输入校验仅列出同一用例同一请求的自动对应。独立场景会列出同一用例内所有候选，检查用户可见的失败是否来自另一交互中的外部调用。跨用例的全局认证或共用服务超时，在 E、GT 原始证据的 failure_subtype 分别标 auth_failed 或 timeout。任一端有相应标记即可列入跨用例候选，仍需确认语义与服务身份。G 端用 scenario_id，E、GT 端用归并后的 id。关注点不参与匹配。输入失败的 automatic 对应由脚本独立建立，即使 G 是 generic、字段完全不同或不存在 G 也不要手写或否决输入边。
- 对其他场景核对失败对象、条件、方向和处理，分别确认 G_E、GT_G、GT_E。不能凭同一 G 断定原文已覆盖测试。补查跨步骤和共享服务、全局认证，保留仅 E、仅 GT 的场景。把确认对应的 full、明确不同的 none 和待核对的 pending 经 merge 合入 matches.jsonl。evidence_refs 使用来源成员 refs 中的原值。例子如下。

```json
{"pair":"GT_G","left_id":"t-2","right_id":"s-替换为实际场景ID","status":"full","reason":"同一商家修改商品名称时与已有商品重名","evidence_refs":["tests-v3.xlsx#更新!B27:F27"],"revision":1}
```

- completion.json 的 e_complete、gt_complete、alignment_complete 分别确认两份来源已穷尽和剩余配对已检查。只有完成核查才设为 true。无资料保留 false，不能以空文件假装原文无异常。共用服务去重仅在确认相同服务和故障时提供 service_groups，每组写 identity、reason、members（至少两个不同 G，首个 G 为计分代表）。修订时可填 parent_eval_id。
- 先 validate 核查待定位、分母、排除项和两项指标。按需再次核对证据后 score 发布新版本，禁止覆盖旧版本。输出只放 evaluation/results，工作台自动发现。汇报项目、运行、批次、版本、两项分数及分子分母、待确认项、证据缺口和对应路径。

## RR 原文修订交付

用户要求在原文里展示补充场景时，接着执行 [Markdown 修订交付](references/rr-revision.md)。只做 E 对齐时允许无 GT，必须实际检查完 G_E，禁止伪造 GT。制作审阅稿后由业务人员决定，Agent 不替人接受。原件、G 与原核验结论保持不变。

## V2.2

V2.2 的 07 每条场景有 steps、trigger、outcomes。只按 scenario_id 计一次，确认与取消不拆分。使用新批次冻结 G。分包仍传精简语义，有疑问再按 ID 回看冻结场景。原文建议只写具体分叉条件及处理，不重复粘贴正常路径。
