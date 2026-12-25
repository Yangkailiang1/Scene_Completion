import { Fragment, useEffect, useRef, useState } from "react";
import { Row, name } from "../common";
import {
  Anchor,
  actor,
  label,
  roleNote,
  results,
  keyFor,
  located,
} from "./model";
import "./case-ssd.css";

export function Outcomes({ r }: { r: Row }) {
  return (
    <div className="outcomes">
      {r.outcomes?.map((x: Row, i: number) => (
        <span key={i}>
          {x.choice ? (x.choice === "confirm" ? "确认 · " : "取消 · ") : ""}
          {results[x.result]} {x.resume_step_id}
        </span>
      ))}
    </div>
  );
}

function Arrow({
  lanes,
  from,
  to,
  dashed = false,
}: {
  lanes: string[];
  from: string;
  to: string;
  dashed?: boolean;
}) {
  const start = lanes.indexOf(from),
    end = lanes.indexOf(to);
  if (start < 0 || end < 0) return null;
  const pct = 100 / lanes.length;
  return (
    <div
      aria-hidden
      className={
        "rr-arrow " +
        (dashed ? "reply " : "") +
        (start > end ? "left" : "right")
      }
      style={{
        marginLeft: (Math.min(start, end) + 0.5) * pct + "%",
        width: Math.abs(end - start) * pct + "%",
      }}
    />
  );
}

