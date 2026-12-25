from collections import Counter, defaultdict

from scene_completion.common.io import digest

from .diff import metadata
from .storage import now
from .trace import trace


def stats(book):
    s = book.s
    reviews = book.all()
    issues = book.issues()
    counts = Counter(x["status"] for x in reviews.values())
    n = len(reviews)
    r = n - counts["pending"]
    funnel = []
    skip = defaultdict(list)
    decisions = Counter()
    for i in range(1, 8):
        done = [c for c in s.cases if i in s.stages[c]]
        funnel.append(
            dict(
                step=i,
                cases=len(done),
                count=sum(len(s.rows(c, i)) for c in done) if done else None,
                missing=[c for c in s.cases if c not in done],
            )
        )
    for cid in s.cases:
        for d in s.rows(cid, 3):
            decisions[d["status"]] += 1
            if d["status"] == "skipped":
                skip[d["group"], d["concern"], d["template_id"], d["explanation"]].append(
                    dict(
                        case_id=cid,
                        decision_id=d["decision_id"],
                        step_id=d["step_id"],
                        evidence=d["evidence"],
                    )
                )
    matrix = Counter((v["case_id"], v["group"], v["concern"], v["template_id"]) for v in s.scenarios)
    source = Counter(
        v["validation_source"] for v in s.scenarios if v["template_id"] == "request_invalid"
    )
    categories = defaultdict(Counter)
    for v in issues:
        categories[v["type"]][v["issue_category"] or "unassigned"] += 1

    def ratio(x, y):
        return x / y if y else None

    return metadata(s) | dict(
        generated_at=now(),
        revision=digest([reviews, issues]),
        isolation_gaps=s.isolation_gaps,
        funnel=funnel,
        decisions={k: decisions[k] for k in ("enabled", "skipped", "missing_input", "error")},
        matrix=[
            dict(case_id=c, group=g, concern=t, template_id=m, count=v)
            for (c, g, t, m), v in matrix.items()
        ],
        validation_source={
            k: dict(count=source[k], ratio=ratio(source[k], source.total()))
            for k in ("interface", "entity", "generic")
        },
        skipped=[
            dict(group=g, concern=c, template_id=t, explanation=e, count=len(ids), refs=ids)
            for (g, c, t, e), ids in skip.items()
        ],
        reviews=dict(
            total=n,
            reviewed=r,
            coverage=ratio(r, n),
            counts=counts,
            rates={k: ratio(counts[k], r) for k in ("passed", "false_positive", "uncertain")},
            inherited=sum(v["origin"] == "inherited" for v in reviews.values()),
            current=sum(v["origin"] == "current" and v["status"] != "pending" for v in reviews.values()),
            missing=sum(v["type"] == "missing" for v in issues),
            mis_skipped=sum(bool(v.get("decision_id")) for v in issues),
            categories=dict(categories),
        ),
    )


def review_digest(book):
    s = book.s
    issues = book.issues()
    records = {}
    evidence = {}
    items = []
    for row in issues:
        detail = trace(s, s.by_id.get(row.get("scenario_id"), row))
        chain = {}
        for k, rows in detail["stages"].items():
            chain[k] = []
            for v in rows:
                key = k + "-" + digest(v)
                records[key] = v
                chain[k].append(key)
        evidence.update(detail["evidence"])
        items.append(
            dict(
                issue=row,
                chain=chain,
                absent=detail["absent"],
                refs=list(detail["evidence"]),
                missing_decisions=detail["missing_decisions"],
            )
        )
    return metadata(s) | dict(revision=digest(issues), items=items, records=records, evidence=evidence)
