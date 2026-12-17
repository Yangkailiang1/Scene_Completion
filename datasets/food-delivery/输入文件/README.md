# 外卖点餐三层需求 Spec 数据集（`food-delivery`）

本目录为 `rr-single-v1` 流水线提供贴近日常生活的三层需求基准样例（用例 `UC-ORDER-PAY 购物车提交订单并支付`）：

| 文件 | 层级 | 作用 |
|---|---|---|
| `RR_系统需求_spec.md` | RR | 系统边界（外部 Actor：顾客、微信支付）、主成功流 `S1–S8`、显式约束与 3 条原文已有异常 `E1–E3` |
| `SR_系统细化_spec.md` | SR | 内部模块职责、实体状态转换表（Coupon/Order/MenuItem）、操作契约与效果顺序表（含本地可回滚 vs 外部不可逆）、循环控制与优惠优先级决策表 |
| `AR_架构接口_spec.md` | AR | 对外接口 Schema、外部微信支付调用与超时契约、数据库表与事务边界 |

## 端到端运行方式

1. **过渡期 Agent 抽取（从三层 Spec 生成冻结输入 `project.json` / `case.json` / `existing.json`）并校验**：
```sh
python tools/rr_single_pipeline.py extract-from-spec \
  --spec-dir datasets/food-delivery/输入文件 \
  --case UC-ORDER-PAY \
  --out-dir OUTPUT/food-delivery-input \
  --mode ecnu-max \
  --env-file /Users/yangkailiang/Documents/数据集评估/Scene_Completion/.env
```

2. **平台流水线执行（`01-facts` → `07-diff`）并发布到前端工作台**：
```sh
python tools/rr_single_pipeline.py run \
  --input-dir OUTPUT/food-delivery-input \
  --case UC-ORDER-PAY \
  --out-dir OUTPUT/food-delivery-run \
  --mode ecnu-max \
  --env-file /Users/yangkailiang/Documents/数据集评估/Scene_Completion/.env \
  --data-dir OUTPUT/rr-single-demo \
  --name "外卖点餐 RR 异常场景补全（ecnu-max）"
```

3. **启动工作台查看全流程数据结构与最终结果**：
```sh
python serve.py --port 8769 --data-dir OUTPUT/rr-single-demo
```
