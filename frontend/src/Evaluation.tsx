import { useState, useEffect } from "react";
import {
  Row,
  Context,
  useRead,
  Empty,
  Warn,
  Json,
  evaluationStatus,
} from "./common";
import { missing } from "./Issues";
export function Evaluation({ ctx }: { ctx: Context }) {
  const root = ctx.root + "/evaluations";
  const [tick, reload] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!document.hidden) reload((n) => n + 1);
    }, 8000);
    return () => window.clearInterval(timer);
  }, []);
  const published = useRead<Row[]>(root, ctx.version + tick);
  const [cid, caseFilter] = useState(""),
    [step, stepFilter] = useState("");
  const [chosen, choose] = useState(""),
    [cat, filter] = useState(""),
    [group, set] = useState(""),
    [page, next] = useState(0);
  const id = chosen || published.value?.[0]?.eval_id;
  const r = useRead(
    id
      ? root +
          "/" +
          id +
          "/rows?case_id=" +
          encodeURIComponent(cid) +
          "&step_id=" +
          encodeURIComponent(step) +
          "&category=" +
          cat +
          "&set=" +
          group +
          "&offset=" +
          page * 50
      : "",
  );
  const d = r.value;
  if (published.error || r.error)
    return <Warn text={published.error || r.error || ""} />;
  if (!id)
    return (
      <div className="panel">
        <Empty text="未评估 · 等待内网 Agent 发布本轮三方评审" />
      </div>
    );
  const select = (key: string) => {
    filter("");
    set(key);
    next(0);
  };
  return (
    <div className="panel pad">
      <div className="line">
        <h2>场景评审</h2>
        <select
          value={id}
          onChange={(e) => {
            choose(e.target.value);
            select("");
          }}
        >
          {published.value?.map((x) => (
            <option key={x.eval_id}>{x.eval_id}</option>
          ))}
        </select>
      </div>
      <div className="row wrap">
        {Object.entries<Row>(d?.metrics || {}).map(([k, v]) => (
          <div key={k} className="metric">
            {k === "generation_validity" ? "生成有效率" : "漏报率"}　
            <b>
              {v.value == null
                ? evaluationStatus(v.status)
                : v.value.toFixed(2) + "%"}
            </b>
            　{v.status === "partial" && evaluationStatus(v.status)}{" "}
            <button
              onClick={() => select(k === "generation_validity" ? "V" : "M")}
            >
              {v.numerator}
            </button>{" "}
            /{" "}
            <button
              onClick={() => select(k === "generation_validity" ? "A" : "HM")}
            >
              {v.denominator}
            </button>
            <Json data={v} title="计分依据" />
          </div>
        ))}
      </div>
      <div className="row wrap">
        {["", "matched", "only_g", "only_gt", "only_e", "pending"].map(
          (k, i) => (
            <button
              key={k}
              aria-pressed={cat === k && !group}
              onClick={() => {
                select("");
                filter(k);
              }}
            >
              {["全部", "G 与 GT 对应", "仅 G", "仅 GT", "独立 E", "待确认"][i]}
            </button>
          ),
        )}
        {group && <strong>计分集合 {group}</strong>}
        <select
          aria-label="评审用例"
          value={cid}
          onChange={(e) => {
            caseFilter(e.target.value);
            next(0);
          }}
        >
          <option value="">全部用例</option>
          {ctx.progress.cases.map((v: Row) => (
            <option key={v.case_id}>{v.case_id}</option>
          ))}
        </select>
        <input
          placeholder="交互 ID"
          value={step}
          onChange={(e) => {
            stepFilter(e.target.value);
            next(0);
          }}
        />
        <small>{d?.matched || 0} 行</small>
      </div>
      <div className="scroll">
        <table className="evidence">
          <thead>
            <tr>
              <th>需求原文 E</th>
              <th>生成场景 G</th>
              <th>系统测试 GT</th>
              <th>对应依据</th>
            </tr>
          </thead>
          <tbody>
            {d?.items.map((x: Row) => (
              <tr key={x.id}>
                {["e", "g", "gt"].map((k) => (
                  <td key={k}>
                    {x[k].length
                      ? x[k].map((v: Row) => (
                          <Json
                            key={v.id || v.scenario_id}
                            title={v.condition || v.reason}
                            data={v}
                          />
                        ))
                      : "—"}
                  </td>
                ))}
                <td>
                  {x.case_id} · {x.step_id}
                  <p>
                    {x.reason ||
                      (x.sets.includes("H")
                        ? "原文缺失，已补全"
                        : x.sets.includes("M")
                          ? "原文缺失，未生成"
                          : x.matches.some(
                                (m: Row) =>
                                  m.pair === "GT_E" && m.status === "full",
                              )
                            ? "原文已有"
                            : "")}
                  </p>
                  <Json title="匹配依据" data={x.matches} />
                  {x.category === "only_gt" && !ctx.progress.baseline && (
                    <button
                      onClick={() =>
                        missing(ctx, {
                          case_id: x.case_id,
                          step_id: x.step_id,
                          expected_exception: x.gt[0].condition,
                        })
                      }
                    >
                      登记漏报
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button disabled={!page} onClick={() => next(page - 1)}>
        上一页
      </button>
      <button
        disabled={(page + 1) * 50 >= (d?.matched || 0)}
        onClick={() => next(page + 1)}
      >
        下一页
      </button>
      <Json
        title={"待确认与排除项 · " + (d?.pending.length || 0)}
        data={d?.pending}
      />
    </div>
  );
}
