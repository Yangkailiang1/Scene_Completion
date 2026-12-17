import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import { getRrSingleCase } from "./api";

type StageKey =
  | "00-input"
  | "01-facts"
  | "02-anchors"
  | "03-concerns"
  | "04-causes"
  | "05-paths"
  | "06-generated"
  | "07-diff";

type StageMeta = {
  key: StageKey;
  code: string;
  label: string;
  engineKind: "algo" | "hybrid" | "agent";
  engineLabel: string;
  inputFrom: string;
  howDeduced: string;
  nextStage?: StageKey;
  nextLabel?: string;
  llmStageKey?: string;
};

const STAGES: StageMeta[] = [
  {
    key: "00-input",
    code: "00",
    label: "冻结输入",
    engineKind: "agent",
    engineLabel: "Agent抽取+校验",
    inputFrom: "RR / SR / AR 三层需求 Spec 原文",
    howDeduced:
      "过渡期由 Agent（或上游同学映射）抽取并严格通过 JSON Schema 校验，产出的冻结输入含：边界参与者、增强 SSD（保留内部动作与 loop）、状态转换表、操作效果顺序表、决策表及隔离的原文 E。",
    nextStage: "01-facts",
    nextLabel: "01 正向事实",
    llmStageKey: "00-agent-extract",
  },
  {
    key: "01-facts",
    code: "01",
    label: "正向事实",
    engineKind: "algo",
    engineLabel: "规则算法(+可选LLM)",
    inputFrom: "00-project + 00-case（严禁读 existing.json）",
    howDeduced:
      "规则引擎确定性解析字段必填/类型/范围/枚举、认证声明、状态前置、操作效果顺序与 loop 控制块；仅对未结构化的自由文本正向规则才按需调 ecnu-max 补充。",
    nextStage: "02-anchors",
    nextLabel: "02 返回锚点",
    llmStageKey: "01-facts-semantic",
  },
  {
    key: "02-anchors",
    code: "02",
    label: "返回锚点",
    engineKind: "algo",
    engineLabel: "100% 纯算法",
    inputFrom: "00-case(steps) + 01-facts",
    howDeduced:
      "按 request_id、phase_step_id 与方向算法定位：外部服务返回直接复用 existing；外部超时生成 expected_return；内部校验/写库失败反转原请求派生 derived_return（内部组件禁变 Actor）。",
    nextStage: "03-concerns",
    nextLabel: "03 关注点",
  },
  {
    key: "03-concerns",
    code: "03",
    label: "关注点",
    engineKind: "algo",
    engineLabel: "100% 纯算法",
    inputFrom: "01-facts + 02-anchors + 00-case(controls/effects)",
    howDeduced:
      "证据门控算法将每条事实映射到 A1/A2/D/O1/O2 两级关注点；若失败步之前存在外部不可逆效果则升级为 operation.exec.partial_completion；同步生成 6 维度激活自检表防止误报。",
    nextStage: "04-causes",
    nextLabel: "04 触发原因",
  },
  {
    key: "04-causes",
    code: "04",
    label: "触发原因",
    engineKind: "algo",
    engineLabel: "100% 纯算法",
    inputFrom: "01-facts + 03-concerns + 00-case(state_machines/controls)",
    howDeduced:
      "按关注点模板确定性展开具体触发条件：状态前置结合状态表列举非法状态（USED/EXPIRED）；顺序 loop 自动展开首项失败（loop_first_item）与中项失败（loop_middle_item）变体。",
    nextStage: "05-paths",
    nextLabel: "05 现场与处理",
  },
  {
    key: "05-paths",
    code: "05",
    label: "现场与处理",
    engineKind: "hybrid",
    engineLabel: "算法算现场 + LLM推导",
    inputFrom: "04-causes + 00-case(operation_effects 顺序表)",
    howDeduced:
      "【纯算法】先沿操作效果顺序表倒算失败前已提交效果，判定 clean / local_rollbackable / local_persisted_waiting / external_irreversible；有原文统一处理则直用规则，否则批量调 【ecnu-max】 推导四要素，并经外部不可逆安全护栏确定性校验。",
    nextStage: "06-generated",
    nextLabel: "06 冻结场景 G",
    llmStageKey: "05-paths-handling",
  },
  {
    key: "06-generated",
    code: "06",
    label: "冻结场景 G",
    engineKind: "algo",
    engineLabel: "100% 纯算法",
    inputFrom: "02-anchors + 03-concerns + 04-causes + 05-paths",
    howDeduced:
      "同一 anchor_id 下按 failure_impact_level 与（响应/流程/恢复）规范化等价自动归并，严禁把外部不可逆失败与本地可重试合并；计算 7 份文件 SHA-256 冻结 G。",
    nextStage: "07-diff",
    nextLabel: "07 原文 E 对照",
  },
  {
    key: "07-diff",
    code: "07",
    label: "原文 E 对照",
    engineKind: "hybrid",
    engineLabel: "算法初筛 + LLM对照",
    inputFrom: "06-generated（冻结）+ 00-existing（原文 E，无 GT）",
    howDeduced:
      "【纯算法】先按同步骤+关键字段做确定性快速对齐；对同步骤但语义不确定的 (G原因, E异常) 候选对，调用 【ecnu-max】 逐原因判定 covered / partial / new_candidate，并统计未匹配 E。",
    llmStageKey: "07-diff-semantic",
  },
];

const IMPACT_LABELS: Record<string, { label: string; tone: string }> = {
  clean: { label: "现场干净", tone: "ok" },
  local_rollbackable: { label: "本地可回滚", tone: "warn" },
  local_persisted_waiting: { label: "本地待支付态", tone: "info" },
  external_irreversible: { label: "外部已扣款不可逆", tone: "danger" },
};

