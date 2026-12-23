import { useState } from "react";
import { Row, Context, useRead, Empty, Warn, Json, name } from "./common";
export function Evaluation({ ctx }: { ctx: Context }) {
  const root = ctx.root + "/evaluations";
  const published = useRead<Row[]>(root, ctx.version);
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
          "/rows?category=" +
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
            <b>{v.value == null ? name(v.status) : v.value.toFixed(2) + "%"}</b>
            　{v.status === "partial" && "部分结果"}{" "}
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
        {["", "matched", "only_g", "only_gt", "only_e"].map((k, i) => (
          <button
            key={k}
            aria-pressed={cat === k && !group}
            onClick={() => {
              select("");
              filter(k);
            }}
          >
            {["全部", "G 与 GT 对应", "仅 G", "仅 GT", "独立 E"][i]}
          </button>
        ))}
        {group && <strong>计分集合 {group}</strong>}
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
                  <Json title="匹配依据" data={x.matches} />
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
