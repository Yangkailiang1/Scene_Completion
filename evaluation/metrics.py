"""Count scene IDs. Never infer a negative from an unfinished assessment."""

from collections import defaultdict

from scene_completion.common.io import require


def calculate(units, edges, pending, config, complete):
    g, e, t = units["G"], units["E"], units["GT"]
    inc = defaultdict(list)
    links = defaultdict(set)
    uncertain = defaultdict(set)
    for edge in edges:
        a, b = edge["pair"].split("_")
        x, y = (a, edge["left_id"]), (b, edge["right_id"])
        inc[x].append(edge)
        inc[y].append(edge)
        if edge["status"] == "full":
            links[x, b].add(y[1])
            links[y, a].add(x[1])
        elif edge["status"] == "pending":
            uncertain[edge["pair"]].update([x, y])
    grouped = {}
    seen = set()
    for group in config.get("service_groups", []):
        ids = group["members"]
        require(
            len(ids) > 1
            and not seen.intersection(ids)
            and all(g.get(i, {}).get("template_id") == "timeout" for i in ids),
            "共用服务必须为独立且已确认同一服务的超时场景",
        )
        grouped[ids[0]] = ids
        seen.update(ids)
    rows = []
    sets = {k: [] for k in "AVHM"}
    unresolved = [r for r in pending if r["status"] == "pending"]

    def ready(channel, cid):
        return (
            complete
            and config["alignment_complete"]
            and config[channel.lower() + "_complete"]
            and not any(
                r.get("channel") == channel and r.get("case_id") in (None, cid) for r in unresolved
            )
        )

    def absent_e(tid):
        if links[("GT", tid), "E"]:
            return False
        if not ready("E", t[tid]["case_id"]) or ("GT", tid) in uncertain["GT_E"]:
            return None
        return True

    def row(kind, gs, es, ts, keys, why=None):
        members = [(k, i) for k, ids in [("G", gs), ("E", sorted(es)), ("GT", sorted(ts))] for i in ids]
        anchor, ident = members[0]
        value = units[anchor][ident]
        relations = {x["id"]: x for m in members for x in inc[m]}
        for k in keys:
            sets[k].append(ident)
        rows.append(
            dict(
                id=anchor + "/" + ident,
                category=kind,
                case_id=value["case_id"],
                step_id=value["step_id"],
                sets=list(keys) + (["HM"] if "H" in keys or "M" in keys else []),
                status="pending" if why else "confirmed",
                reason=why,
                matches=list(relations.values()),
                g=[g[gs[0]]] if gs else [],
                service_members=gs if len(gs) > 1 else [],
                e=[e[i] for i in sorted(es)],
                gt=[t[i] for i in sorted(ts)],
            )
        )

    for sid, scene in g.items():
        if sid in seen and sid not in grouped:
            row("service_member", [sid], links[("G", sid), "E"], links[("G", sid), "GT"], "")
            continue
        gs = grouped.get(sid, [sid])
        ts = set().union(*(links[("G", k), "GT"] for k in gs))
        es = set().union(*(links[("G", k), "E"] for k in gs), *(links[("GT", k), "E"] for k in ts))
        if ts:
            verdicts = [absent_e(i) for i in ts]
            hit = True in verdicts
            row(
                "matched",
                gs,
                es,
                ts,
                "AVH" if hit else "AV",
                "原文覆盖待核对" if not hit and None in verdicts else None,
            )
        elif ready("GT", scene["case_id"]) and not any(("G", k) in uncertain["GT_G"] for k in gs):
            row("only_g", gs, es, ts, "A")
        else:
            row("pending", gs, es, ts, "", "测试或对应待确认")
    for tid, fact in t.items():
        if links[("GT", tid), "G"]:
            continue
        es = links[("GT", tid), "E"]
        if not complete or not config["alignment_complete"] or ("GT", tid) in uncertain["GT_G"]:
            row("pending", [], es, [tid], "", "G 覆盖待核对")
        else:
            missing = absent_e(tid)
            row(
                "only_gt",
                [],
                es,
                [tid],
                "M" if missing else "",
                "原文覆盖待核对" if missing is None else None,
            )
    for eid in e:
        if not links[("E", eid), "GT"] and not links[("E", eid), "G"]:
            row("only_e", [], [eid], [], "")

    def metric(num, den):
        a, b = sets[num], sum((sets[x] for x in den), [])
        gaps = [
            v["id"]
            for v in rows
            if v["status"] == "pending" and (num == "M" or v["category"] == "pending" and v["g"])
        ]
        incomplete = bool(
            gaps
            or not complete
            or not config["alignment_complete"]
            or not config["gt_complete"]
            or (num == "M" and not config["e_complete"])
            or any(num == "M" or v.get("channel") == "GT" or v.get("pair") == "GT_G" for v in unresolved)
        )
        status = (
            ("partial" if incomplete else "complete")
            if b
            else ("unavailable" if incomplete else "not_applicable")
        )
        return dict(
            numerator=len(a),
            denominator=len(b),
            value=100 * len(a) / len(b) if b else None,
            status=status,
            numerator_ids=a,
            denominator_ids=b,
            excluded=[dict(id=r["id"], reason=r["reason"]) for r in rows if r["id"] in gaps],
        )

    report = {
        k: [r["id"] for r in rows if r["category"] == k]
        for k in ("matched", "only_g", "only_gt", "only_e", "pending")
    }
    return (
        rows,
        dict(missing_exception_miss_rate=metric("M", "HM"), generation_validity=metric("V", "A")),
        report,
    )
