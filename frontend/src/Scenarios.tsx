import { useState } from "react";
import {
  Context,
  Row,
  Tag,
  Empty,
  Json,
  useRead,
  options,
  steps,
  name,
  url,
  Warn,
} from "./common";
import { Review, missing } from "./Issues";
export function SSD({
  row: r,
  interactions,
}: {
  row: Row;
  interactions: Row[];
}) {
  const actors = [
    ...new Set<string>(interactions.flatMap((i) => [i.sender, i.receiver])),
  ];
  const x = (id: string) =>
    actors.length > 1
      ? 14 + (72 * actors.indexOf(id)) / (actors.length - 1)
      : 50;
  const [full, toggle] = useState(false);
  const actor = interactions.find((i) => i.step_id === r.mount_step_id)?.[
    r.slot
  ];
  const alt = (
    <div className="alt">
      <b>alt</b> {name(r.branch.position)} ·{" "}
      {r.branch.after_step_id || "首步之前"}
      <p>{r.reason}</p>
      <strong>{r.response}</strong>
      <small>
        {name(r.action)}
        {r.branch.replaces ? " · 替代 " + r.branch.replaces : ""}
      </small>
    </div>
  );
  return (
    <div>
      <div className="line">
        <h3>SSD 异常分支</h3>
        <label>
          <input
            type="checkbox"
            checked={full}
            onChange={() => toggle(!full)}
          />{" "}
          对照正常路径
        </label>
      </div>
      <div className="diagram">
        <div className="actors">
          {actors.map((id) => (
            <b
              key={id}
              className={actor === id ? "focus" : ""}
              style={{ left: x(id) + "%" }}
            >
              {id}
            </b>
          ))}
        </div>
        {actors.map((id) => (
          <i key={id} style={{ left: x(id) + "%" }} />
        ))}
        {!r.branch.after_step_id && alt}
        {interactions.map((i) => {
          const done = r.prefix.includes(i.step_id),
            a = x(i.sender),
            b = x(i.receiver);
          const selected = r.mount_step_id === i.step_id;
          return (
            <div key={i.step_id}>
              {(done || full) && (
                <div className={"msg " + (done ? "" : "dim")}>
                  <small>
                    {i.step_id} {selected ? "· 挂载交互" : ""}
                  </small>
                  <span
                    className={
                      selected && r.slot.startsWith("data") ? "focus" : ""
                    }
                  >
                    {i.operations
                      .map((o: Row) => o.operation + " " + o.target)
                      .join("、") ||
                      (i.kind === "response" ? "正常返回" : "请求")}
                  </span>
                  <svg width="100%" height="14">
                    <line
                      x1={a + "%"}
                      x2={b + "%"}
                      y1="7"
                      y2="7"
                      stroke="currentColor"
                      strokeDasharray={i.kind === "response" ? "5 4" : ""}
                    />
                    <svg x={b + "%"} overflow="visible">
                      <path
                        d={a < b ? "M-8 2L0 7L-8 12" : "M8 2L0 7L8 12"}
                        fill="none"
                        stroke="currentColor"
                      />
                    </svg>
                  </svg>
                </div>
              )}
              {r.branch.after_step_id === i.step_id && alt}
            </div>
          );
        })}
      </div>
      <p>识别步骤　{r.step_id}</p>
      <p>
        挂载交互　{r.mount_step_id}　<Tag value={r.slot} />
      </p>
      <details>
        <summary>文字路径与内部事件</summary>
        {interactions.map((i) => (
          <p key={i.step_id}>
            {r.prefix.includes(i.step_id) ? "已执行" : "未执行"} · {i.sender} →{" "}
            {i.receiver} · {i.step_id}
            <br />
            {i.sr_event_ids?.join(" / ")}
          </p>
        ))}
        {r.event_id && <p>定位事件 {r.event_id}</p>}
      </details>
    </div>
  );
}
function Detail({
  ctx,
  r,
  d,
  base,
}: {
  ctx: Context;
  r: Row;
  d?: Row;
  base: string;
}) {
  const removed = d?.kind === "removed";
  const root = removed
    ? ctx.root.slice(0, ctx.root.lastIndexOf("/") + 1) + url(base)
    : ctx.root;
  const path = root + "/scenarios/" + r.scenario_id;
  const trace = useRead(path + "/trace", ctx.version),
    detail = useRead(path, ctx.version);
  const t = trace.value;
  return (
    <>
      <div className="panel detail">
        <div className="line">
          <Tag value={r.case_id} />
          <small>{r.template_id}</small>
        </div>
        <h2>{r.reason.split("，涉及字段")[0]}</h2>
        {d && (
          <>
            <Tag value={d.kind} />
            {d.kind === "modified" && (
              <Json title="字段差异 · 需要重新核验" data={d.changes} />
            )}
            {removed && <Json title="本轮判定和输入变化" data={d.clues} />}
          </>
        )}
        {trace.error && <Warn text={trace.error} />}
        {t && <SSD row={r} interactions={t.interactions} />}
        <Json title="完整场景" data={r} />
        {!removed && ctx.revise && !ctx.progress.baseline && (
          <button className="link" onClick={() => ctx.revise?.(r)}>
            在原文修订中查看
          </button>
        )}
      </div>
      <div className="panel proof">
        {removed || ctx.progress.baseline ? (
          <>
            <Tag value="只读" />
            <Json title="历史结论" data={detail.value?.review} />
          </>
        ) : (
          <Review ctx={ctx} row={r} />
        )}
        <section>
          <h3>判定与证据</h3>
          <p>
            {name(r.group)} / {name(r.concern)}
          </p>
          <code>{r.rule_id}</code>
          {t?.stages["3"].map((x: Row) => (
            <p key={x.decision_id}>{x.explanation}</p>
          ))}
          {r.validation_source && (
            <p>
              输入来源　
              <Tag value={r.validation_source} />
            </p>
          )}
          {t?.absent.length > 0 && (
            <Warn text={"缺少步骤 " + t?.absent.join("、")} />
          )}
          {t?.missing_decisions.length > 0 && <Warn text="判定链不完整" />}
          {t &&
            Object.entries<Row>(t.evidence).map(([k, v]) => (
              <Json
                key={k}
                title={(v.error ? "⚠ " + v.error + " · " : "") + k}
                data={v.value ?? v}
              />
            ))}
        </section>
        <section>
          <h3>逐步追溯</h3>
          {t &&
            steps.map((s, i) => (
              <Json
                key={s}
                title={"0" + (i + 1) + "　" + s}
                data={t.stages[i + 1]}
              />
            ))}
          <Json title="历史核验" data={detail.value?.history} />
        </section>
      </div>
    </>
  );
}
export function Scenarios({
  ctx,
  initial,
  bases,
  diff,
}: {
  ctx: Context;
  initial: Row;
  bases: Row[];
  diff: boolean;
}) {
  const [base, pickBase] = useState(bases[0]?.ref || "");
  const [filters, set] = useState<Row>({ case_id: initial.cid || "" });
  const [id, pick] = useState(initial.sid || "");
  const [kind, show] = useState(""),
    [mount, mode] = useState(false);
  const source = useRead<Row[]>(ctx.root + "/scenarios", ctx.version, true);
  const comparison = useRead(
    diff && base ? ctx.root + "/diff?base=" + url(base) : "",
    ctx.version,
  );
  const data = comparison.value;
  const rows = source.value || [];
  const index = new Map(rows.map((x) => [x.scenario_id, x]));
  const changes: Row[] = source.value ? data?.items || [] : [];
  const list: Row[] = diff
    ? changes
        .filter((x) => !kind || kind === x.kind)
        .flatMap((x) =>
          x.kind === "removed"
            ? [x.before]
            : index.has(x.scenario_id)
              ? [index.get(x.scenario_id)!]
              : [],
        )
    : rows;
  const c = ctx.progress.cases.find((v: Row) => v.case_id === filters.case_id);
  const rr = useRead<Row[]>(
    c?.last_completed_step
      ? ctx.root + "/cases/" + url(c.case_id) + "/stages/1"
      : "",
    ctx.version,
    true,
  );
  const visible = list.filter((x) =>
    Object.entries(filters).every(
      ([k, v]) =>
        !v ||
        (k === "q"
          ? JSON.stringify(x).toLowerCase().includes(v.toLowerCase())
          : x[k === "step_id" && mount ? "mount_step_id" : k] === v),
    ),
  );
  const selected = visible.find((x) => x.scenario_id === id) || visible[0];
  const update = (k: string, v: string) =>
    set({ ...filters, [k]: v, ...(k === "case_id" ? { step_id: "" } : {}) });
  return (
    <>
      {diff && (
        <div className="row wrap panel controls">
          对比基准
          <select value={base} onChange={(e) => pickBase(e.target.value)}>
            {bases.map((b) => (
              <option key={b.ref} value={b.ref}>
                {b.ref}
              </option>
            ))}
          </select>
          {!base && "无可用基准"}
          {data && (
            <>
              <button aria-pressed={!kind} onClick={() => show("")}>
                全部
              </button>
              {Object.entries<number>(data.summary).map(([k, v]) => (
                <button
                  key={k}
                  aria-pressed={k === kind}
                  onClick={() => show(k)}
                >
                  {name(k)} {v}
                </button>
              ))}
              <button
                onClick={() =>
                  ctx.open({
                    title: "可比范围与分布",
                    body: (
                      <pre>
                        {JSON.stringify({ ...data, items: undefined }, null, 2)}
                      </pre>
                    ),
                  })
                }
              >
                范围和版本
              </button>
            </>
          )}
        </div>
      )}
      {(source.error || comparison.error) && (
        <Warn text={source.error || comparison.error || ""} />
      )}
      <div className="row wrap filters">
        <select
          aria-label="用例"
          value={filters.case_id}
          onChange={(e) => update("case_id", e.target.value)}
        >
          <option value="">全部用例</option>
          {ctx.progress.cases.map((v: Row) => (
            <option key={v.case_id} value={v.case_id}>
              {v.case_id} {v.name}
            </option>
          ))}
        </select>
        <select
          aria-label="交互"
          value={filters.step_id || ""}
          onChange={(e) => update("step_id", e.target.value)}
        >
          <option value="">全部交互</option>
          {options((rr.value || []).map((v) => v.step_id))}
        </select>
        <button aria-pressed={mount} onClick={() => mode(!mount)}>
          {mount ? "按挂载位置" : "按识别步骤"}
        </button>
        {["group", "concern", "template_id", "status"].map((k, i) => (
          <select
            key={k}
            value={filters[k] || ""}
            onChange={(e) => update(k, e.target.value)}
          >
            <option value="">
              全部{["分组", "关注点", "模板", "核验状态"][i]}
            </option>
            {options(list.map((r) => r[k]))}
          </select>
        ))}
        <input
          placeholder="搜索异常或规则"
          onChange={(e) => update("q", e.target.value)}
        />
        {!ctx.progress.baseline && (
          <button
            disabled={!filters.step_id}
            title="先选择用例与交互"
            onClick={() =>
              missing(ctx, {
                case_id: filters.case_id,
                step_id: filters.step_id,
              })
            }
          >
            记录漏报
          </button>
        )}
      </div>
      <div className="grid">
        <div className="panel list">
          <h3>异常场景　{visible.length}</h3>
          {visible.map((r) => (
            <button
              key={r.scenario_id}
              className={selected === r ? "selected" : ""}
              onClick={() => pick(r.scenario_id)}
            >
              <div className="line">
                <small>
                  {r.case_id} · {name(r.concern)}
                </small>
                <Tag
                  value={
                    diff
                      ? changes.find((x) => x.scenario_id === r.scenario_id)
                          ?.kind
                      : r.status
                  }
                />
              </div>
              {r.reason.split("，涉及字段")[0]}
            </button>
          ))}
        </div>
        {selected ? (
          <Detail
            key={selected.scenario_id}
            ctx={ctx}
            r={selected}
            d={changes.find((x) => x.scenario_id === selected.scenario_id)}
            base={base}
          />
        ) : (
          <Empty text="当前范围没有场景" />
        )}
      </div>
    </>
  );
}
