from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from .io import digest, index, read, require, validate
from .paths import children, io_path


def check_fields(fields):
    for name, f in index(fields, "path").items():
        for a, b in [("min_length", "max_length"), ("minimum", "maximum")]:
            if a in f and b in f:
                require(f[a] <= f[b], f"{name} 上下界矛盾")


class Project:
    def __init__(self, p):
        validate("project", p, "project.json")
        self.raw = p
        self.actors = index(p["actors"])
        self.entities = index(p["data_model"]["entities"])
        self.edges = index(p["data_model"]["relations"])
        self.apis = index(p["interfaces"])
        self.rules = index(p["constraints"])
        self.order = p["case_order"]
        require(all("\\" not in x for x in self.order), "case_order 含路径分隔符")
        require(sum(a["kind"] == "system" for a in self.actors.values()) == 1, "目标系统必须唯一")
        for api in self.apis.values():
            check_fields(api["request_fields"])
        for ent in self.entities.values():
            check_fields(ent.get("field_constraints", []))
            for f in ent.get("field_constraints", []):
                typ = ent["attributes"].get(f["path"])
                require(
                    typ and f.get("type", typ) == typ, f"{ent['id']}.{f['path']} 属性未定义或类型冲突"
                )
        seen = set()
        for row in p.get("permissions", []):
            key = (row["role"], row["operation"], row["entity"])
            require(key not in seen and key[2] in self.entities, f"权限冲突或实体未定义 {key}")
            seen.add(key)
        graph = TopologicalSorter()
        unique = set()
        for edge in self.edges.values():
            a, b = edge["source"], edge["target"]
            typ = edge["type"]
            require(a in self.entities and b in self.entities and a != b, f"无效关系 {edge}")
            require((typ, a, b) not in unique, f"重复关系 {edge}")
            unique.add((typ, a, b))
            if typ == "contains":
                graph.add(b, a)
        try:
            graph.prepare()
        except CycleError as e:
            raise ValueError(f"父子关系成环 {e}") from e
        for rule in self.rules.values():
            names = {self.target(t) for t in rule["targets"]}
            require(
                len(names) == 1 and all(x in self.entities for x in rule.get("related_entities", [])),
                f"约束目标无效 {rule['id']}",
            )

    def target(self, t):
        name, dot, field = t.partition(".")
        require(
            name in self.entities and (not dot or field in self.entities[name]["attributes"]),
            f"未定义操作目标 {t}",
        )
        return name

    def direction(self, r):
        return tuple(self.actors[a]["kind"] for a in (r["sender"], r["receiver"]))

    def check_case(self, cid, c):
        validate("case", c, cid)
        require(
            c["id"] == cid and c["project_id"] == self.raw["project_id"], f"{cid} 文件名或项目 ID 不符"
        )
        steps = index(c["steps"])
        paired = set()
        pos = {k: i for i, k in enumerate(steps)}
        replies = {}
        for key, r in steps.items():
            require({r["sender"], r["receiver"]} <= self.actors.keys(), f"{key} 未定义参与者")
            if r["kind"] == "response":
                q = r["reply_to"]
                require(
                    q in steps
                    and pos[q] < pos[key]
                    and steps[q]["kind"] == "request"
                    and q not in paired
                    and (r["sender"], r["receiver"]) == (steps[q]["receiver"], steps[q]["sender"]),
                    f"{key} reply_to={q} 顺序、方向或唯一性错误",
                )
                paired.add(q)
                replies[q] = key
                continue
            kind = self.direction(r)
            require(
                kind in [("human", "system"), ("system", "external"), ("system", "llm")],
                f"{key} 请求方向错误",
            )
            if "input_fields" in r:
                require(kind[0] == "human", f"{key} input_fields 只适用于人类请求")
            if "interface_id" in r:
                require(
                    kind[0] == "human" and r["interface_id"] in self.apis,
                    f"{key} 无效接口 {r['interface_id']}",
                )
            bind = set()
            for item in r["operations"]:
                ent = self.target(item["target"])
                if item["operation"] == "Bind":
                    bind.add(ent)
            if bind:
                matches = [
                    e
                    for e in self.edges.values()
                    if e["type"] == "binds" and {e["source"], e["target"]} == bind
                ]
                require(len(matches) == 1, f"{key} Bind 必须明确一对唯一有向端点")
        require(len(paired) * 2 == len(steps), "每个请求须有唯一成功响应")
        for eid, e in index(c.get("sr_events", [])).items():
            q = e["request_id"]
            cut = e.get("after_step_id", q)
            require(
                q in replies
                and self.direction(steps[q])[0] == "human"
                and cut in pos
                and pos[q] <= pos[cut] < pos[replies[q]],
                f"{eid} SR 事件请求或切点无效",
            )
        return replies


@dataclass
class Context:
    project: Project
    case: dict
    replies: dict
    first: str | None
    concern: str | None = None

    def __post_init__(self):
        self.id = self.case["id"]
        self.steps = index(self.case["steps"])
        self.events = index(self.case.get("sr_events", []))
        self.order = list(self.steps)

    def point(self, ref):
        file, path = ref.split("#", 1)
        require(file in ("project.json", f"cases/{self.id}.json"), f"跨用例证据 {ref}")
        x = self.project.raw if file == "project.json" else self.case
        for part in path[1:].split("/"):
            k = part.replace("~1", "/").replace("~0", "~")
            x = x[int(k)] if isinstance(x, list) else x[k]
        return x


def inspect(folder):
    project = Project(read(folder / "project.json"))
    unexpected = {f.stem for f in children(folder / "cases", "*.json")} - set(project.order)
    require(not unexpected, f"清单外用例 {sorted(unexpected)}")
    contexts = {}
    errors = {}
    revisions = {}
    first_open = True
    for cid in project.order:
        file = folder / "cases" / f"{cid}.json"
        if not io_path(file).is_file():
            first_open = False
            continue
        try:
            case = read(file)
            revisions[cid] = digest(case)
            replies = project.check_case(cid, case)
            first = (
                next(
                    (
                        r["id"]
                        for r in case["steps"]
                        if r["kind"] == "request" and project.direction(r)[0] == "human"
                    ),
                    None,
                )
                if first_open
                else None
            )
            contexts[cid] = Context(project, case, replies, first)
            if first:
                first_open = False
        except (ValueError, OSError) as e:
            errors[cid] = f"cases/{cid}.json: {e}"
            first_open = False
    return project, contexts, errors, revisions
