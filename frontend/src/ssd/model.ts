import { name, Row } from "../common";

export function targets(row: Row): string[] {
  return [
    ...new Set<string>((row.targets || []).map((t: string) => t.split(".")[0])),
  ].sort();
}
export function keyFor(r: Row) {
  return JSON.stringify([
    r.mount_step_id,
    r.slot,
    r.slot === "data.entity" ? targets(r) : [],
  ]);
}
export function actor(view: Row, id: string) {
  return view.actors?.find((a: Row) => a.id === id)?.name || id;
}
export function roleNote(view: Row, r: Row) {
  if (r.template_id !== "role_denied") return "";
  const sender = view.interactions.find(
    (m: Row) => m.step_id === r.step_id,
  )?.sender;
  if (view.actors?.some((a: Row) => a.id === sender && a.role === r.role))
    return "";
  const roles = view.actors?.filter((a: Row) => a.role === r.role) || [];
  return (
    "越权角色：" +
    (roles.length === 1 ? roles[0].name : r.role) +
    "，原路径参与者：" +
    actor(view, sender)
  );
}
export function located(view: Row, r: Row) {
  const ids = new Set(view.interactions.map((m: Row) => m.step_id));
  return [
    r.step_id,
    r.mount_step_id,
    r.branch.after_step_id,
    r.branch.replaces,
    ...r.prefix,
  ].every((x) => x == null || ids.has(x));
}
export type Anchor = {
  key: string;
  title: string;
  message?: Row;
  rows: Row[];
  concerns: string;
};
export function anchors(view: Row, rows: Row[]): Anchor[] {
  const groups = new Map<string, Anchor>();
  for (const row of new Map(rows.map((r) => [r.scenario_id, r])).values()) {
    const m = located(view, row)
      ? view.interactions.find((x: Row) => x.step_id === row.mount_step_id)
      : undefined;
    const k = m ? keyFor(row) : "orphan";
    if (!groups.has(k)) {
      const extra =
        row.slot === "data.entity"
          ? targets(row)
              .map(
                (id) =>
                  view.entities?.find((e: Row) => e.id === id)?.name || id,
              )
              .join("、")
          : row.slot === "data"
            ? ""
            : m
              ? actor(view, m[row.slot])
              : "";
      const title = m
        ? [name(row.slot), extra].filter(Boolean).join(" · ")
        : "定位待核对";
      groups.set(k, { key: k, message: m, title, rows: [], concerns: "" });
    }
    groups.get(k)!.rows.push(row);
  }
  for (const g of groups.values()) {
    const types = new Map<string, Row[]>();
    for (const r of g.rows) {
      const key = r.group + "/" + r.concern;
      if (!types.has(key)) types.set(key, []);
      types.get(key)!.push(r);
    }
    g.concerns = [...types.values()]
      .map(
        (rs) =>
          (rs[0].group === "external" && rs[0].concern === "input"
            ? "模型返回异常"
            : name(rs[0].concern)) +
          " " +
          rs.length,
      )
      .join(" · ");
  }
  return [...groups.values()].sort(
    (a, b) =>
      (a.message?.ordinal ?? Infinity) - (b.message?.ordinal ?? Infinity),
  );
}
export const results: Record<string, string> = {
  resume: "回到原请求",
  discard: "放弃编辑",
  continue_editing: "继续编辑",
  empty_list: "返回空列表并结束",
  end: "本分支结束",
};

const verbs: Record<string, string> = {
  C: "创建",
  U: "更新",
  D: "删除",
  "R.R_list": "查询",
  "R.R_detail": "查看",
  Publish: "发布",
  Offline: "下线",
  Bind: "绑定",
  Unbind: "解绑",
  HighRisk: "高危操作",
};

export function numberLabel(m: Row) {
  return m.step_label || "交互 " + m.ordinal;
}

function operationTitle(view: Row, op: Row) {
  const id = op.target.split(".")[0];
  const entity = view.entities?.find((e: Row) => e.id === id)?.name || id;
  const suffix =
    op.operation === "R.R_list"
      ? "列表"
      : op.operation === "R.R_detail"
        ? "详情"
        : "";
  return (verbs[op.operation] || op.operation) + entity + suffix;
}

export function messageTitle(view: Row, m: Row): string {
  const response = m.kind === "response";
  const request = response
    ? view.interactions.find((x: Row) => x.step_id === m.request_id)
    : m;
  const operations: Row[] = request?.operations || [];
  if (operations.length) {
    const titles = operations.map((op) =>
      response ? verbs[op.operation] || op.operation : operationTitle(view, op),
    );
    const summary = [...new Set(titles)].join("、");
    return response ? "返回" + summary + "结果" : summary;
  }
  const phrase = m.text
    ?.replace(/^R\d+[.、\s]+/i, "")
    .split(/[，。；：、\n]/)[0]
    ?.trim();
  if (
    phrase &&
    !/https?:|HTTP |\/[\w-]+|[{}=]|(?:body|header|path|query)\./i.test(phrase)
  )
    return phrase;
  return response ? "返回结果" : "发起请求";
}

export function concise(text: string, limit = 24) {
  const chars = Array.from(text);
  return chars.length > limit ? chars.slice(0, limit - 1).join("") + "…" : text;
}
