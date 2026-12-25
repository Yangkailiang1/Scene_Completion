import { useEffect, useRef, useState } from "react";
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
import { Origins } from "./Origins";
import { CaseSsd, Outcomes } from "./ssd/CaseSsd";
import { anchors, Anchor, keyFor, label, roleNote, located } from "./ssd/model";

function DecisionList({
  ctx,
  root,
  cid,
  step,
  locked,
}: {
  ctx: Context;
  root: string;
  cid: string;
  step: string;
  locked: boolean;
}) {
  const data = useRead<Row[]>(
    root + "/cases/" + url(cid) + "/stages/3",
    ctx.version,
    true,
  );
  return (
    <div className="pad">
      <h3>交互判定 · {step}</h3>
      {!locked && (
        <button onClick={() => missing(ctx, { case_id: cid, step_id: step })}>
          记录漏报
        </button>
      )}
      {data.error && <Warn text={data.error} />}
      {data.value
        ?.filter((x) => x.step_id === step)
        .map((x) => (
          <section key={x.decision_id}>
            <Tag value={x.status || "removed"} />
            {name(x.concern)}
            <p>{x.explanation}</p>
            {x.status === "skipped" && !locked && (
              <button
                onClick={() =>
                  missing(ctx, {
                    case_id: cid,
                    step_id: step,
                    decision_id: x.decision_id,
                    expected_group: x.group,
                    expected_concern: x.concern,
                  })
                }
              >
                记录误跳过
              </button>
            )}
          </section>
        ))}
    </div>
  );
}