export function CaseSsd({
  view,
  groups,
  r,
  selected,
  onAnchor,
  onStep,
  filtered,
  reset,
}: {
  view: Row;
  groups: Anchor[];
  r?: Row;
  selected: string;
  onAnchor: (g: Anchor) => void;
  onStep: (id: string) => void;
  filtered: Set<string>;
  reset: () => void;
}) {
  const [scale, zoom] = useState(1),
    [text, toggle] = useState(false);
  const scroll = useRef<HTMLDivElement>(null);
  const alt = useRef<HTMLDivElement>(null);
  const rows: Row[] = view.interactions;
  const lanes = [
    ...new Set<string>(rows.flatMap((m) => [m.sender, m.receiver])),
  ];
  const active = r && located(view, r) && r.steps ? r : undefined;
  const note = active ? roleNote(view, active) : "";
  const handler = active?.steps.at(-1);
  const anchor = groups.find((g) => active && g.key === keyFor(active));
  useEffect(() => {
    const panel = scroll.current,
      el = alt.current;
    if (!panel || !el) return;
    const box = panel.getBoundingClientRect(),
      target = el.getBoundingClientRect();
    const margin = (panel.querySelector(".rr-head")?.clientHeight || 0) + 6;
    if (target.top < box.top + margin)
      panel.scrollTop += target.top - box.top - margin;
    else if (target.bottom > box.bottom)
      panel.scrollTop += Math.min(
        target.bottom - box.bottom + 8,
        target.top - box.top - margin,
      );
  }, [active?.scenario_id]);
  function branch(cut: string | null) {
    if (!active || active.branch.after_step_id !== cut) return null;
    return (
      <div className="rr-alt" ref={alt}>
        <strong>alt　{active.trigger.condition}</strong>
        <small>{name(active.action)}</small>
        {note && <b>{note}</b>}
        <div>
          {handler.sender.name}{" "}
          {handler.receiver
            ? "→ " + (note ? handler.acting_role : handler.receiver.name)
            : "· 反馈对象待确认"}
          {" · "}
          {handler.text}
        </div>
        {handler.receiver && !text && (
          <Arrow
            lanes={lanes}
            from={handler.sender.id}
            to={handler.receiver.id}
            dashed
          />
        )}
        <Outcomes r={active} />
      </div>
    );
  }
  return (
    <section className="panel canvas">
      <div className="line chart-tools">
        <b>完整 RR 主成功路径</b>
        <div className="row">
          <button
            aria-label="缩小"
            disabled={scale <= 0.8}
            onClick={() => zoom(scale - 0.2)}
          >
            −
          </button>
          <button
            onClick={() => {
              scroll.current?.scrollTo?.({ top: 0, left: 0 });
              zoom(1);
              reset();
            }}
          >
            查看全图
          </button>
          <button
            aria-label="放大"
            disabled={scale >= 2}
            onClick={() => zoom(scale + 0.2)}
          >
            ＋
          </button>
          <button aria-pressed={text} onClick={() => toggle(!text)}>
            文字
          </button>
        </div>
      </div>
      <div className="rr-legend">
        {rows.length} 次交互 · {groups.filter((g) => g.message).length}{" "}
        个挂载位置 · {groups.reduce((n, g) => n + g.rows.length, 0)} 条异常
        {anchor?.message && (
          <div>
            挂载在 {label(anchor.message)} · {anchor.title}　分叉在{" "}
            {active?.branch.after_step_id
              ? label(
                  rows.find((m) => m.step_id === active.branch.after_step_id)!,
                ) + " 后"
              : "首步前"}
          </div>
        )}
      </div>
      <div ref={scroll} className="rr-scroll">
        <div
          className="rr-board"
          style={
            text
              ? {}
              : {
                  minWidth: Math.max(420, lanes.length * 155) * scale,
                  width: scale * 100 + "%",
                }
          }
        >
          {!text && (
            <div className="rr-head">
              {lanes.map((id) => (
                <div key={id}>
                  <b title={id}>{actor(view, id)}</b>
                </div>
              ))}
            </div>
          )}
          {!text && (
            <div className="rr-lanes">
              {lanes.map((id) => (
                <div key={id} />
              ))}
            </div>
          )}
          {branch(null)}
          {rows.map((m) => {
            const done = !active || active.prefix.includes(m.step_id);
            const replace = active?.branch.replaces === m.step_id;
            const executed = active?.steps.find(
              (x: Row) => x.rr_step_id === m.step_id,
            );
            const state = done
              ? ""
              : replace
                ? active?.template_id === "timeout"
                  ? "未收到"
                  : "已替代"
                : "未执行";
            const body =
              executed?.text ||
              m.text ||
              m.operations
                .map((x: Row) => x.operation + " " + x.target)
                .join("、") ||
              m.step_id;
            return (
              <Fragment key={m.step_id}>
                <div
                  className={
                    "rr-event " +
                    (active?.step_id === m.step_id ? "origin" : "")
                  }
                >
                  <div className={done ? "" : "rr-dim"}>
                    <button
                      className="rr-text"
                      onClick={() => onStep(m.step_id)}
                      title="查看本步判定及登记漏报"
                    >
                      <small>
                        {label(m)}　{state}
                      </small>
                      {body}
                      <small>
                        {actor(view, m.sender)} → {actor(view, m.receiver)}
                      </small>
                      {note && active?.step_id === m.step_id && <b>{note}</b>}
                    </button>
                    {!text && (
                      <Arrow
                        lanes={lanes}
                        from={m.sender}
                        to={m.receiver}
                        dashed={m.kind === "response"}
                      />
                    )}
                  </div>
                  <div className="rr-chips">
                    {groups
                      .filter((g) => g.message === m)
                      .map((g) => {
                        const n = g.rows.filter((x) =>
                          filtered.has(x.scenario_id),
                        ).length;
                        return (
                          <button
                            key={g.key}
                            aria-pressed={selected === g.key || anchor === g}
                            className={n ? "" : "rr-muted"}
                            title={g.rows
                              .map((x) =>
                                [x.reason, ...(x.targets || [])].join(" · "),
                              )
                              .join("\n")}
                            onClick={() => onAnchor(g)}
                          >
                            <span>
                              {g.title} ·{" "}
                              {n === g.rows.length
                                ? n
                                : n + "/" + g.rows.length}
                            </span>
                            <small>{g.concerns}</small>
                          </button>
                        );
                      })}
                  </div>
                </div>
                {branch(m.step_id)}
              </Fragment>
            );
          })}
        </div>
      </div>
    </section>
  );
}