const DIFF_LABELS: Record<string, { label: string; tone: string }> = {
  covered: { label: "原文已覆盖", tone: "ok" },
  partial: { label: "部分覆盖", tone: "warn" },
  new_candidate: { label: "本方法新增补全", tone: "info" },
  pending: { label: "待确认", tone: "muted" },
};

type TraceNode = {
  stage: StageKey;
  stageCode: string;
  id: string;
  title: string;
  engine: string;
  isCurrent?: boolean;
};

function buildTraceChain(data: any, stage: StageKey, selectedId: string): TraceNode[] {
  if (!data || !selectedId) return [];
  const facts: any[] = data.facts?.facts || [];
  const anchors: any[] = data.anchors?.anchors || [];
  const concerns: any[] = data.concerns?.concerns || [];
  const causes: any[] = data.causes?.causes || [];
  const paths: any[] = data.paths?.paths || [];
  const scenarios: any[] = data.generated?.scenarios || [];
  const diffItems: any[] = data.diff?.items || [];

  // Resolve a canonical cause / concern / anchor / fact / scenario anchor point
  let factIds = new Set<string>();
  let anchorIds = new Set<string>();
  let concernIds = new Set<string>();
  let causeIds = new Set<string>();
  let pathIds = new Set<string>();
  let scenarioIds = new Set<string>();

  if (stage === "00-input") {
    for (const f of facts) if (f.step_id === selectedId) factIds.add(f.id);
    for (const a of anchors) if (a.phase_step_id === selectedId || a.step_id === selectedId) anchorIds.add(a.id);
  } else if (stage === "01-facts") {
    factIds.add(selectedId);
  } else if (stage === "02-anchors") {
    anchorIds.add(selectedId);
    const a = anchors.find((x) => x.id === selectedId);
    (a?.fact_ids || []).forEach((id: string) => factIds.add(id));
  } else if (stage === "03-concerns") {
    concernIds.add(selectedId);
  } else if (stage === "04-causes") {
    causeIds.add(selectedId);
  } else if (stage === "05-paths") {
    pathIds.add(selectedId);
  } else if (stage === "06-generated") {
    scenarioIds.add(selectedId);
  } else if (stage === "07-diff") {
    causeIds.add(selectedId);
  }

  // Propagate backward & forward cleanly
  for (const s of scenarios) {
    if (scenarioIds.has(s.id)) {
      anchorIds.add(s.anchor_id);
      (s.concern_ids || []).forEach((id: string) => concernIds.add(id));
      (s.cause_ids || []).forEach((id: string) => causeIds.add(id));
      (s.path_ids || []).forEach((id: string) => pathIds.add(id));
    }
  }
  for (const p of paths) {
    if (pathIds.has(p.id)) {
      causeIds.add(p.cause_id);
      anchorIds.add(p.anchor_id);
    }
  }
  for (const t of causes) {
    if (causeIds.has(t.id)) {
      concernIds.add(t.concern_id);
      anchorIds.add(t.anchor_id);
      (t.fact_ids || []).forEach((id: string) => factIds.add(id));
    }
  }
  for (const c of concerns) {
    if (concernIds.has(c.id)) {
      anchorIds.add(c.anchor_id);
      (c.fact_ids || []).forEach((id: string) => factIds.add(id));
    }
  }

  // Forward pass
  for (const a of anchors) {
    if ((a.fact_ids || []).some((fid: string) => factIds.has(fid))) anchorIds.add(a.id);
  }
  for (const c of concerns) {
    if (
      (factIds.size > 0 && (c.fact_ids || []).some((fid: string) => factIds.has(fid))) ||
      (stage === "02-anchors" && anchorIds.has(c.anchor_id))
    ) {
      concernIds.add(c.id);
    }
  }
  for (const t of causes) {
    if (
      (concernIds.size > 0 && concernIds.has(t.concern_id) && (factIds.size === 0 || (t.fact_ids || []).some((fid: string) => factIds.has(fid)))) ||
      (stage === "03-concerns" && concernIds.has(t.concern_id)) ||
      (stage === "02-anchors" && anchorIds.has(t.anchor_id))
    ) {
      causeIds.add(t.id);
    }
  }
  for (const p of paths) {
    if (causeIds.has(p.cause_id)) pathIds.add(p.id);
  }
  for (const s of scenarios) {
    if ((s.cause_ids || []).some((tid: string) => causeIds.has(tid))) scenarioIds.add(s.id);
  }

  const nodes: TraceNode[] = [];
  const stepIds = new Set(
    facts.filter((f) => factIds.has(f.id)).map((f) => f.step_id),
  );
  if (stage === "00-input") stepIds.add(selectedId);

  for (const st of (data.case?.steps || []).filter((x: any) => stepIds.has(x.id))) {
    nodes.push({
      stage: "00-input",
      stageCode: "00 输入",
      id: st.id,
      title: `${st.id} ${st.operation}`,
      engine: "冻结契约",
      isCurrent: stage === "00-input" && st.id === selectedId,
    });
  }
  for (const f of facts.filter((x) => factIds.has(x.id)).slice(0, 4)) {
    nodes.push({
      stage: "01-facts",
      stageCode: "01 事实",
      id: f.id,
      title: `${f.id} [${f.kind}] ${f.predicate}`,
      engine: f.method === "model" ? "LLM" : "算法",
      isCurrent: stage === "01-facts" && f.id === selectedId,
    });
  }
  for (const a of anchors.filter((x) => anchorIds.has(x.id)).slice(0, 3)) {
    nodes.push({
      stage: "02-anchors",
      stageCode: "02 锚点",
      id: a.id,
      title: `${a.id} (${a.mode}) ${a.step_id}`,
      engine: "纯算法",
      isCurrent: stage === "02-anchors" && a.id === selectedId,
    });
  }
  for (const c of concerns.filter((x) => concernIds.has(x.id)).slice(0, 4)) {
    nodes.push({
      stage: "03-concerns",
      stageCode: "03 关注点",
      id: c.id,
      title: `${c.id} ${c.label}`,
      engine: "纯算法",
      isCurrent: stage === "03-concerns" && c.id === selectedId,
    });
  }
  for (const t of causes.filter((x) => causeIds.has(x.id)).slice(0, 4)) {
    nodes.push({
      stage: "04-causes",
      stageCode: "04 原因",
      id: t.id,
      title: `${t.id} ${t.condition}`,
      engine: "纯算法",
      isCurrent: stage === "04-causes" && t.id === selectedId,
    });
  }
  for (const p of paths.filter((x) => pathIds.has(x.id)).slice(0, 3)) {
    nodes.push({
      stage: "05-paths",
      stageCode: "05 现场与处理",
      id: p.id,
      title: `${p.id} [${IMPACT_LABELS[p.failure_impact_level]?.label || p.failure_impact_level}] ${p.response?.value || ""}`,
      engine: p.derivation_method === "ecnu-max" ? "算法+LLM" : "纯算法",
      isCurrent: stage === "05-paths" && p.id === selectedId,
    });
  }
  for (const s of scenarios.filter((x) => scenarioIds.has(x.id)).slice(0, 3)) {
    nodes.push({
      stage: "06-generated",
      stageCode: "06 场景G",
      id: s.id,
      title: `${s.id} [${s.level}] ${s.title}`,
      engine: "纯算法归并",
      isCurrent: stage === "06-generated" && s.id === selectedId,
    });
  }
  for (const d of diffItems.filter((x) => causeIds.has(x.cause_id)).slice(0, 3)) {
    nodes.push({
      stage: "07-diff",
      stageCode: "07 E对照",
      id: d.cause_id,
      title: `${d.cause_id} → ${DIFF_LABELS[d.status]?.label || d.status}${d.exception_ids?.length ? ` (${d.exception_ids.join(",")})` : ""}`,
      engine: d.method === "ecnu-max" ? "LLM对照" : "算法对照",
      isCurrent: stage === "07-diff" && d.cause_id === selectedId,
    });
  }
  return nodes;
}