function Detail({
  ctx,
  root,
  view,
  r,
  d,
  locked,
  detail,
}: {
  ctx: Context;
  root: string;
  view: Row;
  r: Row;
  d?: Row;
  locked: boolean;
  detail: Row;
}) {
  const trace = useRead(
    root + "/scenarios/" + url(r.scenario_id) + "/trace",
    ctx.version,
  );
  const t = trace.value;
  const note = roleNote(view, r);
  return (
    <>
      <div className="detail">
        <div className="line">
          <Tag value={r.concern} />
          <small>{r.template_id}</small>
        </div>
        <h2>{r.reason.split("，涉及字段")[0]}</h2>
        {d && (
          <>
            <Tag value={d.kind} />
            {d.kind === "modified" && (
              <Json title="字段差异 · 需要重新核验" data={d.changes} />
            )}
            {d.kind === "removed" && (
              <Json title="本轮判定和输入变化" data={d.clues} />
            )}
          </>
        )}
        {!located(view, r) && (
          <Warn
            text={
              "定位待核对 · " +
              [r.step_id, r.mount_step_id, r.branch.after_step_id].join(" / ")
            }
          />
        )}
        {note && <p className="role-note">{note}</p>}
        {r.steps?.map((x: Row) => (
          <div key={x.no}>
            {x.no === r.trigger.before_step_no && (
              <div className="guard">若 {r.trigger.condition}</div>
            )}
            <p className="rr-prose">
              <small>
                {x.no}　{x.sender.name}{" "}
                {x.receiver
                  ? "→ " +
                    (note && x.kind === "handling"
                      ? x.acting_role
                      : x.receiver.name)
                  : "· 反馈对象待确认"}
              </small>
              {x.text}
            </p>
          </div>
        ))}
        <Outcomes r={r} />
        <p>
          <small>
            识别 · {r.step_id}
            <br />
            挂载 · {r.mount_step_id} / {name(r.slot)}
            <br />
            分叉 ·{" "}
            {r.branch.after_step_id
              ? r.branch.after_step_id + " 后"
              : "首步前"}{" "}
            {r.branch.replaces && " · 替代 " + r.branch.replaces}
          </small>
        </p>
        {r.targets && <p>目标　{r.targets.join("、")}</p>}
        {r.related && <p>关联　{r.related.join("、")}</p>}
        {trace.error && <Warn text={trace.error} />}
        <Json title="完整场景" data={detail.scenario} />
        {!locked && ctx.revise && (
          <button className="link" onClick={() => ctx.revise?.(r)}>
            在原文修订中查看
          </button>
        )}
      </div>
      <div className="proof">
        {locked ? (
          <>
            <Tag value="只读" />
            <Json title="历史结论" data={detail.review} />
          </>
        ) : (
          <Review ctx={ctx} row={{ ...r, review: detail.review }} />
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
          {t && <Origins trace={t} row={r} />}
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
          <Json title="历史核验" data={detail.history} />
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
  const [kind, show] = useState("");
  const [changed, onlyChanges] = useState(false);
  const [filters, set] = useState<Row>({});
  const [query, search] = useState("");
  const [status, selectStatus] = useState("");
  const [mount, mode] = useState(false);
  const [id, pick] = useState<string>(initial.sid || "");
  const [baseChart, setBaseChart] = useState(false);
  const [location, focus] = useState("");
  const [step, inspect] = useState("");
  const memory = "ssd:" + ctx.root;
  const [chosen, choose] = useState<string>(
    initial.cid || sessionStorage.getItem(memory) || "",
  );
  const comparison = useRead(
    diff && base ? ctx.root + "/diff?compact=true&base=" + url(base) : "",
    ctx.version,
  );
  const data = comparison.value;
  const baseRef = data?.base?.ref || base;
  const baseRoot =
    ctx.root.slice(0, ctx.root.lastIndexOf("/") + 1) + url(baseRef);
  const changes: Row[] = data?.items || [];
  const delta = new Map(changes.map((x) => [x.scenario_id, x]));
  const counts = new Map<string, Row>();
  for (const x of changes) {
    const cid = (x.after || x.before)?.case_id;
    const c = counts.get(cid) || { added: 0, modified: 0, removed: 0 };
    if (x.kind !== "unchanged") c[x.kind]++;
    counts.set(cid, c);
  }
  const current: Row[] = ctx.progress.cases;
  const cases: Row[] = diff
    ? (data?.cases || []).map(
        (cid: string) =>
          current.find((x) => x.case_id === cid) || { case_id: cid, old: true },
      )
    : current;
  const choices = cases.filter(
    (c) => !changed || Object.values(counts.get(c.case_id) || {}).some(Boolean),
  );
  const cid: string =
    choices.find((c) => c.case_id === chosen)?.case_id ||
    choices.find((c) => c.last_completed_step)?.case_id ||
    choices[0]?.case_id;
  const c = choices.find((x) => x.case_id === cid);
  const old = !!c?.old;
  const removed = old || baseChart || delta.get(id)?.kind === "removed";
  const root = removed ? baseRoot : ctx.root;
  const locked = removed || ctx.progress.baseline;
  const ready = cid && (removed || c?.last_completed_step >= 1);
  const diagram = useRead(
    ready ? root + "/cases/" + url(cid) + "/ssd" : "",
    ctx.version,
  );
  const view = diagram.value;
  const source = useRead<Row[]>(
    cid && !old ? ctx.root + "/scenarios?compact=true&case_id=" + url(cid) : "",
    ctx.version,
    true,
  );
  const previous = useRead<Row[]>(
    cid && removed
      ? baseRoot + "/scenarios?compact=true&case_id=" + url(cid)
      : "",
    ctx.version,
    true,
  );
  const list: Row[] = diff
    ? [
        ...(source.value || []).filter((x) => delta.has(x.scenario_id)),
        ...changes
          .filter((x) => x.kind === "removed" && x.before.case_id === cid)
          .map((x) => x.before),
      ]
    : source.value || [];
  const rows = removed ? previous.value || [] : source.value || [];
  const groups = view ? anchors(view, rows) : [];
  const match = (x: Row) =>
    (!kind || delta.get(x.scenario_id)?.kind === kind) &&
    Object.entries(filters).every(
      ([k, v]) => !v || x[k === "step_id" && mount ? "mount_step_id" : k] === v,
    );
  const visible = list.filter(
    (x) => match(x) && (!location || keyFor(x) === location),
  );
  const selected = visible.find((x) => x.scenario_id === id);
  const detail = useRead(
    selected ? root + "/scenarios/" + url(id) : "",
    ctx.version,
  );
  const active = step
    ? undefined
    : detail.value?.display || detail.value?.scenario;
  const links = useRead<Row[]>(
    query || status
      ? ctx.root +
          "/scenarios?compact=true&q=" +
          url(query) +
          "&status=" +
          url(status)
      : "",
    ctx.version,
    true,
  );
  const jump = useRead(
    initial.sid && !initial.cid && id === initial.sid
      ? ctx.root + "/scenarios/" + url(initial.sid)
      : "",
    ctx.version,
  );
  useEffect(() => {
    if (jump.value?.scenario) choose(jump.value.scenario.case_id);
  }, [jump.value]);
  function clear() {
    setBaseChart(false);
    pick("");
    focus("");
    inspect("");
  }
  function go(key: string, sid = "") {
    choose(key);
    sessionStorage.setItem(memory, key);
    clear();
    set({});
    show("");
    pick(sid);
  }
  function reset() {
    clear();
    set({});
    show("");
  }
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        pick("");
        inspect("");
      }
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  function onAnchor(g: Anchor) {
    if (g.key === location) {
      focus("");
      pick("");
      setBaseChart(removed);
      return;
    }
    const hits = g.rows.filter(
      (r) =>
        match(r) &&
        (!diff ||
          (delta.has(r.scenario_id) &&
            (!removed || delta.get(r.scenario_id)?.kind === "removed"))),
    );
    if (!hits.length) {
      if (!diff) {
        set({});
        focus(g.key);
        inspect("");
        pick(g.rows.length === 1 ? g.rows[0].scenario_id : "");
      }
      return;
    }
    focus(g.key);
    inspect("");
    setBaseChart(removed);
    pick(hits.length === 1 ? hits[0].scenario_id : "");
  }
  const shown = view ? anchors(view, visible) : [];
  const loading =
    (removed ? !previous.value : !source.value) &&
    !source.error &&
    !previous.error;
  const side = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (side.current) side.current.scrollTop = 0;
  }, [id, step, cid]);

  const selectionRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    selectionRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [id, !!selected]);
  const searchRows = [
    ...(links.value || []).filter((x) => !diff || delta.has(x.scenario_id)),
    ...changes
      .filter(
        (x) =>
          x.kind === "removed" &&
          x.before &&
          !status &&
          query &&
          JSON.stringify(x.before).toLowerCase().includes(query.toLowerCase()),
      )
      .map((x) => x.before),
  ];
  const err =
    source.error ||
    previous.error ||
    diagram.error ||
    detail.error ||
    comparison.error ||
    links.error ||
    jump.error;
  return (
    <div className="ssd-page">
      {diff && (
        <div className="row wrap panel controls">
          对比基准
          <select
            aria-label="对比基准"
            value={base}
            onChange={(e) => {
              pickBase(e.target.value);
              reset();
            }}
          >
            {bases.map((b) => (
              <option key={b.ref} value={b.ref}>
                {b.ref}
              </option>
            ))}
          </select>
          {!base && "无可用基准"}
          {data && (
            <>
              <button
                aria-pressed={!kind}
                onClick={() => {
                  show("");
                  clear();
                }}
              >
                全部
              </button>
              {Object.entries<number>(data.summary).map(([k, v]) => (
                <button
                  key={k}
                  aria-pressed={kind === k}
                  onClick={() => {
                    show(k);
                    clear();
                  }}
                >
                  {name(k)} {v}
                </button>
              ))}
              <label>
                <input
                  type="checkbox"
                  checked={changed}
                  onChange={() => {
                    onlyChanges(!changed);
                    reset();
                  }}
                />
                仅看有变化的用例
              </label>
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
      <div className="row wrap controls panel">
        <select
          aria-label="用例"
          value={cid || ""}
          onChange={(e) => go(e.target.value)}
        >
          {choices.map((v) => {
            const n = counts.get(v.case_id) || {};
            return (
              <option key={v.case_id} value={v.case_id}>
                {v.case_id} {v.name} ·{" "}
                {diff
                  ? "+" +
                    (n.added || 0) +
                    " ~" +
                    (n.modified || 0) +
                    " -" +
                    (n.removed || 0)
                  : (v.scenario_count || 0) +
                    " 条 / " +
                    (v.pending_count || 0) +
                    " 待核验"}{" "}
                {v.old ? "本轮已移除 · 基准只读" : ""}
              </option>
            );
          })}
        </select>
        <input
          placeholder="全项目搜索异常或规则"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        <select
          aria-label="全项目状态"
          value={status}
          onChange={(e) => selectStatus(e.target.value)}
        >
          <option value="">全部核验状态</option>
          {options(["pending", "passed", "uncertain", "false_positive"])}
        </select>
        {removed && (
          <>
            <Tag value="基准运行 · 只读" />
            {!old && <button onClick={reset}>返回当前图</button>}
          </>
        )}
      </div>
      {(query || status) && (
        <div className="panel hits">
          {searchRows.map((x) => (
            <button
              key={x.scenario_id}
              onClick={() => {
                onlyChanges(false);
                go(x.case_id, x.scenario_id);
                search("");
                selectStatus("");
              }}
            >
              {x.case_id} · {x.reason} <Tag value={x.status || "removed"} />
            </button>
          ))}
          {links.value && !searchRows.length && "无匹配结果"}
        </div>
      )}
      <div className="row filters wrap">
        <select
          aria-label="交互"
          value={filters.step_id || ""}
          onChange={(e) => {
            set({ ...filters, step_id: e.target.value });
            clear();
          }}
        >
          <option value="">全部交互</option>
          {options(view?.interactions.map((m: Row) => m.step_id) || [])}
        </select>
        <button
          aria-pressed={mount}
          onClick={() => {
            mode(!mount);
            clear();
          }}
        >
          {mount ? "按挂载位置" : "按识别步骤"}
        </button>
        {["group", "concern", "template_id", "status"].map((k, i) => (
          <select
            key={k}
            aria-label={k}
            value={filters[k] || ""}
            onChange={(e) => {
              set({ ...filters, [k]: e.target.value });
              clear();
            }}
          >
            <option value="">
              全部{["分组", "关注点", "模板", "核验状态"][i]}
            </option>
            {options(list.map((r) => r[k]))}
          </select>
        ))}
        <button onClick={reset}>重置筛选</button>
      </div>
      {err && <Warn text={err} />}
      {!ready && !err && (
        <Empty text={cid ? "完整 SSD 暂不可用" : "当前范围没有场景"} />
      )}
      {view && (
        <>
          {!view.stage_07_ready && (
            <Warn
              text={
                ctx.progress.requested_until < 7
                  ? "本次未执行 07"
                  : "异常生成中"
              }
            />
          )}
          {view.stage_07_ready && !view.published && <Warn text="分片结果" />}
          {view.source_status !== "complete" && (
            <Warn text="部分同版材料不可用，按原始 ID 展示" />
          )}
          <div className="grid rr-layout">
            <div className="panel list">
              <h3>
                异常场景　{visible.length} / {list.length}
              </h3>
              {shown.map((g) => (
                <div key={g.key}>
                  <h4>
                    {g.message ? label(g.message) + " · " : ""}
                    {g.title} · {g.rows.length}
                  </h4>
                  {g.rows.map((r) => (
                    <button
                      key={r.scenario_id}
                      className={id === r.scenario_id ? "selected" : ""}
                      ref={id === r.scenario_id ? selectionRef : null}
                      onClick={() => {
                        inspect("");
                        setBaseChart(false);
                        pick(r.scenario_id);
                      }}
                    >
                      <div className="line">
                        <small>{name(r.concern)}</small>
                        <Tag
                          value={
                            diff ? delta.get(r.scenario_id)?.kind : r.status
                          }
                        />
                      </div>
                      {r.reason.split("，涉及字段")[0]}
                    </button>
                  ))}
                </div>
              ))}
              {!visible.length && (
                <Empty
                  text={
                    loading
                      ? "正在加载用例场景…"
                      : view.stage_07_ready && !list.length
                        ? "本轮 0 条"
                        : "当前范围没有场景"
                  }
                />
              )}
            </div>
            <CaseSsd
              key={JSON.stringify([root, cid])}
              view={view}
              groups={groups}
              r={active}
              selected={location}
              filtered={
                new Set(
                  visible
                    .filter(
                      (x) =>
                        !removed ||
                        delta.get(x.scenario_id)?.kind === "removed",
                    )
                    .map((x) => x.scenario_id),
                )
              }
              onAnchor={onAnchor}
              onStep={(s) => {
                inspect(s);
                if (!removed) pick("");
              }}
              reset={reset}
            />
            <div className="panel rr-side" ref={side}>
              {step ? (
                <DecisionList {...{ ctx, root, cid, step, locked }} />
              ) : selected && active ? (
                <Detail
                  key={JSON.stringify([root, id])}
                  {...{ ctx, root, view, locked }}
                  r={active}
                  d={delta.get(id)}
                  detail={detail.value!}
                />
              ) : (
                <div className="pad">
                  <h3>{view.case_name}</h3>
                  <p>
                    {location
                      ? groups.find((g) => g.key === location)?.concerns
                      : "选择左侧异常或图中标记，查看分支条件与系统反馈。"}
                  </p>
                  <small>点击交互查看判定和漏报入口</small>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
