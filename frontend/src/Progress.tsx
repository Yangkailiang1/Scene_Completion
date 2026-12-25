import { IsolationGaps } from "./Origins";
import { Timing, TimeDetail, clock, duration } from "./Timing";
import { useEffect, useState } from "react";
import {
  Check,
  Search,
  ChevronRight,
  Network,
  Layers3,
  FileCheck2,
  RotateCcw,
  ArrowUpRight,
  GitBranch,
} from "lucide-react";
import {
  Row,
  Context,
  name,
  steps,
  Tag,
  Warn,
  Json,
  Empty,
  options,
  useRead,
} from "./common";
import { missing } from "./Issues";
function Stage({
  ctx,
  cid,
  i,
  jump,
}: {
  ctx: Context;
  cid: string;
  i: number;
  jump: (id: string) => void;
}) {
  const [status, set] = useState("");
  const r = useRead<Row[]>(
    ctx.root + "/cases/" + cid + "/stages/" + i,
    ctx.version,
    true,
  );
  const list = r.value || [];
  return (
    <>
      {i === 3 && (
        <div className="row wrap">
          {["", "enabled", "skipped", "missing_input", "error"].map((v) => (
            <button key={v} aria-pressed={status === v} onClick={() => set(v)}>
              {name(v) || "全部"}{" "}
              {list.filter((a) => !v || a.status === v).length}
            </button>
          ))}
        </div>
      )}
      {r.error && <Warn text={r.error} />}
      {!list.length && <Empty text="暂无记录" />}
      {list
        .filter((a) => !status || a.status === status)
        .map((a, j) => (
          <section key={j}>
            <div className="line">
              <strong>{a.template_id || name(a.concern) || a.step_id}</strong>
              {a.status && <Tag value={a.status} />}
            </div>
            <p>{a.explanation || a.reason || a.response || a.step_id}</p>
            {i === 7 && (
              <button onClick={() => jump(a.scenario_id)}>查看场景</button>
            )}
            {!ctx.progress.baseline && (i === 1 || a.status === "skipped") && (
              <button
                onClick={() =>
                  missing(ctx, {
                    case_id: cid,
                    step_id: a.step_id,
                    decision_id: a.decision_id,
                    expected_concern: a.concern || "",
                    expected_group: a.group,
                    explanation: a.explanation,
                  })
                }
              >
                {i === 1 ? "记录漏报" : "标记误跳过"}
              </button>
            )}
            <Json data={a} />
          </section>
        ))}
    </>
  );
}
export function Metrics({ ctx }: { ctx: Context }) {
  const { value: s, error } = useRead(ctx.root + "/stats", ctx.version);
  if (!s) return <Empty text={error || "读取中…"} />;
  return (
    <>
      <h3>七步记录数</h3>
      {s.funnel.map((f: Row) => (
        <p className="line" key={f.step}>
          <span>
            {steps[f.step - 1]} · {f.cases} 个用例
          </span>
          <strong>{f.count ?? "—"}</strong>
        </p>
      ))}
      <h3>输入约束来源</h3>
      {Object.entries<Row>(s.validation_source).map(([k, v]) => (
        <p key={k}>
          {name(k)}　{v.count} 条　
          {v.ratio === null ? "—" : Math.round(v.ratio * 100) + "%"}
        </p>
      ))}
      <h3>核验记录</h3>
      <p>
        已核验 {s.reviews.reviewed} / {s.reviews.total}　沿用{" "}
        {s.reviews.inherited}　漏报 {s.reviews.missing}
      </p>
      <Json data={s.reviews} title="核验率及问题归因" />
      <Json data={s.matrix} title="用例和模板分布" />
      <Json data={s.skipped} title="跳过原因及证据" />
    </>
  );
}
export function Progress({
  ctx,
  live,
  jump,
  review,
}: {
  ctx: Context;
  live: Row;
  jump: (sid: string) => void;
  review: (cid: string) => void;
}) {
  const p = ctx.progress;
  const [tick, bump] = useState(0);
  const times = useRead(ctx.root + "/timing", ctx.version + tick);
  const totals = new Map<string, Row>(
    times.value?.cases.map((r: Row) => [r.case_id, r]),
  );
  const active = times.value?.run?.state === "running";
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => bump((n) => n + 1), 1500);
    return () => window.clearInterval(timer);
  }, [active]);
  const timing = new Map<string, Row>(
    times.value?.cells.map((r: Row) => [r.case_id + "/" + r.step_no, r]),
  );

  const [q, search] = useState(""),
    [status, set] = useState("");
  const list: Row[] = p.cases.filter(
    (c: Row) =>
      (c.case_id + c.name).toLowerCase().includes(q.toLowerCase()) &&
      (!status || (status === "problem" ? c.problems : c.state === status)),
  );
  const total =
    live.ready.length + live.pending.length + Object.keys(live.errors).length;
  const percent = (n: number, m: number) => (m ? Math.round((n / m) * 100) : 0);
  const done = p.cases.filter((c: Row) =>
    ["done", "reached"].includes(c.state),
  ).length;
  const target = p.cases.filter((c: Row) => c.state !== "excluded").length;
  const open = (c: Row, i: number) =>
    ctx.open({
      title: c.case_id + " · " + steps[i - 1],
      body: (
        <>
          <TimeDetail row={timing.get(c.case_id + "/" + i)} />
          <Stage ctx={ctx} cid={c.case_id} i={i} jump={jump} />
        </>
      ),
    });
  const rv = p.reviews;
  return (
    <>
      <div className="cards">
        <article>
          <div className="line">
            <span>
              <Network />
              前置映射
            </span>
            <Tag
              value={
                total && live.ready.length === total ? "输入已齐" : "等待输入"
              }
            />
          </div>
          <p>
            <b>{live.ready.length}</b> / {total} 个用例
          </p>
          <progress max={100} value={percent(live.ready.length, total)} />
        </article>
        <article>
          <div className="line">
            <span>
              <Layers3 />
              算法执行
            </span>
            <small>
              {p.committed} / {p.planned} 步
            </small>
          </div>
          <p>
            <b>
              {percent(p.committed, p.planned)}
              <em>%</em>
            </b>
            　{done} / {target} 个用例已完成
          </p>
          <progress max={100} value={percent(p.committed, p.planned)} />
        </article>
        <article>
          <div className="line">
            <span>
              <FileCheck2 />
              场景核验
            </span>
            <button className="link" onClick={() => review("")}>
              查看场景
              <ArrowUpRight size={16} />
            </button>
          </div>
          <p>
            <b>{p.total}</b> 条场景　 ·　已核验 {rv.reviewed} 条
          </p>
          <progress max={100} value={percent(rv.reviewed, p.total)} />
        </article>
      </div>
      <IsolationGaps rows={p.isolation_gaps} />
      {times.error && <Warn text={times.error} />}
      <Timing ctx={ctx} data={times.value} runs={live.runs || []} />
      <div className="panel matrix">
        <div className="line head">
          <h2>
            用例执行矩阵 <small>{list.length} 个用例</small>
          </h2>
          <div className="row">
            <label className="search">
              <Search size={16} />
              <input
                value={q}
                onChange={(e) => search(e.target.value)}
                placeholder="搜索用例名称或编号"
              />
            </label>
            <select value={status} onChange={(e) => set(e.target.value)}>
              <option value="">全部状态</option>
              <option value="problem">判定有问题</option>
              {options(["done", "reached", "failed", "running", "excluded"])}
              <option value="pending">等待执行</option>
            </select>
          </div>
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>用例</th>
                {steps.map((t, i) => (
                  <th key={t}>
                    <small>0{i + 1}</small> {t}
                  </th>
                ))}
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              {list.map((c) => (
                <tr key={c.case_id}>
                  <td>
                    <button className="bare" onClick={() => review(c.case_id)}>
                      <div>
                        {c.name}
                        <small>
                          {c.case_id}
                          {totals.get(c.case_id)?.executed_ns != null
                            ? " · " +
                              duration(totals.get(c.case_id)?.executed_ns)
                            : ""}
                        </small>
                      </div>
                      <ChevronRight size={15} />
                    </button>
                  </td>
                  {steps.map((t, i) => {
                    const time = timing.get(c.case_id + "/" + (i + 1));
                    const a = c.stages[i],
                      failed = c.state === "failed" && i === c.stages.length;
                    return (
                      <td key={t}>
                        {a ? (
                          <button
                            className={
                              "cell " +
                              (a.reused ? "reuse " : "") +
                              (i === 6 ? "result" : "") +
                              (i === 2 && c.problems ? " warning" : "")
                            }
                            title={
                              a.count +
                              " 条" +
                              (a.reused ? " · 复用 " + c.reused_from : "")
                            }
                            aria-label={c.case_id + " " + t}
                            onClick={() => open(c, i + 1)}
                          >
                            {i === 6 ? (
                              <>
                                {a.count} <ArrowUpRight size={14} />
                              </>
                            ) : (
                              <>
                                {a.reused ? (
                                  <RotateCcw size={14} />
                                ) : (
                                  <Check size={16} />
                                )}{" "}
                                {a.count}
                              </>
                            )}
                            <small>{a.reused ? "复用" : clock(time)}</small>
                          </button>
                        ) : failed ? (
                          <button
                            className="warning"
                            onClick={() =>
                              ctx.open({
                                title: "执行失败",
                                body: (
                                  <>
                                    <TimeDetail row={time} />
                                    <p>{c.error}</p>
                                  </>
                                ),
                              })
                            }
                          >
                            失败 <small>{clock(time)}</small>
                          </button>
                        ) : (
                          <small>
                            {c.state === "excluded" || i >= p.requested_until
                              ? "—"
                              : time &&
                                  [
                                    "running",
                                    "interrupted",
                                    "writing",
                                  ].includes(time.state)
                                ? clock(time)
                                : "等待"}
                          </small>
                        )}
                      </td>
                    );
                  })}
                  <td>
                    <Tag value={c.state === "pending" ? "等待执行" : c.state} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!list.length && <Empty text="没有符合条件的用例" />}
        <div className="legend row">
          <span>
            <Check />
            已提交
          </span>
          <span>
            <RotateCcw />
            复用
          </span>
          <span>
            <GitBranch />
            点击步骤查看记录与判定依据
          </span>
        </div>
      </div>
      {live.mapping?.errors && Object.keys(live.mapping.errors).length > 0 && (
        <Json title="映射问题" data={live.mapping.errors} />
      )}
    </>
  );
}
