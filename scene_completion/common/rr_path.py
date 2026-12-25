"""Materialize one RR alternative. Also used to read legacy snapshots without rewriting them."""

from .io import index

FORMAT = "rr-path-v2"


def feedback(row, messages):
    """Use only paired 01 messages. Every request into the unique system is human."""
    at = messages[row["step_id"]]
    if at["kind"] == "request":
        return at["receiver"], at["sender"]
    call = messages[at["request_id"]]
    system = call["sender"]
    cut = messages[row["branch"]["after_step_id"]]["ordinal"]
    waiting = [
        q["sender"]
        for q in messages.values()
        if q["kind"] == "request"
        and q["receiver"] == system
        and q["ordinal"] < call["ordinal"]
        and messages[q["response_id"]]["ordinal"] > cut
    ]
    return system, waiting[0] if len(waiting) == 1 else None


def outcomes(row):
    match row["action"]:
        case "stop":
            return [dict(result="end")]
        case "return_empty":
            return [dict(result="empty_list")]
        case "confirm_action":
            return [
                dict(choice="confirm", result="resume", resume_step_id=row["step_id"]),
                dict(choice="cancel", result="end"),
            ]
        case "confirm_leave":
            return [
                dict(choice="confirm", result="discard"),
                dict(choice="cancel", result="continue_editing"),
            ]
        case _:
            raise ValueError("未知分支动作")


class PathBuilder:
    def __init__(self, interactions, case, actors, entities):
        self.messages = index(interactions, "step_id")
        self.source = index(case.get("steps", []))
        self.name = case.get("name")
        self.actors = index(actors)
        self.entities = index(entities)

    def person(self, key):
        return dict(id=key, name=self.actors.get(key, {}).get("name", key))

    def role_name(self, role):
        names = {a["name"] for a in self.actors.values() if a.get("role") == role}
        return next(iter(names)) if len(names) == 1 else role

    def rr(self, key, no, row):
        msg = self.messages[key]
        data = self.source.get(key, {})
        step = dict(
            no=no,
            kind="rr",
            rr_kind=msg["kind"],
            rr_step_id=key,
            sender=self.person(msg["sender"]),
            receiver=self.person(msg["receiver"]),
            text=data.get("text", "历史步骤正文不可用 · " + key),
            text_source="rr",
        )
        if msg["kind"] == "response":
            step["reply_to"] = msg["request_id"]
        else:
            step.update({k: msg[k] for k in ("operations", "input_fields") if k in msg})
        if key == row["step_id"]:
            if row["template_id"] == "llm_data":
                step.update(text="收到外部模型返回的数据", text_source="template")
            elif row["template_id"] == "role_denied":
                role = row["role"]
                ids = dict.fromkeys(x.partition(".")[0] for x in row["targets"])
                subject = "、".join(self.entities.get(x, {}).get("name", x) for x in ids)
                op = row["operation"]
                step.update(
                    acting_role=role,
                    text_source="template",
                    text=f"{self.role_name(role)}尝试对{subject}执行{op}",
                )
        return step

    def expand(self, row):
        steps = [self.rr(key, n, row) for n, key in enumerate(row["prefix"], 1)]
        sender, receiver = feedback(row, self.messages)
        no = len(steps) + 1
        handling = dict(
            no=no,
            kind="handling",
            sender=self.person(sender),
            receiver=self.person(receiver) if receiver else None,
            text=row["response"],
            text_source=row["response_source"],
        )
        if receiver is None:
            handling["recipient_status"] = "unresolved"
        if row["template_id"] == "role_denied":
            handling["acting_role"] = row["role"]
        return dict(
            scenario_format=FORMAT,
            case_name=self.name or row["case_id"],
            trigger=dict(condition=row["reason"], before_step_no=no),
            steps=[*steps, handling],
            outcomes=outcomes(row),
        )
