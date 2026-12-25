import { Fragment, useEffect, useRef, useState } from "react";
import { Row, name } from "../common";
import {
  Anchor,
  actor,
  concise,
  messageTitle,
  numberLabel,
  roleNote,
  results,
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
    <span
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
  inspected,
  onStep,
  filtered,
  reset,
}: {
  view: Row;
  groups: Anchor[];
  r?: Row;
  selected: string;
  onAnchor: (stepId: string) => void;
  inspected?: string;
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
  const byStep = new Map<string, Anchor[]>();
  for (const group of groups) {
    if (!group.message) continue;
    const key = group.message.step_id;
    if (!byStep.has(key)) byStep.set(key, []);
    byStep.get(key)!.push(group);
  }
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
        <div className="rr-guard">
          <strong title={active.trigger.condition}>
            alt　{concise(active.trigger.condition.split("，涉及字段")[0], 36)}
          </strong>
          <small>{name(active.action)}</small>
        </div>
        {note && <b>{note}</b>}
        <div title={handler.text}>
          {text && handler.sender.name}
          {text &&
            handler.receiver &&
            " → " +
              (note ? handler.acting_role : handler.receiver.name) +
              " · "}
          {!handler.receiver && "反馈对象待确认 · "}
          {concise(handler.text, 40)}
        </div>
        {handler.receiver && !text && (
          <Arrow
            lanes={lanes}
            from={handler.sender.id}
            to={handler.receiver.id}
            dashed
          />
        )}
      </div>
    );
  }
  return (
    <section className="panel canvas">
      <div className="line chart-tools">
        <b>RR 主成功路径</b>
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
      </div>
      <div ref={scroll} className="rr-scroll">
        <div
          className={"rr-board" + (text ? " rr-plain" : "")}
          style={
            text
              ? {}
              : {
                  minWidth: lanes.length * 172 * scale,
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
            const state = done
              ? ""
              : replace
                ? active?.template_id === "timeout"
                  ? "未收到"
                  : "已替代"
                : "未执行";
            const modelFeedback =
              active?.template_id === "llm_data" && active.step_id === m.step_id
                ? active.steps.find((x: Row) => x.rr_step_id === m.step_id)
                    ?.text
                : undefined;
            const title = modelFeedback || messageTitle(view, m);
            const step = numberLabel(m);
            const items = byStep.get(m.step_id) || [];
            const total = items.reduce((n, g) => n + g.rows.length, 0);
            const hits = items.reduce(
              (n, g) =>
                n + g.rows.filter((x) => filtered.has(x.scenario_id)).length,
              0,
            );
            const marker = hits === total ? String(total) : hits + "/" + total;
            const start = lanes.indexOf(m.sender),
              end = lanes.indexOf(m.receiver);
            const unit = 100 / lanes.length;
            const left = (Math.min(start, end) + 0.5) * unit;
            const width = Math.abs(start - end) * unit;
            const highlighted =
              inspected === m.step_id || active?.step_id === m.step_id;
            const direction =
              actor(view, m.sender) + " → " + actor(view, m.receiver);
            return (
              <Fragment key={m.step_id}>
                <div className={"rr-event" + (highlighted ? " origin" : "")}>
                  <button
                    className={"rr-text" + (done ? "" : " rr-dim")}
                    style={
                      text ? {} : { marginLeft: left + "%", width: width + "%" }
                    }
                    onClick={() => onStep(m.step_id)}
                    aria-pressed={inspected === m.step_id}
                    aria-label={
                      step +
                      " " +
                      title +
                      " · " +
                      direction +
                      (state ? " · " + state : "") +
                      " · 查看交互详情"
                    }
                    title={title + " · " + direction}
                  >
                    {text && <small>{direction}</small>}
                    <span className="rr-title">
                      <small>{step}</small>
                      {concise(title)}
                      {state && <em>{state}</em>}
                    </span>
                    {!text && (
                      <span
                        aria-hidden
                        className={
                          "rr-arrow " +
                          (m.kind === "response" ? "reply " : "") +
                          (start > end ? "left" : "right")
                        }
                      />
                    )}
                  </button>
                  {total > 0 && (
                    <button
                      className={
                        "rr-count" +
                        (hits ? "" : " rr-muted") +
                        (active?.mount_step_id === m.step_id ? " mounted" : "")
                      }
                      style={
                        text
                          ? {}
                          : { left: "calc(" + (left + width) + "% + 9px)" }
                      }
                      aria-label={
                        step + " 挂载异常 " + marker + " 条，筛选左栏"
                      }
                      aria-pressed={selected === m.step_id}
                      title={items
                        .map(
                          (g) =>
                            g.title +
                            " · " +
                            g.rows.length +
                            " 条\n" +
                            g.concerns,
                        )
                        .join("\n")}
                      onClick={() => onAnchor(m.step_id)}
                    >
                      {marker}
                    </button>
                  )}
                  {note && active?.step_id === m.step_id && (
                    <b className="role-note">{note}</b>
                  )}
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
