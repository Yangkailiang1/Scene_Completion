# 为内网工作台准备原文修订

## 1. 登记来源

在项目根目录使用 `python -m observability.run run --input datasets/<项目目录>/input`。保留打印出的运行目录名作为 RUN。每次正式审阅选定一个完整的本地运行，禁止编辑锁定基线。用 scene-evaluation 的 prepare 冻结 G。按该 Skill 抽取 E，通过 pack、merge、check-packs 交付独立异常的 G_E 判断。输入校验由脚本按用例和 RR 请求自动对齐，不按字段另行补充。

只做原文修订允许无 GT。保持 gt_complete=false，gt.jsonl 可空，独立修订命令亦可省略该文件。核对当前 RR 版本所有用例和全局规则，在确认原文异常抽取完整、所有需要人工判断的 G_E 候选已查验后，才可将 completion.json 中的 e_complete、alignment_complete 设为 true。全量复核未完成时保留 false，局部不明确的对应标 pending。现有评审有 GT 时仍按三方评审的完整性要求填写，不要覆盖旧批次。禁止将成功路径中的限制自动解释为原文已说明失败处理。

## 2. 生成 anchors.json

默认先运行下列命令之一。优先使用计时入口归档的坐标，要求 RR 原件摘要与归档一致。没有归档的运行须提供与本轮输入完全匹配的定位表。缺少定位表的旧项目仍可按下方格式手工制作。

```sh
python -m rr_revision draft --project "$PROJECT" --run "$RUN" --batch "$BATCH"
# 已发布版本使用另一条命令
python -m rr_revision draft --project "$PROJECT" --run "$RUN" --eval-id "$REV"
```

按打印路径打开 anchors.json。查看同目录 draft-report.json 的 problems，核对原文冲突、步骤、标题和建议文案。来源未变的重复运行保留已有编辑。原文已变化须重新定位并另建批次。不要自动接受建议。已发布模式文件位于 `exports/<project>/<run>/drafts/<eval_id>/`，后续 --anchors 应传对应路径。工作批次文件放在 `evaluation/data/<project_id>/<batch>/anchors.json`。用同一版本的原始 RR Markdown 和冻结 G 生成。下面是字段示意，尖括号替换为实际值。

```json
{
  "files": {
    "source/系统需求_spec.md": "<文件字节的 SHA-256>"
  },
  "cases": {
    "UC-003": {
      "file": "source/系统需求_spec.md",
      "heading": "UC-003 更新商品"
    }
  },
  "suggestions": {
    "<未改动提交的 scenario_id>": {
      "step": "R1 提交后",
      "suggested_text": "R1 提交后，商家未修改商品内容就提交时，系统提示“未修改任何内容”，本次操作结束。"
    },
    "<空列表的 scenario_id>": {
      "step": "R3",
      "conflict": "全局业务规则第 13 行和查询成功备选明确将空列表作为正常结果。"
    }
  }
}
```

- files 的键是相对该数据集目录的正斜杠路径，支持登记多份 UTF-8 Markdown。用 `hashlib.sha256(path.read_bytes()).hexdigest()` 获取原始字节摘要。只允许使用已授权的原始 RR 文件。不要登记 SR、评测答案或前一版审阅稿。
- 每个 case_id 指定对应文件和准确的 ATX 标题正文，不带 # 前缀。可选 section 指定非标准的异常小节标题。默认识别已有异常分支、异常分支、异常场景、异常流、异常流程、补充异常分支。缺小节时在本用例末尾新建。重复标题、范围交叠、未闭合围栏等问题需修正位置。文件摘要发生变化时复核 E 与锚点，创建新批次。
- 用具体 RR 步骤和分支方向定位建议，确认前置确认、未保存退出、操作后的提示及替换成功返回等切点。将真实业务步骤引用和行为写入 suggested_text，使用一行纯文本，不带列表符号、引用标记和 HTML。原件没有规定的状态码、错误码或处理细节不可臆造。归并的共用服务建议使用组内第一个 G 标识。
- 已覆盖项不需要文案。原文只覆盖部分、存在明确冲突或语义不明时登记 conflict，写清原句及位置。禁止按 GT 缺失、跨轮新增或算法核验状态决定采纳。不得向 anchors.json 另存一套匹配表。

## 3. 发布审阅稿并校验

```sh
A="evaluation/data/$PROJECT/$BATCH/anchors.json"
python -m rr_revision prepare --project "$PROJECT" --run "$RUN" --batch "$BATCH" --anchors "$A"
```

若采用已发布评审，将 --batch 和批次名换为 `--eval-id "$REV"`。两个来源只能选一个。已发布评审从冻结的评审单位和 G_E 边读取，不需要原批次重新归并。工作批次不要求发布计分。

核对命令打印目录的 manifest.json、suggestions.jsonl、changes.jsonl、changes.diff 及 review、accepted 下的原文副本。用 manifest.json 的 source_paths 把交付文件名对应回原文相对路径，兼容没有此字段的旧版。核实未采纳时 accepted 与原件逐字节一致。告知业务人员项目、运行、修订版本、建议和待核对数量。不要传出材料或自动采纳。

相同输入可重复执行。版本冲突时重新读取最新建议。若决定保存后导出中断，可在工作台重试或执行以下命令，VERSION 优先取 manifest.json 或 bundle.json 的完整 version，也可用实际修订目录名，不能自行截断。

```sh
python -m rr_revision export --project "$PROJECT" --run "$RUN" --version "$VERSION"
```
