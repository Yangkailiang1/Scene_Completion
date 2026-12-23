# 商城适配实例

在仓库根目录执行。使用临时目标可在不触碰正式输入的情况下练习中断和续接。

```sh
python datasets/mini-mall/tools/map_input.py --out scratch/mall/input --case UC-001
python skills/scene-input-mapping/scripts/validate_input.py scratch/mall/input
python datasets/mini-mall/tools/map_input.py --out scratch/mall/input --part cases
python skills/scene-input-mapping/scripts/validate_input.py scratch/mall/input
```

第一次校验应报告另外四例 pending，第二次五例通过。先看 datasets/mini-mall/tools/map_input.py，再按需读取各模块。

| 模块 | 具体映射决策 |
|---|---|
| actors.py | 结构模型 RR 用例顺序、商家和平台。已写认证失败，无角色拒绝矩阵 |
| interfaces.py | 只解析五个 RR 接口。商城请求头和 body.version 由系统填写，过滤后保留业务约束。keyword 的长度 0–30 只保留上限 30 |
| model.py | 功能树 Product 与设计规格属性，merchantId 隔离，关系表为空 |
| constraints.py | 使用正向依据定位唯一性、状态、属性关系，按操作目标转换 |
| cases.py | 从 IR 的 data_ref.fields 使用同一过滤规则生成 input_fields。更新商品保留 path.productId 和三个业务字段，删除、发布仅保留 path.productId。SysOperation 核对 SR 的 A_S2 与 A_S4 |

这里的字段名、动作编号、Product 规则只适用于该样例。适配其他项目时以其正向材料为依据。
