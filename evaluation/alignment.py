"""Agent judgments and deterministic aggregation. No field matching or concern keys."""

from collections import defaultdict
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator

from scene_completion.common.io import digest, index, read, require


@cache
def schema(key):
    return Draft202012Validator(read(Path(__file__).parent / "schemas" / (key + ".schema.json")))


def check(key, value):
    err = next(schema(key).iter_errors(value), None)
    if err:
        raise ValueError(f"{key} {err.json_path}: {err.message[:200]}")


def freeze(s):
    require(s.output is not None and not s.stale, "请选择已发布的 G")
    interactions = [r for cid in s.cases for r in s.rows(cid, 1)]
    return dict(
        project_id=s.project,
        run_id=s.id,
        ref=s.ref,
        g_revision=digest(s.output),
        input_revision=s.manifest["input_revision"],
        template_revision=s.manifest["template_revision"],
        scope=s.scope,
        complete=s.output["complete"],
        interactions=interactions,
        scenarios=s.scenarios,
    )


def locate(frozen, channel, raw, pending):
    steps = {(r["case_id"], r["step_id"]): r for r in frozen["interactions"]}
    grouped = {}
    index(raw)
    for x in raw:
        check("fact", x)
        if channel == "GT":
            require(x.get("test_id"), "GT 缺少测试记录 ID")
        cid = x.get("case_id")
        step = steps.get((cid, x.get("step_id")))
        if x["kind"] in ("pending", "excluded") or not step:
            reason = x.get("reason") or ("RR 交互未定位" if not step else None)
            require(reason, "待确认或排除需要原因")
            pending.append(
                dict(
                    channel=channel,
                    member=x,
                    case_id=cid,
                    status="excluded" if x["kind"] == "excluded" else "pending",
                    reason=reason,
                )
            )
            continue
        request = step["request_id"]
        validation = x["kind"] == "input_validation"
        if validation:
            require("unit_id" not in x, "输入校验按请求自动归组")
        uid = (
            channel + "-" + digest([cid, request, "input"]) if validation else x.get("unit_id", x["id"])
        )
        unit = grouped.setdefault(
            uid,
            dict(
                id=uid,
                channel=channel,
                case_id=cid,
                step_id=step["step_id"],
                request_step_id=request,
                kind=x["kind"],
                condition="输入校验失败" if validation else x["condition"],
                expected=x["expected"],
                members=[],
            ),
        )
        require(
            (cid, request, x["kind"]) == (unit["case_id"], unit["request_step_id"], unit["kind"]),
            "同一来源单位不可跨交互或类别",
        )
        unit["members"].append(x)
    return grouped


def prepare_units(frozen, e, gt, config):
    check("completion", config)
    pending = []
    steps = {(x["case_id"], x["step_id"]): x for x in frozen["interactions"]}
    units = {"G": {}, "E": locate(frozen, "E", e, pending), "GT": locate(frozen, "GT", gt, pending)}
    for row in frozen["scenarios"]:
        step = steps[row["case_id"], row["step_id"]]
        sid = row["scenario_id"]
        units["G"][sid] = row | dict(
            request_step_id=step["request_id"],
            kind="input_validation" if row["template_id"] == "request_invalid" else "independent",
        )
    return units, pending


def location(r):
    return (r["case_id"], r["request_step_id"])


def cross_case(unit):
    shared = ("auth_failed", "timeout")
    return (
        unit.get("template_id") in shared
        or unit.get("failure_subtype") in shared
        or any(member.get("failure_subtype") in shared for member in unit.get("members", []))
    )


def candidates(units, *, automatic_only=False):
    """Offer independent pairs for Agent review. Only input failures auto-match."""
    for pair in ("G_E", "GT_G", "GT_E"):
        left, right = pair.split("_")
        by_request = defaultdict(list)
        by_case = defaultdict(list)
        shared = []
        independent = []
        for j, y in units[right].items():
            if y["kind"] == "input_validation":
                by_request[location(y)].append(j)
            elif not automatic_only and y["kind"] == "independent":
                by_case[y["case_id"]].append(j)
                independent.append(j)
                if cross_case(y):
                    shared.append(j)
        for i, x in units[left].items():
            if x["kind"] == "input_validation":
                for j in by_request[location(x)]:
                    yield dict(pair=pair, left_id=i, right_id=j, automatic=True)
            elif not automatic_only and x["kind"] == "independent":
                for j in by_case[x["case_id"]]:
                    yield dict(pair=pair, left_id=i, right_id=j, automatic=False)
                # Either endpoint can carry the global authentication or service evidence.
                for j in independent if cross_case(x) else shared:
                    if units[right][j]["case_id"] != x["case_id"]:
                        yield dict(pair=pair, left_id=i, right_id=j, automatic=False)


def align(units, edges, pending):
    result = {}

    def add(r):
        key = (r["pair"], r["left_id"], r["right_id"])
        require(key not in result, f"重复或矛盾的对应关系 {key}")
        edge = dict(id="link-" + digest(key), origin="agent", revision=1) | r
        result[key] = edge
        if r["status"] == "pending":
            pending.append(edge)

    for x in candidates(units, automatic_only=True):
        del x["automatic"]
        left, right = x["pair"].split("_")
        a, b = units[left][x["left_id"]], units[right][x["right_id"]]
        refs = [ref for row in (a, b) for m in row.get("members", []) for ref in m["refs"]]
        add(
            x
            | dict(
                origin="rr-request-v1",
                status="full",
                reason="同一用例同一 RR 请求的输入校验失败",
                evidence_refs=sorted(set(refs)),
            )
        )
    for x in edges:
        check("edge", x)
        lhs, rhs = x["pair"].split("_")
        a, b = units[lhs].get(x["left_id"]), units[rhs].get(x["right_id"])
        require(a and b, "匹配端点不存在或未定位")
        require(
            a["kind"] != "input_validation" and b["kind"] != "input_validation",
            "输入校验的对应由脚本决定",
        )
        if a["case_id"] != b["case_id"] and x["status"] == "full":
            require(
                cross_case(a) or cross_case(b),
                "跨用例对应仅限全局认证或共用服务",
            )
        refs = {ref for row in (a, b) for m in row.get("members", []) for ref in m["refs"]}
        require(set(x["evidence_refs"]) <= refs, "对应依据不是来源证据")
        add(x)
    # An E and GT related to the same G still need their own judgment.
    originals = defaultdict(set)
    for edge in result.values():
        if edge["pair"] == "G_E" and edge["status"] == "full":
            originals[edge["left_id"]].add(edge["right_id"])
    for edge in list(result.values()):
        if edge["pair"] != "GT_G" or edge["status"] != "full":
            continue
        tid = edge["left_id"]
        for eid in sorted(originals[edge["right_id"]]):
            if ("GT_E", tid, eid) not in result:
                add(
                    dict(
                        pair="GT_E",
                        left_id=tid,
                        right_id=eid,
                        origin="validator",
                        status="pending",
                        reason="需独立确认测试与原文是否同一失败",
                        evidence_refs=edge["evidence_refs"],
                    )
                )
    return list(result.values())