export function RrPipelineInspector({
  project,
  index,
  navigation,
}: {
  project: string;
  index: any;
  navigation?: ReactNode;
  sourceControl?: ReactNode;
  onJumpFinalResults?: (caseId: string) => void;
}) {
  const cases: any[] = index?.cases || [];
  const [caseId, setCaseId] = useState<string>(cases[0]?.case_id || "");
  const [stage, setStage] = useState<StageKey>("00-input");
  const [selectedId, setSelectedId] = useState<string>("");
  const [jsonScope, setJsonScope] = useState<"item" | "stage">("item");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!caseId) return;
    let active = true;
    setLoading(true);
    setError("");
    getRrSingleCase(project, caseId)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) setError(String(err));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [project, caseId]);

  // Auto-select a sensible default item when stage or data changes
  useEffect(() => {
    if (!data) return;
    const defaultIds: Record<StageKey, string> = {
      "00-input": data.case?.steps?.[0]?.id || "",
      "01-facts": data.facts?.facts?.[0]?.id || "",
      "02-anchors": data.anchors?.anchors?.[0]?.id || "",
      "03-concerns": data.concerns?.concerns?.[0]?.id || "",
      "04-causes": data.causes?.causes?.[0]?.id || "",
      "05-paths":
        data.paths?.paths?.find(
          (p: any) => p.failure_impact_level === "external_irreversible",
        )?.id ||
        data.paths?.paths?.[0]?.id ||
        "",
      "06-generated": data.generated?.scenarios?.[0]?.id || "",
      "07-diff": data.diff?.items?.[0]?.cause_id || "",
    };
    setSelectedId((prev) => prev || defaultIds[stage]);
  }, [data, stage]);

  const switchStage = (next: StageKey, focusId?: string) => {
    setStage(next);
    if (focusId) {
      setSelectedId(focusId);
      setJsonScope("item");
    } else {
      setSelectedId("");
    }
  };

  const stageMeta = STAGES.find((s) => s.key === stage)!;
  const runMeta = data?.run_meta;
  const callsByStage = useMemo(() => {
    const m = new Map<string, any>();
    for (const c of runMeta?.calls || []) {
      m.set(c.stage, c);
    }
    return m;
  }, [runMeta]);

  const stageCount = (k: StageKey): number | null => {
    if (!data) return null;
    switch (k) {
      case "00-input":
        return data.case?.steps?.length ?? 0;
      case "01-facts":
        return data.facts?.facts?.length ?? 0;
      case "02-anchors":
        return data.anchors?.anchors?.length ?? 0;
      case "03-concerns":
        return data.concerns?.concerns?.length ?? 0;
      case "04-causes":
        return data.causes?.causes?.length ?? 0;
      case "05-paths":
        return data.paths?.paths?.length ?? 0;
      case "06-generated":
        return data.generated?.scenarios?.length ?? 0;
      case "07-diff":
        return data.diff?.items?.length ?? 0;
    }
  };

  const fullStageJson = useMemo(() => {
    if (!data) return null;
    if (stage === "00-input") {
      return {
        project: data.project,
        case: data.case,
        existing: data.existing,
      };
    }
    const map: Record<Exclude<StageKey, "00-input">, any> = {
      "01-facts": data.facts,
      "02-anchors": data.anchors,
      "03-concerns": data.concerns,
      "04-causes": data.causes,
      "05-paths": data.paths,
      "06-generated": data.generated,
      "07-diff": data.diff,
    };
    return map[stage];
  }, [data, stage]);

  const selectedObject = useMemo(() => {
    if (!data || !selectedId) return null;
    switch (stage) {
      case "00-input":
        return (
          data.case?.steps?.find((x: any) => x.id === selectedId) ||
          data.case?.operation_effects?.find(
            (x: any) => x.step_id === selectedId,
          ) ||
          data.case?.state_machines?.find((x: any) => x.entity === selectedId) ||
          null
        );
      case "01-facts":
        return data.facts?.facts?.find((x: any) => x.id === selectedId) || null;
      case "02-anchors":
        return (
          data.anchors?.anchors?.find((x: any) => x.id === selectedId) || null
        );
      case "03-concerns":
        return (
          data.concerns?.concerns?.find((x: any) => x.id === selectedId) || null
        );
      case "04-causes":
        return (
          data.causes?.causes?.find((x: any) => x.id === selectedId) || null
        );
      case "05-paths":
        return data.paths?.paths?.find((x: any) => x.id === selectedId) || null;
      case "06-generated":
        return (
          data.generated?.scenarios?.find((x: any) => x.id === selectedId) ||
          null
        );
      case "07-diff":
        return (
          data.diff?.items?.find((x: any) => x.cause_id === selectedId) || null
        );
    }
  }, [data, stage, selectedId]);

  const traceChain = useMemo(
    () => buildTraceChain(data, stage, selectedId),
    [data, stage, selectedId],
  );

  const stageCall = stageMeta.llmStageKey
    ? callsByStage.get(stageMeta.llmStageKey)
    : null;

  return (
    <div className="management-view results-view rr-pipeline-view">
      {/* Compact single-row top controls */}
      <div className="results-compact-controls rr-top-bar">
        {navigation}
        <label className="rr-case-selector">
          <span>用例</span>
          <select
            aria-label="选择流水线用例"
            value={caseId}
            onChange={(e) => {
              setCaseId(e.target.value);
              setSelectedId("");
            }}
          >
            {cases.map((c) => (
              <option key={c.case_id} value={c.case_id}>
                {c.case_id} · {c.name}
              </option>
            ))}
          </select>
        </label>
        {runMeta && (
          <div className="rr-compact-metrics">
            <span className="rr-badge rr-tone-warn">
              LLM: {runMeta.requested_model || "未调用"}
              {runMeta.response_models?.length
                ? ` (${runMeta.response_models.join(",")})`
                : ""}
            </span>
            <span className="rr-badge rr-tone-muted">
              {runMeta.model_calls ?? 0} 次调用 · {runMeta.total_tokens ?? 0} tok
            </span>
            {data?.diff?.summary && (
              <span className="rr-badge rr-tone-info">
                G {data.diff.summary.total_g_scenarios} 场景 /{" "}
                {data.diff.summary.total_g_causes} 原因（已覆盖{" "}
                {data.diff.summary.covered} · 新增{" "}
                {data.diff.summary.new_candidate}）
              </span>
            )}
          </div>
        )}
      </div>

      {/* Connected 8-stage flow bar with explicit Algo vs LLM tags */}
      <nav className="rr-stage-stepper" aria-label="RR 单用例流水线阶段">
        {STAGES.map((item, idx) => {
          const usedLlm =
            item.llmStageKey && callsByStage.has(item.llmStageKey);
          const count = stageCount(item.key);
          return (
            <Fragment key={item.key}>
              <button
                type="button"
                className={`rr-stage-step ${stage === item.key ? "is-active" : ""}`}
                onClick={() => switchStage(item.key)}
              >
                <span className="rr-stage-top">
                  <span className="rr-stage-code">{item.code}</span>
                  <span className="rr-stage-name">{item.label}</span>
                  {count !== null && (
                    <span className="rr-stage-count">{count}</span>
                  )}
                </span>
                <span
                  className={`rr-engine-pill ${usedLlm ? "is-llm" : "is-algo"}`}
                >
                  {usedLlm
                    ? "算法+LLM"
                    : item.engineKind === "agent"
                      ? "输入契约"
                      : "纯算法"}
                </span>
              </button>
              {idx < STAGES.length - 1 && (
                <span className="rr-stage-arrow" aria-hidden="true">
                  →
                </span>
              )}
            </Fragment>
          );
        })}
      </nav>

      {/* Compact causal deduction strip: Input -> How -> Next */}
      <div className="rr-deduction-banner">
        <div className="rr-deduction-main">
          <div className="rr-deduction-title">
            <strong>
              阶段 {stageMeta.code}：{stageMeta.label}
            </strong>
            <span
              className={`rr-badge ${stageCall ? "rr-tone-warn" : "rr-tone-ok"}`}
            >
              {stageCall
                ? `本次已调用 ${stageCall.requested_model} → ${stageCall.response_model}（${stageCall.total_tokens} tok · ${(stageCall.duration_ms / 1000).toFixed(1)}s）`
                : stageMeta.engineLabel}
            </span>
            <span className="rr-muted">输入：{stageMeta.inputFrom}</span>
          </div>
          <p>{stageMeta.howDeduced}</p>
        </div>
        {stageMeta.nextStage && (
          <button
            type="button"
            className="rr-next-btn"
            onClick={() => switchStage(stageMeta.nextStage!)}
          >
            推向 {stageMeta.nextLabel} →
          </button>
        )}
      </div>

      {loading && <p className="rr-status-msg" role="status">正在加载阶段数据…</p>}
      {error && <p className="rr-status-msg" role="alert">加载失败：{error}</p>}

      {/* Independent scrollable 2-column split body */}
      {!loading && !error && data && (
        <div className="rr-stage-split">
          <section className="rr-left-pane" aria-label="阶段抽取与推导结果">
            {stage === "00-input" && (
              <Stage00View
                data={data}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            )}
            {stage === "01-facts" && (
              <Stage01View
                facts={data.facts}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            )}
            {stage === "02-anchors" && (
              <Stage02View
                anchors={data.anchors}
                project={data.project}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            )}
            {stage === "03-concerns" && (
              <Stage03View
                concerns={data.concerns}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            )}
            {stage === "04-causes" && (
              <Stage04View
                causes={data.causes}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            )}
            {stage === "05-paths" && (
              <Stage05View
                paths={data.paths}
                causes={data.causes}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            )}
            {stage === "06-generated" && (
              <Stage06View
                generated={data.generated}
                causes={data.causes}
                concerns={data.concerns}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            )}
            {stage === "07-diff" && (
              <Stage07View
                diff={data.diff}
                causes={data.causes}
                existing={data.existing}
                generated={data.generated}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            )}
          </section>

          <aside className="rr-right-pane" aria-label="推导链路与数据结构检查器">
            <div className="rr-inspector-card">
              <div className="rr-inspector-head">
                <h4>上下游推导链路（点击跳转）</h4>
                <span className="rr-muted">
                  当前：<code>{selectedId || "未选择"}</code>
                </span>
              </div>
              {traceChain.length > 0 ? (
                <ol className="rr-trace-list">
                  {traceChain.map((node, idx) => (
                    <li
                      key={`${node.stage}-${node.id}-${idx}`}
                      className={node.isCurrent ? "is-current" : ""}
                    >
                      <button
                        type="button"
                        onClick={() => switchStage(node.stage, node.id)}
                      >
                        <span className="rr-trace-meta">
                          <strong>{node.stageCode}</strong>
                          <span
                            className={`rr-engine-pill ${node.engine.includes("LLM") ? "is-llm" : "is-algo"}`}
                          >
                            {node.engine}
                          </span>
                        </span>
                        <span className="rr-trace-title">{node.title}</span>
                      </button>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="rr-muted">点击左侧任意一行查看其完整上下游推导关系。</p>
              )}
            </div>

            <div className="rr-inspector-card rr-json-card">
              <div className="rr-inspector-head">
                <h4>数据结构（JSON）</h4>
                <div className="rr-view-toggle" role="group" aria-label="JSON范围切换">
                  <button
                    type="button"
                    className={jsonScope === "item" ? "is-selected" : ""}
                    onClick={() => setJsonScope("item")}
                  >
                    当前项 JSON
                  </button>
                  <button
                    type="button"
                    className={jsonScope === "stage" ? "is-selected" : ""}
                    onClick={() => setJsonScope("stage")}
                  >
                    整阶段 JSON
                  </button>
                </div>
              </div>
              <pre className="rr-json-pre">
                {JSON.stringify(
                  jsonScope === "item" && selectedObject
                    ? selectedObject
                    : fullStageJson,
                  null,
                  2,
                )}
              </pre>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}

function Stage00View({
  data,
  selectedId,
  onSelect,
}: {
  data: any;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const { project, case: kase, existing } = data;
  return (
    <div className="rr-cards-stack">
      <div className="rr-card">
        <h4>1. 增强版 SSD 步骤与控制块（点击任意行看上下游推导）</h4>
        {(kase?.controls || []).map((ctrl: any) => (
          <div key={ctrl.id} className="rr-callout">
            <strong>
              控制块 {ctrl.id}（{ctrl.kind} · 依赖：{ctrl.item_dependency} · 原子：
              {ctrl.atomic ? "是" : "否"}）
            </strong>
            <span>
              覆盖 {ctrl.step_ids.join(", ")}：{ctrl.description}
            </span>
          </div>
        ))}
        <table className="rr-table rr-clickable">
          <thead>
            <tr>
              <th>步骤</th>
              <th>类型</th>
              <th>发送/执行 → 接收</th>
              <th>操作与字段约束</th>
            </tr>
          </thead>
          <tbody>
            {(kase?.steps || []).map((st: any) => (
              <tr
                key={st.id}
                className={selectedId === st.id ? "is-selected-row" : ""}
                onClick={() => onSelect(st.id)}
              >
                <td>
                  <code>{st.id}</code>
                </td>
                <td>
                  <span
                    className={`rr-badge ${st.kind === "action" ? "rr-tone-warn" : "rr-tone-info"}`}
                  >
                    {st.kind === "action" ? "内部动作" : st.direction}
                  </span>
                </td>
                <td>
                  {st.kind === "action"
                    ? `${st.executor}（内部）`
                    : `${st.sender} → ${st.receiver}`}
                </td>
                <td>
                  <div>{st.operation}</div>
                  {st.kind === "interaction" && st.data?.length > 0 && (
                    <div className="rr-muted">
                      {st.data
                        .map(
                          (f: any) =>
                            `${f.id}${f.required ? "*" : ""}${f.constraints?.length ? `[${f.constraints.join(";")}]` : ""}`,
                        )
                        .join(" · ")}
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="rr-card">
        <h4>2. 操作契约与效果顺序表（决定失败现场残留与可否回滚）</h4>
        <table className="rr-table rr-clickable">
          <thead>
            <tr>
              <th>步骤</th>
              <th>前置准入</th>
              <th>已提交效果（按序）</th>
              <th>作用域 / 可回滚</th>
            </tr>
          </thead>
          <tbody>
            {(kase?.operation_effects || []).map((op: any) => (
              <tr
                key={op.step_id}
                className={selectedId === op.step_id ? "is-selected-row" : ""}
                onClick={() => onSelect(op.step_id)}
              >
                <td>
                  <code>{op.step_id}</code>
                </td>
                <td>
                  {op.preconditions?.length
                    ? op.preconditions.map((p: any, i: number) => (
                        <div key={i}>
                          <code>{p.kind}</code> {p.subject}：{p.predicate}
                        </div>
                      ))
                    : "—"}
                </td>
                <td>
                  {op.effects?.length
                    ? op.effects.map((e: any) => (
                        <div key={e.order}>
                          #{e.order} [{e.target}] {e.description}
                        </div>
                      ))
                    : "无副作用"}
                </td>
                <td>
                  {op.effects?.length
                    ? op.effects.map((e: any) => (
                        <span
                          key={e.order}
                          className={`rr-badge ${e.scope === "external" && !e.reversible ? "rr-tone-danger" : e.reversible ? "rr-tone-ok" : "rr-tone-warn"}`}
                        >
                          {e.scope} / {e.reversible ? "可回滚" : "不可回滚"}
                        </span>
                      ))
                    : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="rr-card">
        <h4>3. 系统边界参与者、状态转换表、决策表与隔离原文 E</h4>
        <div className="rr-chip-row">
          {(project?.participants || []).map((p: any) => (
            <span
              key={p.id}
              className={`rr-badge ${p.kind === "internal_component" ? "rr-tone-muted" : p.kind === "system" ? "rr-tone-info" : "rr-tone-ok"}`}
            >
              {p.name} ({p.kind})
            </span>
          ))}
        </div>
        <div className="rr-mini-grid">
          <div>
            <strong>状态转换表</strong>
            {(kase?.state_machines || []).map((sm: any) => (
              <div key={sm.entity} className="rr-mini-block">
                <code>{sm.entity}</code>：{sm.states.join(" / ")}
                <ul>
                  {sm.transitions.map((t: any, i: number) => (
                    <li key={i}>
                      <code>{t.from}</code> → <code>{t.to}</code>（{t.action}
                      {t.step_id ? ` @${t.step_id}` : ""}）
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <div>
            <strong>原文已有异常 E（仅 Stage 07 可读）</strong>
            <ul className="rr-cause-list">
              {(existing?.exceptions || []).map((e: any) => (
                <li key={e.id}>
                  <code>{e.id}</code>（@{e.step_id}）：{e.condition} →{" "}
                  {e.expected}
                </li>
              ))}
            </ul>
            {(kase?.decision_tables || []).map((dt: any) => (
              <div key={dt.id} className="rr-mini-block">
                <strong>决策表：{dt.operation}</strong>
                <ol>
                  {dt.priority_chain.map((r: any) => (
                    <li key={r.rank}>
                      {r.condition} → {r.outcome}
                    </li>
                  ))}
                </ol>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function Stage01View({
  facts,
  selectedId,
  onSelect,
}: {
  facts: any;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  return (
    <div className="rr-card">
      <h4>正向事实清单（共 {facts?.facts?.length || 0} 条 · 点击行追踪下游推导）</h4>
      <table className="rr-table rr-clickable">
        <thead>
          <tr>
            <th>ID</th>
            <th>步骤</th>
            <th>类型</th>
            <th>主体 / 规则谓词</th>
            <th>方式</th>
          </tr>
        </thead>
        <tbody>
          {(facts?.facts || []).map((f: any) => (
            <tr
              key={f.id}
              className={selectedId === f.id ? "is-selected-row" : ""}
              onClick={() => onSelect(f.id)}
            >
              <td>
                <code>{f.id}</code>
              </td>
              <td>
                <code>{f.step_id}</code>
              </td>
              <td>
                <span className="rr-badge rr-tone-info">{f.kind}</span>
              </td>
              <td>
                <strong>{f.subject}</strong>
                {f.field_id ? ` (${f.field_id})` : ""}：{f.predicate}
              </td>
              <td>
                <span
                  className={`rr-badge ${f.method === "model" ? "rr-tone-warn" : "rr-tone-ok"}`}
                >
                  {f.method === "model" ? "LLM" : "规则算法"}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Stage02View({
  anchors,
  project,
  selectedId,
  onSelect,
}: {
  anchors: any;
  project: any;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const pname = (id: string) =>
    project?.participants?.find((p: any) => p.id === id)?.name || id;
  return (
    <div className="rr-card">
      <h4>异常返回锚点（共 {anchors?.anchors?.length || 0} 个 · 100% 纯算法）</h4>
      <table className="rr-table rr-clickable">
        <thead>
          <tr>
            <th>ID</th>
            <th>模式</th>
            <th>步骤 / 阶段</th>
            <th>收发双方与操作</th>
            <th>依据事实</th>
          </tr>
        </thead>
        <tbody>
          {(anchors?.anchors || []).map((a: any) => (
            <tr
              key={a.id}
              className={selectedId === a.id ? "is-selected-row" : ""}
              onClick={() => onSelect(a.id)}
            >
              <td>
                <code>{a.id}</code>
              </td>
              <td>
                <span
                  className={`rr-badge ${a.mode === "existing" ? "rr-tone-ok" : a.mode === "expected_return" ? "rr-tone-warn" : "rr-tone-info"}`}
                >
                  {a.mode}
                </span>
              </td>
              <td>
                <code>{a.step_id}</code> (@{a.phase_step_id})
              </td>
              <td>
                <div>
                  {pname(a.sender)} → {pname(a.receiver)}
                </div>
                <div className="rr-muted">{a.operation}</div>
              </td>
              <td>{(a.fact_ids || []).join(", ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Stage03View({
  concerns,
  selectedId,
  onSelect,
}: {
  concerns: any;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  return (
    <div className="rr-cards-stack">
      <div className="rr-card">
        <h4>1. 维度激活自检表（证据门控：无证据不激活，防误报）</h4>
        <table className="rr-table">
          <thead>
            <tr>
              <th>维度家族</th>
              <th>状态</th>
              <th>判定理由</th>
            </tr>
          </thead>
          <tbody>
            {(concerns?.audit_matrix || []).map((row: any) => (
              <tr key={row.family}>
                <td>
                  <strong>{row.family}</strong>
                </td>
                <td>
                  <span
                    className={`rr-badge ${row.status === "activated" ? "rr-tone-ok" : "rr-tone-muted"}`}
                  >
                    {row.status}
                  </span>
                </td>
                <td>{row.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="rr-card">
        <h4>2. 已挂载关注点（共 {concerns?.concerns?.length || 0} 项 · 100% 纯算法）</h4>
        <table className="rr-table rr-clickable">
          <thead>
            <tr>
              <th>ID</th>
              <th>锚点 / 阶段</th>
              <th>关注点 Key & 标签</th>
              <th>证据事实</th>
            </tr>
          </thead>
          <tbody>
            {(concerns?.concerns || []).map((c: any) => (
              <tr
                key={c.id}
                className={selectedId === c.id ? "is-selected-row" : ""}
                onClick={() => onSelect(c.id)}
              >
                <td>
                  <code>{c.id}</code>
                </td>
                <td>
                  <code>{c.anchor_id}</code> (@{c.phase_step_id})
                </td>
                <td>
                  <div>{c.label}</div>
                  <code className="rr-muted">{c.key}</code>
                </td>
                <td>{(c.fact_ids || []).join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Stage04View({
  causes,
  selectedId,
  onSelect,
}: {
  causes: any;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  return (
    <div className="rr-card">
      <h4>异常触发原因（共 {causes?.causes?.length || 0} 条 · 100% 纯算法）</h4>
      <table className="rr-table rr-clickable">
        <thead>
          <tr>
            <th>ID</th>
            <th>关注点 / 阶段</th>
            <th>具体触发条件</th>
            <th>变体</th>
          </tr>
        </thead>
        <tbody>
          {(causes?.causes || []).map((t: any) => (
            <tr
              key={t.id}
              className={selectedId === t.id ? "is-selected-row" : ""}
              onClick={() => onSelect(t.id)}
            >
              <td>
                <code>{t.id}</code>
              </td>
              <td>
                <code>{t.concern_id}</code> (@{t.phase_step_id})
              </td>
              <td>{t.condition}</td>
              <td>
                {t.variant ? (
                  <span className="rr-badge rr-tone-warn">{t.variant}</span>
                ) : (
                  "—"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Stage05View({
  paths,
  causes,
  selectedId,
  onSelect,
}: {
  paths: any;
  causes: any;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const causeById = new Map<string, any>(
    (causes?.causes || []).map((c: any) => [c.id, c]),
  );
  return (
    <div className="rr-card">
      <h4>失败现场残留 & 后续处理（共 {paths?.paths?.length || 0} 条）</h4>
      <table className="rr-table rr-clickable">
        <thead>
          <tr>
            <th>ID / 原因</th>
            <th>算法计算的失败现场</th>
            <th>后续处理摘要</th>
            <th>方式</th>
          </tr>
        </thead>
        <tbody>
          {(paths?.paths || []).map((p: any) => {
            const impact = IMPACT_LABELS[p.failure_impact_level] || {
              label: p.failure_impact_level,
              tone: "muted",
            };
            const cause = causeById.get(p.cause_id);
            return (
              <tr
                key={p.id}
                className={selectedId === p.id ? "is-selected-row" : ""}
                onClick={() => onSelect(p.id)}
              >
                <td>
                  <strong>
                    <code>{p.id}</code> → <code>{p.cause_id}</code>
                  </strong>
                  <div className="rr-muted">{cause?.condition}</div>
                </td>
                <td>
                  <span className={`rr-badge rr-tone-${impact.tone}`}>
                    {impact.label}
                  </span>
                  {(p.committed_effects_before_failure || []).length > 0 && (
                    <ul className="rr-effect-list">
                      {p.committed_effects_before_failure.map(
                        (e: any, i: number) => (
                          <li key={i}>
                            <code>{e.step_id}</code> [{e.scope}/
                            {e.reversible ? "可回滚" : "不可回滚"}]{" "}
                            {e.description}
                          </li>
                        ),
                      )}
                    </ul>
                  )}
                </td>
                <td>
                  <div>
                    <strong>响应：</strong>
                    {p.response?.value}
                  </div>
                  <div>
                    <strong>恢复：</strong>
                    {p.recovery?.value}
                  </div>
                </td>
                <td>
                  <span
                    className={`rr-badge ${p.derivation_method === "ecnu-max" ? "rr-tone-warn" : "rr-tone-ok"}`}
                  >
                    {p.derivation_method === "ecnu-max"
                      ? "算法+LLM"
                      : "纯规则"}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Stage06View({
  generated,
  causes,
  concerns,
  selectedId,
  onSelect,
}: {
  generated: any;
  causes: any;
  concerns: any;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  const causeById = new Map<string, any>(
    (causes?.causes || []).map((c: any) => [c.id, c]),
  );
  const concernById = new Map<string, any>(
    (concerns?.concerns || []).map((c: any) => [c.id, c]),
  );
  return (
    <div className="rr-cards-stack">
      {(generated?.scenarios || []).map((sc: any) => {
        const impact = IMPACT_LABELS[sc.failure_impact_level] || {
          label: sc.failure_impact_level,
          tone: "muted",
        };
        return (
          <article
            key={sc.id}
            className={`rr-scenario-card ${selectedId === sc.id ? "is-selected-card" : ""}`}
            onClick={() => onSelect(sc.id)}
          >
            <header>
              <code>{sc.id}</code>
              <span
                className={`rr-badge ${sc.level === "L2" ? "rr-tone-danger" : "rr-tone-info"}`}
              >
                {sc.level}
              </span>
              <span className={`rr-badge rr-tone-${impact.tone}`}>
                {impact.label}
              </span>
              <span
                className={`rr-badge ${sc.derivation_method === "ecnu-max" ? "rr-tone-warn" : "rr-tone-ok"}`}
              >
                {sc.derivation_method === "ecnu-max" ? "含 LLM 推导" : "纯规则"}
              </span>
              <span className="rr-muted">
                @{sc.phase_step_id} · {sc.anchor_id}
              </span>
            </header>
            <h5>{sc.title}</h5>
            <p className="rr-expected">{sc.expected}</p>
            <div className="rr-chip-row">
              {(sc.concern_ids || []).map((cid: string) => (
                <span key={cid} className="rr-code-chip">
                  {concernById.get(cid)?.label || cid}
                </span>
              ))}
            </div>
            <ul className="rr-cause-list">
              {(sc.cause_ids || []).map((tid: string) => (
                <li key={tid}>
                  <code>{tid}</code> {causeById.get(tid)?.condition}
                </li>
              ))}
            </ul>
          </article>
        );
      })}
    </div>
  );
}

function Stage07View({
  diff,
  causes,
  existing,
  generated,
  selectedId,
  onSelect,
}: {
  diff: any;
  causes: any;
  existing: any;
  generated: any;
  selectedId: string;
  onSelect: (id: string) => void;
}) {
  if (!diff)
    return <p className="rr-muted">当前运行未提供 existing.json，已跳过 Stage 07。</p>;
  const causeById = new Map<string, any>(
    (causes?.causes || []).map((c: any) => [c.id, c]),
  );
  const scById = new Map<string, any>(
    (generated?.scenarios || []).map((s: any) => [s.id, s]),
  );
  const exById = new Map<string, any>(
    (existing?.exceptions || []).map((e: any) => [e.id, e]),
  );
  const sum = diff.summary || {};

  return (
    <div className="rr-cards-stack">
      <div className="rr-kpi-row">
        <div className="rr-kpi">
          <span>G 场景 / 原因</span>
          <strong>
            {sum.total_g_scenarios} / {sum.total_g_causes}
          </strong>
        </div>
        <div className="rr-kpi rr-tone-ok">
          <span>原文已覆盖 (covered)</span>
          <strong>{sum.covered}</strong>
        </div>
        <div className="rr-kpi rr-tone-info">
          <span>本方法新增补全</span>
          <strong>{sum.new_candidate}</strong>
        </div>
        <div className="rr-kpi">
          <span>原文 E 命中</span>
          <strong>
            {sum.matched_existing_e} / {sum.total_existing_e}
          </strong>
        </div>
      </div>

      <div className="rr-card">
        <h4>逐原因 E vs G 对照（点击行查看完整追溯链）</h4>
        <table className="rr-table rr-clickable">
          <thead>
            <tr>
              <th>G 场景 / 原因</th>
              <th>状态</th>
              <th>命中原文 E</th>
              <th>判定方式与理由</th>
            </tr>
          </thead>
          <tbody>
            {(diff.items || []).map((it: any) => {
              const badge = DIFF_LABELS[it.status] || {
                label: it.status,
                tone: "muted",
              };
              const sc = scById.get(it.scenario_id);
              const c = causeById.get(it.cause_id);
              return (
                <tr
                  key={it.cause_id}
                  className={selectedId === it.cause_id ? "is-selected-row" : ""}
                  onClick={() => onSelect(it.cause_id)}
                >
                  <td>
                    <div>
                      <code>{it.scenario_id}</code> → <code>{it.cause_id}</code>{" "}
                      {c?.condition}
                    </div>
                    <div className="rr-muted">{sc?.title}</div>
                  </td>
                  <td>
                    <span className={`rr-badge rr-tone-${badge.tone}`}>
                      {badge.label}
                    </span>
                  </td>
                  <td>
                    {(it.exception_ids || []).length
                      ? it.exception_ids.map((eid: string) => (
                          <div key={eid}>
                            <code>{eid}</code> {exById.get(eid)?.condition}
                          </div>
                        ))
                      : "—（原文漏写）"}
                  </td>
                  <td>
                    <span
                      className={`rr-badge ${it.method === "ecnu-max" ? "rr-tone-warn" : "rr-tone-ok"}`}
                    >
                      {it.method === "ecnu-max" ? "LLM" : "算法"}
                    </span>{" "}
                    {it.reason}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
