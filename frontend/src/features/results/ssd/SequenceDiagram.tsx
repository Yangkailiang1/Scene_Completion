import { useState, type CSSProperties } from "react";
import type { Doc } from "./rrRecords";
import type { Channel, Observation, Step } from "./types";

function participantKey(step: Step, side: "sender" | "receiver") {
  const party = step[side];
  return party.id || `${party.type}:${party.name}`;
}

function observationLabel(item: Observation) {
  return item.label || item.condition || item.key || item.id;
}

function compactData(step: Step) {
  return step.data
    .map((field) => field.name)
    .filter(Boolean)
    .join("、");
}

export function SequenceDiagram({
  steps,
  channels,
  controls = [],
  numbers = new Map(),
  selectedStepId,
  onSelectStep,
}: {
  steps: Step[];
  channels: Record<
    Channel,
    { concerns: Observation[]; scenarios: Observation[] }
  >;
  controls?: Doc[];
  numbers?: Map<string, string>;
  selectedStepId: string;
  onSelectStep: (stepId: string) => void;
}) {
  const [expanded, setExpanded] = useState(true);
  const ordered = [...steps].sort((a, b) => a.order - b.order);
  const parties = new Map<string, Step["sender"]>();
  for (const step of ordered) {
    parties.set(participantKey(step, "sender"), step.sender);
    parties.set(participantKey(step, "receiver"), step.receiver);
  }
  const participants = [...parties.entries()];
  const participantIndex = new Map(
    participants.map(([id], index) => [id, index]),
  );
  const records = (kind: "concerns" | "scenarios", stepId: string) =>
    (Object.entries(channels) as [Channel, (typeof channels)[Channel]][])
      .filter(([channel]) => !numbers.size || channel === "G")
      .flatMap(([channel, value]) =>
        value[kind]
          .filter((item) => item.step_id === stepId)
          .map((item) => ({ ...item, channel })),
      );

  return (
    <section
      className="ssd-sequence"
      data-expanded={expanded}
      data-rr={numbers.size > 0}
    >
      <button
        type="button"
        className="ssd-sequence-toggle"
        aria-expanded={expanded}
        onClick={() => setExpanded(!expanded)}
      >
        <span aria-hidden="true">{expanded ? "▾" : "▸"}</span> RR 交互时序总览 ·{" "}
        {numbers.size ? (
          <>
            主流程{" "}
            {ordered.filter((s) => s.rr_anchor_mode === "main_flow").length} 步
            · 补充分支{" "}
            {
              ordered.filter((s) =>
                ["derived_return", "expected_return"].includes(
                  s.rr_anchor_mode,
                ),
              ).length
            }{" "}
            条 · 外部 Actor {participants.filter(([, p]) => p.external).length}{" "}
            个
          </>
        ) : (
          <>
            {ordered.length} 条交互 · {participants.length} 个参与者
          </>
        )}
        {expanded && (
          <span className="ssd-sequence-hint">
            {numbers.size
              ? "字母分支归属同号请求，× 表示未收到返回。仅统计 G。"
              : "实线表示请求，虚线表示返回。点击箭头查看交互四元组、关注点和场景。"}
          </span>
        )}
        <span>{expanded ? "收起并查看步骤" : "展开时序图"}</span>
      </button>
      {expanded && (
        <>
          <div
            className="ssd-sequence-scroll"
            role="region"
            aria-label="RR 交互时序图"
            tabIndex={0}
          >
            <div
              className="ssd-sequence-canvas"
              style={
                { "--participant-count": participants.length } as CSSProperties
              }
            >
              <div className="ssd-sequence-participants">
                {participants.map(([id, party]) => (
                  <div className="ssd-sequence-participant" key={id}>
                    <strong>{party.name}</strong>
                    <small>
                      {party.type === "human"
                        ? "外部用户"
                        : !party.external
                          ? "当前系统"
                          : "外部服务"}
                    </small>
                  </div>
                ))}
              </div>
              <div className="ssd-sequence-messages">
                {ordered.map((step) => {
                  const from =
                    participantIndex.get(participantKey(step, "sender")) ?? 0;
                  const to =
                    participantIndex.get(participantKey(step, "receiver")) ??
                    from;
                  const start = Math.min(from, to);
                  const end = Math.max(from, to);
                  const num = numbers.get(step.id) || step.order;
                  const timeout = step.rr_anchor_mode === "expected_return";
                  const loops = controls.filter(
                    (c) =>
                      c.kind === "loop" &&
                      c.step_ids?.includes(step.rr_phase_step_id || step.id),
                  );
                  const scenarios = records("scenarios", step.id);
                  const concernCount = records("concerns", step.id).length;
                  return (
                    <div className="ssd-sequence-row" key={step.id}>
                      <div
                        className="ssd-sequence-lifelines"
                        aria-hidden="true"
                      >
                        {participants.map(([id]) => (
                          <span key={id} />
                        ))}
                      </div>
                      <button
                        className={`ssd-sequence-message ${step.direction === "return" ? "is-return" : ""} ${from > to ? "is-reverse" : ""} ${step.kind === "action" ? "is-action" : ""} ${selectedStepId === step.id ? "is-selected" : ""}`}
                        style={
                          {
                            gridColumn: `${start + 1} / ${end + 2}`,
                            "--endpoint-inset": `${50 / (end - start + 1)}%`,
                          } as CSSProperties
                        }
                        aria-current={
                          selectedStepId === step.id ? "step" : undefined
                        }
                        aria-label={`时序图消息步骤${num} ${timeout ? "未收到返回 " : ""}${step.sender.name} 到 ${step.receiver.name}`}
                        onClick={() => {
                          onSelectStep(step.id);
                          setExpanded(false);
                        }}
                      >
                        <span
                          className="ssd-sequence-arrow-label"
                          title={step.operation.name}
                        >
                          {num}
                          {numbers.has(step.id) &&
                          step.rr_anchor_mode !== "main_flow"
                            ? " "
                            : ". "}
                          {timeout
                            ? step.operation.name.includes("预期应答缺失")
                              ? step.operation.name
                              : "等待" + step.sender.name + "响应超时"
                            : step.operation.name || "未命名操作"}
                          {step.rr_anchor_mode === "derived_return" && (
                            <span className="rr-seq-branch-tag">
                              补全异常返回 (@{step.rr_phase_step_id})
                            </span>
                          )}
                          {step.rr_anchor_mode === "expected_return" && (
                            <span className="rr-seq-branch-tag is-timeout">
                              未收到返回 (@{step.rr_phase_step_id})
                            </span>
                          )}
                        </span>
                        <span
                          className={
                            timeout
                              ? "ssd-sequence-arrow rr-no-reply"
                              : "ssd-sequence-arrow"
                          }
                          aria-hidden="true"
                        />
                        {loops.map((loop) => (
                          <span className="rr-loop-note" key={loop.id}>
                            <b>loop · {step.rr_phase_step_id || step.id}</b>{" "}
                            {loop.description}
                          </span>
                        ))}
                        <span className="ssd-sequence-message-meta">
                          <span
                            className="ssd-sequence-data"
                            title={
                              step.data
                                .map((field) =>
                                  field.location
                                    ? `${field.location}.${field.name}`
                                    : field.name,
                                )
                                .join("、") || "未记录数据字段"
                            }
                          >
                            {compactData(step) || "无数据字段"}
                          </span>
                          <span className="ssd-sequence-counts">
                            <span
                              className={
                                concernCount ? "" : "ssd-sequence-count-muted"
                              }
                            >
                              关注点 {concernCount}
                            </span>
                            <span
                              className={
                                scenarios.length
                                  ? ""
                                  : "ssd-sequence-count-muted"
                              }
                            >
                              场景 {scenarios.length}
                            </span>
                          </span>
                          {Array.from(
                            new Set(scenarios.map(observationLabel)),
                          ).map((label) => (
                            <span
                              className="ssd-sequence-scenario"
                              key={label}
                              title={scenarios
                                .filter(
                                  (item) => observationLabel(item) === label,
                                )
                                .map((item) => item.expected || item.condition)
                                .join("\n")}
                            >
                              {label}
                            </span>
                          ))}
                        </span>
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
