"""Build a standard input package from the mini-mall positive models."""

import argparse
import sys
from pathlib import Path

# Embeddable Python isolates sys.path and omits the script's directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import actors
import cases
import constraints
import interfaces
import locations
import model

from scene_completion.common.io import digest, read, require, write
from scene_completion.common.model import Project, inspect
from scene_completion.common.paths import io_path, resolved

HERE = Path(__file__).resolve().parent
PARTS = {"actors": actors, "interfaces": interfaces, "model": model, "constraints": constraints}
SOURCES = {
    "actors": ["structure_model_fusion/RR/structure_model.json"],
    "interfaces": ["api_extraction.json#apis (RR)"],
    "model": ["功能树.json", "系统需求_spec.md#全局业务规则", "功能设计_spec.md#业务实体属性及存储约束"],
    "constraints": ["功能设计_spec.md#Product", "功能设计_spec.md#S4"],
    "cases": [
        "行为模型/Product/<用例>/SSD.json#SC_MAIN",
        "SysOperation.json#main",
        "behaviour/IR/main_success.json",
        "behaviour/SR/main_success.json",
        "功能树.json",
        "structure_model_fusion/SR/structure_model.json",
    ],
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=HERE.parent / "source")
    p.add_argument("--out", type=Path, default=HERE.parent / "input")
    p.add_argument("--part", choices=[*PARTS, "cases", "all"], default="all")
    p.add_argument("--case", help="只写一个用例，首次运行同时生成共享表")
    opts = p.parse_args()
    root = opts.source
    out = opts.out
    require(not resolved(out).is_relative_to(resolved(root)), "输入产物须与来源分离")
    shared = out / "project.json"
    require(not opts.case or opts.part in ("all", "cases"), "--case 只能用于用例转换")
    project = read(shared) if io_path(shared).exists() and (opts.case or opts.part != "all") else {}
    if not project or (opts.part == "all" and not opts.case):
        project = {}
        for tool in PARTS.values():
            project.update(tool.extract(root))
    elif opts.part in PARTS:
        require(not opts.case, "--case 请单独使用")
        project.update(PARTS[opts.part].extract(root))
    model_index = Project(project)
    require(not opts.case or opts.case in project["case_order"], "用例不在清单中")
    if not io_path(shared).exists() or not opts.case:
        write(shared, project)
    failures = {}
    if opts.part in ("all", "cases"):
        for cid in [opts.case] if opts.case else model_index.order:
            dest = out / "cases" / f"{cid}.json"
            try:
                case = cases.extract(root, project, cid)
                model_index.check_case(cid, case)
                try:
                    previous = read(dest) if io_path(dest).exists() else None
                except ValueError:
                    previous = None
                if previous != case:
                    write(dest, case)
            except (KeyError, ValueError, StopIteration, IndexError, OSError) as e:
                failures[cid] = f"{type(e).__name__} {e}"
                if io_path(dest).exists():
                    io_path(dest).replace(io_path(dest.with_suffix(".invalid")))
    _, valid, errors, revisions = inspect(out)
    failures.update(errors)
    report = dict(
        project_id=project["project_id"],
        project_revision=digest(project),
        sources=SOURCES,
        case_revisions=revisions,
        case_order=model_index.order,
        complete=len(valid) == len(model_index.order) and not failures,
        pending=[c for c in model_index.order if c not in valid and c not in failures],
        errors=failures,
        policies=[
            "仅主成功路径，RR 结构中的已有认证异常只用于全局标记",
            "无明确角色权限矩阵，跳过垂直越权",
            "Product 按商家隔离，未识别到业务实体间紧密关系",
            "S2 分解认证与校验，S4 只映射一次数据库事件，S7 不引入返回字段校验",
            "RR 交互按 IR 的 data_ref.fields 取业务输入，保留所选商品 ID，过滤自动请求头和版本号",
            "接口参数采用同一过滤范围，省略零长度下限，保留有效上限",
            "V2 将空列表计入异常",
            "旧项目幂等重放与联合操作超出首版范围",
        ],
        rule_sources={r["id"]: r["source"] for r in project["constraints"]},
    )
    locations.save(root, out, project, [opts.case] if opts.case in valid else valid)
    write(out.parent / "mapping_report.json", report)
    print(f"{out}: {len(valid)}/{len(model_index.order)}")
    if failures:
        raise SystemExit(str(failures))


if __name__ == "__main__":
    main()
