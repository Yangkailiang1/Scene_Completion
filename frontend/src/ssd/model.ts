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
export function label(m: Row) {
  return m.step_label || "交互 " + m.ordinal + " · " + m.step_id;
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
