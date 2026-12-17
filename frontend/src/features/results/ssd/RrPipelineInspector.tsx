import { useEffect, useMemo, useState, useRef, type ReactNode } from "react";
import {
  ChevronRight,
  ArrowDown,
  Info,
  Braces,
  GitBranch,
  FileText,
} from "lucide-react";
import { getRrSingleCase } from "./api";
import {
  type Doc,
  type Row,
  category,
  impacts,
  makeRows,
  methods,
  numberOf,
  relatedRows,
  stageDocs,
  stages,
} from "./rrRecords";
import "./rr-inspector.css";

const topics = ["推导过程", "JSON", "原文依据"];
const icons = [GitBranch, Braces, FileText];
const four = [
  ["response", "响应"],
  ["flow", "流程"],
  ["state", "状态"],
  ["recovery", "恢复"],
];
const origins: Record<string, string> = {
  explicit: "原文",
  derived: "推导",
  default_policy: "建议",
};
function Method({ value }: { value: string }) {
  return (
    <span className={"rr-method " + value}>{methods[value] || value}</span>
  );
}

function RunDetails({ data, close }: { data: Doc; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  const usage = data.trace?.usage || data.run_meta || {};
  const issues = [
    ...(data.generated?.pending || []),
    ...(data.diff?.pending || []),
  ];
  return (
    <dialog
      ref={ref}
      className="rr-details"
      onCancel={close}
      aria-label="运行详情"
    >
      <header>
        <b>运行详情</b>
        <button onClick={close}>关闭</button>
      </header>
      <h4>输入与运行</h4>
      <p>
        {data.case?.case_id} · {data.generated?.run_id} ·{" "}
        {data.generated?.rule_version}
      </p>
      <p>
        {data.extraction_meta?.extraction_mode || "上游交付"}{" "}
        {data.extraction_meta?.notes?.join(" ")}
      </p>
      {data.trace?.historical && (
        <p>历史记录按已保存的引用还原。未记录的调用信息无法补算。</p>
      )}
      <h4>模型使用</h4>
      <p>
        尝试 {usage.model_calls || 0} · 成功 {usage.successful ?? "—"} · 失败{" "}
        {usage.failed ?? "—"} · 回退 {usage.fallbacks ?? "—"} · 采用{" "}
        {usage.adopted ?? "—"} · 已记录 {usage.total_tokens || 0} tokens
      </p>
      {usage.calls?.map((x: Doc, i: number) => (
        <article key={i}>
          <b>
            {x.stage} ·{" "}
            {x.status === "failed"
              ? "失败"
              : x.adopted_ids?.length
                ? "已采用"
                : "未采用"}
          </b>
          <p>
            {x.requested_model || "未记录"} → {x.response_model || "未记录"} ·{" "}
            {x.duration_ms ?? "—"} ms · {x.total_tokens ?? "—"} tokens
          </p>
          <p>
            {x.task} {x.error_type}
          </p>
          <p>{x.adopted_ids?.join("、")}</p>
        </article>
      ))}
      <h4>待确认 · {issues.length}</h4>
      {issues.map((x: Doc) => (
        <p key={x.id}>{x.reason}</p>
      ))}
      {data.run_meta?.diff_error && (
        <p>原文对照未完成 {JSON.stringify(data.run_meta.diff_error)}</p>
      )}
      <details>
        <summary>关注点适用性检查</summary>
        {data.concerns?.audit_matrix?.map((x: Doc) => (
          <p key={x.family}>
            {x.family} · {x.reason}
          </p>
        ))}
      </details>
    </dialog>
  );
}

function InputExplanation({ row }: { row: Row }) {
  const x = row.raw;
  switch (row.kind) {
    case "effect":
      return (
        <>
          <p>
            前置条件决定能否执行。操作效果用于判断后续失败时已发生哪些业务变化。
          </p>
          <h4>执行前须满足</h4>
          {x.preconditions?.map((p: Doc, i: number) => (
            <p key={i}>{p.predicate}</p>
          ))}
          {!x.preconditions?.length && <p>未记录前置条件</p>}
          <h4>执行成功后</h4>
          {x.effects?.map((e: Doc, i: number) => (
            <article key={i}>
              <strong>{e.description}</strong>
              <p>
                顺序 {e.order} · {e.scope === "external" ? "外部" : "本地"} ·{" "}
                {e.reversible ? "可撤销" : "不可直接撤销"}
              </p>
            </article>
          ))}
          {!x.effects?.length && <p>未记录业务状态变化</p>}
        </>
      );
    case "state":
      return (
        <>
          <p>
            已记录的状态迁移。当前脚本用状态集合辅助判断前置条件，未逐条推导迁移异常。
          </p>
          {x.transitions?.map((t: Doc, i: number) => (
            <article key={i}>
              <strong>
                {t.from} → {t.to}
              </strong>
              <p>
                {t.step_id || "未关联步骤"} · {t.action}
              </p>
            </article>
          ))}
          {!x.transitions?.length && <p>只提供了状态枚举。</p>}
        </>
      );
    case "decision":
      return (
        <>
          <p>
            {x.step_id} ·
            按优先级选择业务处理。当前只记录规则，未命中时按兜底处理，不自动判为异常。
          </p>
          {x.priority_chain?.map((t: Doc, i: number) => (
            <article key={i}>
              <strong>
                {t.rank} · {t.condition}
              </strong>
              <p>{t.outcome}</p>
            </article>
          ))}
          {x.fallback && (
            <p>
              兜底 · {x.fallback.condition} → {x.fallback.action}
            </p>
          )}
        </>
      );
    case "control":
      return (
        <>
          <p>{row.sub}</p>
          {x.kind === "loop" && (
            <p>
              {x.item_dependency === "sequential"
                ? "顺序执行，分别检查首项和中途失败"
                : x.item_dependency === "independent"
                  ? "独立处理"
                  : "依赖关系未确认"}{" "}
              ·{" "}
              {x.atomic === undefined
                ? "未声明原子性"
                : x.atomic
                  ? "整体原子"
                  : "非原子"}
            </p>
          )}
        </>
      );
    case "context":
    case "shared":
      return (
        <p>
          {x.step_id || "用例范围"} ·{" "}
          {x.kind === "handling"
            ? "统一处理约定，用于决定失败后的响应、流程、状态与恢复方式"
            : "补充字段或操作未表达的业务约束"}
        </p>
      );
    default:
      return <p>{row.sub}</p>;
  }
}

function Details({
  data,
  row,
  rows,
  go,
}: {
  data: Doc;
  row: Row;
  rows: Row[];
  go: (r: Row) => void;
}) {
  const [tab, setTab] = useState(0),
    [whole, setWhole] = useState(false);
  const rel = useMemo(() => relatedRows(rows, row), [rows, row]);
  const x = row.raw;
  const call = data.trace?.usage?.calls?.find(
    (t: Doc) => t.id === row.trace.model_call_id,
  );
  const sources = [
    ...(data.project?.sources || []),
    ...(data.case?.sources || []),
    ...(row.stage === 7 ? data.existing?.sources || [] : []),
  ];
  const refs = new Set(
    [
      ...rel.filter(
        (r) =>
          r.stage < row.stage || (row.stage === 7 && r.kind === "exception"),
      ),
      row,
    ].flatMap((r) => r.trace.source_ids || r.raw.source_ids || []),
  );
  const evidence = sources.filter((s: Doc) => refs.has(s.id));
  const json = whole ? stageDocs(data)[row.stage] : x;
  const input = row.stage === 0;
  const section = (up: boolean) =>
    (row.stage === 6 ? [4, 3, 5, 2, 1, 0] : stages.map((_, i) => i)).map(
      (i) => {
        const label = stages[i];
        const subset = rel.filter(
          (r) =>
            r.stage === i &&
            (up
              ? i < row.stage || r.kind === "exception"
              : i > row.stage ||
                (r.kind === "diff" && row.kind === "exception")),
        );
        if (!subset.length) return null;
        return (
          <details open key={label} className="rr-link-group">
            <summary>
              {numberOf(i)} {label} · {subset.length}
            </summary>
            {subset.map((r) => (
              <button key={r.key} onClick={() => go(r)}>
                <b>{r.id}</b>
                <span>{r.title}</span>
                <ChevronRight size={14} />
              </button>
            ))}
          </details>
        );
      },
    );
  return (
    <aside className="rr-side" aria-label="当前记录">
      <div className="rr-subtabs">
        {topics.map((name, i) => {
          const Icon = icons[i];
          return (
            <button
              key={name}
              aria-pressed={tab === i}
              onClick={() => setTab(i)}
            >
              <Icon size={14} />
              {name}
            </button>
          );
        })}
      </div>
      <div
        className="rr-scroll rr-inspect-body"
        key={row.key + tab}
        tabIndex={0}
      >
        <header>
          <strong>{row.id}</strong> <Method value={row.method} />
          {data.trace?.historical && <small>历史引用还原</small>}
        </header>
        <h3>{row.title}</h3>
        {tab === 1 ? (
          <>
            <div className="rr-segments">
              <button aria-pressed={!whole} onClick={() => setWhole(false)}>
                当前记录
              </button>
              <button aria-pressed={whole} onClick={() => setWhole(true)}>
                完整阶段
              </button>
            </div>
            <pre>{JSON.stringify(json, null, 2)}</pre>
          </>
        ) : tab === 2 ? (
          <>
            {evidence.length ? (
              evidence.map((s: Doc) => (
                <article key={s.id}>
                  <b>
                    {s.id} · {s.layer}
                  </b>
                  <p>
                    {s.document} {s.location}
                  </p>
                  <blockquote>{s.quote || "仅提供了原文位置"}</blockquote>
                </article>
              ))
            ) : (
              <p>此记录没有可定位的原文。</p>
            )}
          </>
        ) : (
          <>
            <div className="rr-explain">
              <p>{row.trace.reason || "历史数据未记录推导依据"}</p>
              {row.trace.rule_id && <small>规则 {row.trace.rule_id}</small>}
              {call && (
                <p>
                  {call.task} · {call.requested_model} →{" "}
                  {call.response_model || "未记录"} · 已采用
                </p>
              )}
              {["mixed", "llm"].includes(row.method) && (
                <details className="rr-model-evidence">
                  <summary>模型参与依据与采用结果</summary>
                  <p>{call ? "调用 " + call.id : "未保存对应的调用记录"}</p>
                  <strong>可追溯的输入依据</strong>
                  {row.refs.length || evidence.length ? (
                    <pre>
                      {JSON.stringify(
                        {
                          inputs: rows
                            .filter((r) => row.refs.includes(r.key))
                            .map((r) => ({ ref: r.key, record: r.raw })),
                          sources: evidence,
                        },
                        null,
                        2,
                      )}
                    </pre>
                  ) : (
                    <p>没有记录输入依据。</p>
                  )}
                  <strong>经校验后采用的结构化结果</strong>
                  <pre>{JSON.stringify(x, null, 2)}</pre>
                </details>
              )}
              {x.safety_override && <p>{x.safety_override}</p>}
            </div>
            {input && row.kind === "step" && (
              <>
                <dl>
                  {(x.kind === "action"
                    ? [
                        ["执行方", x.executor],
                        ["所属请求", x.request_id],
                      ]
                    : [
                        ["发送方", x.sender],
                        ["接收方", x.receiver],
                        ["操作", x.operation],
                        ["数据", x.data?.map((v: Doc) => v.id).join("、")],
                      ]
                  ).map(([k, v]) => (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>{v || "—"}</dd>
                    </div>
                  ))}
                </dl>
                {x.data?.map((v: Doc) => (
                  <p key={v.id}>
                    <b>{v.name}</b>
                    {[
                      v.type,
                      v.required ? "必填" : null,
                      ...(v.constraints || []),
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                ))}
              </>
            )}
            {input && row.kind !== "step" && <InputExplanation row={row} />}
            {row.stage > 0 && row.stage < 5 && <p>{row.sub}</p>}
            {row.stage === 2 && (
              <p>
                所属请求 {x.request_id || "待确认"} · 触发位置 {x.phase_step_id}
                。这里定位关注点的挂载位置，原文异常见 07 对照。
              </p>
            )}
            {row.stage === 5 && (
              <>
                <h4>{impacts[x.failure_impact_level]}</h4>
                {x.committed_effects_before_failure?.map(
                  (e: Doc, i: number) => (
                    <p key={i}>
                      {e.step_id} · {e.description}
                    </p>
                  ),
                )}
                <dl>
                  {four.map(([k, name]) => (
                    <div key={k}>
                      <dt>{name}</dt>
                      <dd>
                        {x[k]?.value || "未声明"}{" "}
                        {x[k]?.origin && <small>{origins[x[k].origin]}</small>}
                      </dd>
                    </div>
                  ))}
                </dl>
              </>
            )}
            {row.stage === 6 && (
              <dl>
                {x.expected?.split("；").map((part: string, i: number) => (
                  <div key={i}>
                    <dd>{part}</dd>
                  </div>
                ))}
              </dl>
            )}
            {row.stage === 7 && <p>{row.sub}</p>}
            {row.stage > 0 && row.kind !== "exception" && (
              <>
                <h4>
                  <GitBranch size={15} />
                  上游依据
                </h4>
                {section(true)}
              </>
            )}
            {row.stage < 6 || row.kind === "exception" ? (
              <>
                <h4>
                  <ArrowDown size={15} />
                  后续推导
                </h4>
                {rel.some((r) => r.stage > row.stage || r.kind === "diff") ? (
                  section(false)
                ) : (
                  <p>没有直接关联的下游记录。</p>
                )}
              </>
            ) : null}
          </>
        )}
      </div>
    </aside>
  );
}

export function RrPipelineInspector({
  project,
  index,
  navigation,
  initialCase,
  onCaseChange,
}: {
  project: string;
  index: Doc;
  navigation?: ReactNode;
  initialCase?: string;
  onCaseChange?: (cid: string) => void;
}) {
  const cases: Doc[] = index.cases || [];
  const [caseId, setCaseId] = useState(
    cases.find((c) => c.case_id === initialCase)?.case_id ||
      cases[0]?.case_id ||
      "",
  );
  const [data, setData] = useState<Doc | null>(null),
    [error, setError] = useState("");
  const [stage, setStage] = useState(0),
    [focus, setFocus] = useState("");
  const [details, setDetails] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const rows = useMemo(() => (data ? makeRows(data) : []), [data]);
  const filtered = rows.filter((r) => r.stage === stage);
  const selected = filtered.find((r) => r.key === focus) || filtered[0];
  const go = (r: Row) => {
    setStage(r.stage);
    setFocus(r.key);
  };
  useEffect(() => {
    let live = true;
    setData(null);
    setError("");
    setStage(0);
    setFocus("");
    if (caseId)
      getRrSingleCase(project, caseId)
        .then((d) => {
          if (live) setData(d);
        })
        .catch((e) => {
          if (live) setError(String(e));
        });
    return () => {
      live = false;
    };
  }, [project, caseId, index]);
  useEffect(() => {
    if (!list.current) return;
    if (!focus) list.current.scrollTop = 0;
    else
      list.current
        .querySelector('[aria-current="true"]')
        ?.scrollIntoView?.({ block: "nearest" });
  }, [stage, focus]);
  const count = (i: number) =>
    rows.filter(
      (r) =>
        r.stage === i &&
        (i !== 0 || r.kind === "step") &&
        (i !== 7 || r.kind === "diff"),
    ).length;
  const hasE = !!(data?.diff || data?.existing);
  const calls =
    data?.trace?.usage?.calls?.filter((c: Doc) =>
      c.stage.startsWith(numberOf(stage) + "-"),
    ) || [];
  const models = filtered.filter((r) =>
    ["llm", "mixed"].includes(r.method),
  ).length;
  const demo = rows[0]?.method === "demo";
  return (
    <div className="management-view results-view rr-pipeline-view">
      <div className="results-compact-controls rr-top">
        {navigation}
        <select
          aria-label="选择流水线用例"
          value={caseId}
          onChange={(e) => {
            setCaseId(e.target.value);
            onCaseChange?.(e.target.value);
          }}
        >
          {cases.map((c) => (
            <option key={c.case_id} value={c.case_id}>
              {c.case_id} · {c.name}
            </option>
          ))}
        </select>
        {hasE && (
          <button
            className="rr-compare"
            aria-pressed={stage === 7}
            onClick={() => {
              setStage(stage === 7 ? 6 : 7);
              setFocus("");
            }}
          >
            07 原文对照
          </button>
        )}
        <button
          className="rr-run"
          onClick={() => setDetails(true)}
          disabled={!data}
        >
          <Info size={14} />
          运行详情
        </button>
      </div>
      {details && data && (
        <RunDetails data={data} close={() => setDetails(false)} />
      )}
      {!data ? (
        <p role="status">
          {error || (!caseId ? "无可用用例" : "正在加载用例…")}
        </p>
      ) : (
        <>
          <nav className="rr-stage-nav" aria-label="生成阶段">
            {stages.slice(0, 7).map((s, i) => (
              <button
                key={s}
                aria-pressed={stage === i}
                onClick={() => {
                  setStage(i);
                  setFocus("");
                }}
              >
                <small>{numberOf(i)}</small>
                {s}
                <b>{count(i)}</b>
              </button>
            ))}
          </nav>
          <div className="rr-layout">
            <section className="rr-main" aria-label="阶段抽取结果">
              <div className="rr-list-title">
                <strong>{stages[stage]}</strong>
                <span>
                  {stage === 0
                    ? count(0) +
                      " 步 · " +
                      (filtered.length - count(0)) +
                      " 项补充材料"
                    : filtered.length + " 条"}
                </span>
                <span>
                  {stage === 0 && demo
                    ? data.extraction_meta?.extraction_mode?.includes(
                        "fallback",
                      )
                      ? "抽取失败 · 预置样例"
                      : "预置演示输入"
                    : models
                      ? "模型参与 " + models + " 条"
                      : calls.length
                        ? "模型未采用"
                        : " "}
                </span>
              </div>
              <div className="rr-scroll rr-list" ref={list} tabIndex={0}>
                {filtered.map((r, i) => (
                  <div key={r.key}>
                    {category[r.kind] && filtered[i - 1]?.kind !== r.kind && (
                      <h5>{category[r.kind]}</h5>
                    )}
                    <button
                      data-record={r.key}
                      aria-current={selected.key === r.key}
                      onClick={() => setFocus(r.key)}
                    >
                      <b>{r.id}</b>
                      <span>
                        <strong>{r.title}</strong>
                        {r.sub && <small>{r.sub}</small>}
                      </span>
                      <Method value={r.method} />
                    </button>
                  </div>
                ))}
                {!filtered.length && <p>当前阶段没有产生记录。</p>}
                {stageDocs(data)[stage]?.pending?.map((x: Doc) => (
                  <p key={x.id}>待确认 · {x.reason}</p>
                ))}
              </div>
            </section>
            {selected ? (
              <Details data={data} row={selected} rows={rows} go={go} />
            ) : (
              <aside className="rr-scroll rr-inspect-body">
                <h4>完整阶段 JSON</h4>
                <pre>{JSON.stringify(stageDocs(data)[stage], null, 2)}</pre>
              </aside>
            )}
          </div>
        </>
      )}
    </div>
  );
}
