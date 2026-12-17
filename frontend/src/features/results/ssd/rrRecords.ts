export type Doc = Record<string, any>;
export const stages = [
  "输入契约",
  "正向事实",
  "异常返回",
  "关注点",
  "触发原因",
  "后续处理",
  "最终场景",
  "原文对照",
];
export const methods: Record<string, string> = {
  input: "上游输入",
  demo: "演示样例",
  rule: "规则",
  mixed: "规则 + LLM",
  llm: "LLM",
  unknown: "未记录",
};
export const impacts: Record<string, string> = {
  clean: "尚无已提交效果",
  external_confirmed: "外部执行成功，可逆性未确定",
  local_changed: "已有本地业务变化",
  result_unknown: "外部结果未知",
  external_irreversible: "外部操作已完成且不可逆",
  local_persisted_waiting: "本地已持久化，等待处理",
  local_rollbackable: "已有可回滚的本地变更",
};
export const statusLabels: Record<string, string> = {
  covered: "已覆盖",
  partial: "部分覆盖",
  new_candidate: "新增候选",
  pending: "待确认",
};
export const category: Record<string, string> = {
  step: "SSD 步骤",
  actor: "外部参与者（Actor）",
  effect: "操作前置条件与效果",
  pre: "操作前置条件",
  change: "操作效果",
  guard: "适用条件",
  handling: "统一处理",
  review: "语义复核",
  state: "状态机",
  control: "流程控制",
  decision: "决策表",
  context: "本用例补充规则",
  shared: "公共约束",
  exception: "原文异常",
  diff: "逐条对照",
};
export const numberOf = (stage: number) => String(stage).padStart(2, "0");
export type Row = {
  stage: number;
  kind: string;
  id: string;
  key: string;
  raw: Doc;
  title: string;
  sub: string;
  trace: Doc;
  method: string;
  refs: string[];
};
export function stageDocs(d: Doc) {
  return [
    { project: d.project, case: d.case },
    d.facts,
    d.anchors,
    d.concerns,
    d.causes,
    d.paths,
    d.generated,
    { diff: d.diff, existing: d.existing },
  ];
}
export function makeRows(d: Doc) {
  const result: Row[] = [];
  const traces = new Map<string, Doc>(
    (d.trace?.records || []).map((t: Doc) => [
      t.record_type + ":" + t.record_id,
      t,
    ]),
  );
  const add = (
    stage: number,
    kind: string,
    id: string,
    raw: Doc,
    title: string,
    sub = "",
  ) => {
    const key = kind + ":" + id,
      trace = traces.get(key) || {};
    result.push({
      stage,
      kind,
      id,
      key,
      raw,
      title,
      sub,
      trace,
      method: trace.method || "unknown",
      refs: trace.input_refs || [],
    });
  };
  const c = d.case || {};
  const who = (id: string) =>
    d.project?.participants?.find((p: Doc) => p.id === id)?.name || id;
  for (const x of c.steps || [])
    add(
      0,
      "step",
      x.id,
      x,
      x.operation,
      x.kind === "action"
        ? "内部动作 · " +
            who(x.executor) +
            (x.request_id ? " · 关联 " + x.request_id : "")
        : who(x.sender) +
            " → " +
            who(x.receiver) +
            " · " +
            (x.data?.map((v: Doc) => v.id).join("、") || "无消息字段"),
    );
  for (const x of d.project?.participants || [])
    if (["external_actor", "external_service"].includes(x.kind))
      add(
        0,
        "actor",
        x.id,
        x,
        x.name,
        x.kind === "external_actor" ? "外部用户" : "外部服务",
      );
  for (const x of c.guards || [])
    add(
      0,
      "guard",
      x.id,
      x,
      x.condition.field || x.id,
      x.step_id + " · " + JSON.stringify(x.condition),
    );
  for (const x of c.preconditions || [])
    add(
      0,
      "pre",
      x.id,
      x,
      x.subject,
      [x.step_id, x.operator, JSON.stringify(x.value), x.guard_id]
        .filter(Boolean)
        .join(" · "),
    );
  for (const x of c.effects || [])
    add(
      0,
      "change",
      x.id,
      x,
      x.description,
      [x.step_id, x.scope === "external" ? "外部" : "本地", x.guard_id]
        .filter(Boolean)
        .join(" · "),
    );
  for (const x of c.policies || [])
    add(
      0,
      "handling",
      x.id,
      x,
      x.event,
      x.step_id + " · " + Object.values(x.handling).join("，"),
    );
  for (const x of c.reviews || [])
    add(0, "review", x.id, x, x.question, x.step_id);
  for (const x of c.operation_effects || [])
    add(
      0,
      "effect",
      x.step_id,
      x,
      x.operation,
      [
        ...(x.preconditions || []).map((p: Doc) => p.predicate),
        ...(x.effects || []).map((p: Doc) => p.description),
      ].join(" · "),
    );
  for (const x of c.state_machines || [])
    add(0, "state", x.entity, x, x.entity, x.states?.join(" · "));
  for (const x of c.controls || [])
    add(
      0,
      "control",
      x.id,
      x,
      x.description,
      [x.kind, x.step_ids?.join("、")].join(" · "),
    );
  for (const x of c.decision_tables || [])
    add(0, "decision", x.id, x, x.operation, x.step_id);
  for (const x of c.context || [])
    add(0, "context", x.id, x, x.text, x.step_id);
  for (const x of d.project?.shared_context || [])
    if (c.shared_context_ids?.includes(x.id)) add(0, "shared", x.id, x, x.text);
  for (const x of d.facts?.facts || [])
    add(
      1,
      "fact",
      x.id,
      x,
      x.predicate,
      [
        x.request_id,
        x.step_id === x.request_id ? null : x.step_id,
        x.subject,
        x.guard,
        x.excluded,
        x.field_id === x.subject ? null : x.field_id,
      ]
        .filter(Boolean)
        .join(" · "),
    );
  const modes: Record<string, string> = {
    derived_return: "补全分支",
    existing: "复用原交互",
    expected_return: "预期返回未收到",
  };
  for (const x of d.anchors?.anchors || [])
    add(
      2,
      "anchor",
      x.id,
      x,
      x.operation,
      [
        x.phase_step_id,
        modes[x.mode],
        who(x.sender) + " → " + who(x.receiver),
      ].join(" · "),
    );
  for (const x of d.concerns?.concerns || [])
    add(
      3,
      "concern",
      x.id,
      x,
      x.label,
      [x.anchor_id, x.key?.split(".")[0], x.fact_ids?.join("、")].join(" · "),
    );
  for (const x of d.causes?.causes || [])
    add(
      4,
      "cause",
      x.id,
      x,
      x.condition,
      [x.concern_id, x.anchor_id, x.fact_ids?.join("、")].join(" · "),
    );
  for (const x of d.paths?.paths || [])
    add(
      5,
      "path",
      x.id,
      x,
      x.response?.value || "处理待确认",
      [
        x.cause_id,
        impacts[x.failure_impact_level],
        x.status === "pending" ? "待确认" : x.flow?.value,
      ]
        .filter(Boolean)
        .join(" · "),
    );
  for (const x of d.generated?.scenarios || [])
    add(
      6,
      "scenario",
      x.id,
      x,
      x.title,
      x.anchor_id +
        " · " +
        x.concern_ids.length +
        " 个关注点 · " +
        x.cause_ids.length +
        " 条原因",
    );
  for (const x of d.diff?.items || [])
    add(
      7,
      "diff",
      x.cause_id,
      x,
      statusLabels[x.status] + " · " + x.scenario_id,
      x.reason,
    );
  for (const x of d.existing?.exceptions || [])
    add(7, "exception", x.id, x, x.condition, x.expected);
  return result;
}

// Follow each direction independently. A shared anchor or aggregated scenario
// must not pull in sibling facts when the user starts at a single cause.
export function relatedRows(rows: Row[], root: Row) {
  const upstream = new Set([root.key]),
    downstream = new Set([root.key]);
  const causes = new Set<string>();
  for (const r of [...rows].reverse()) {
    if (!upstream.has(r.key)) continue;
    if (r.kind === "cause") causes.add(r.id);
    if (root.kind === "diff" && r.kind === "scenario") continue;
    for (const ref of r.refs) {
      if (ref.startsWith("fact:")) {
        if (
          (r.kind === "anchor" && root.kind !== "anchor") ||
          (r.kind === "concern" && causes.size)
        )
          continue;
      }
      upstream.add(ref);
    }
  }
  if (root.kind === "diff") {
    const path = rows.find(
      (r) => r.kind === "path" && r.raw.cause_id === root.id,
    );
    if (path) upstream.add(path.key);
  }
  const directFacts = new Set<string>();
  for (const r of rows) {
    if (r.stage < root.stage) continue;
    if (r.key !== root.key && !r.refs.some((k) => downstream.has(k))) continue;
    if (r.kind === "fact") directFacts.add(r.key);
    if (
      directFacts.size &&
      ["concern", "cause"].includes(r.kind) &&
      !r.refs.some((k) => directFacts.has(k))
    )
      continue;
    if (r.kind === "diff" && root.stage < 6 && !downstream.has("cause:" + r.id))
      continue;
    downstream.add(r.key);
  }
  return rows.filter(
    (r) =>
      r.key !== root.key &&
      (upstream.has(r.key) || downstream.has(r.key)) &&
      (root.stage === 7 || r.stage !== 7),
  );
}

// Presentation only. Preserve stored step IDs, parent references and revision order.
export function rrStepNumbers(steps: Doc[]) {
  const numbers = new Map<string, string>();
  const branches = new Map<string, number>();
  let main = 0;
  for (const step of [...steps].sort((a, b) => a.order - b.order)) {
    if (step.rr_anchor_mode === "main_flow") {
      numbers.set(step.id, String(++main));
    } else if (
      ["derived_return", "expected_return"].includes(step.rr_anchor_mode)
    ) {
      const parent = numbers.get(step.parent_id);
      if (!parent) continue;
      const n = (branches.get(step.parent_id) || 0) + 1;
      branches.set(step.parent_id, n);
      let suffix = "";
      for (let k = n; k > 0; k = Math.floor((k - 1) / 26))
        suffix = String.fromCharCode(97 + ((k - 1) % 26)) + suffix;
      numbers.set(step.id, parent + "." + suffix);
    }
  }
  return numbers;
}
