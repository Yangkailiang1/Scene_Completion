import { useState } from "react";
import "./rr-results.css";

type Ref = {
  source_id: string;
  line_start: number;
  line_end: number;
  quote: string;
};
type Cause = {
  category: string;
  field: string | null;
  rule: string;
  spec: unknown;
};
type RecordRow = {
  id: string;
  channel: string;
  interaction_id: string | null;
  cause: Cause;
  trigger: string;
  expected_result: string | null;
  source_refs: Ref[];
};
type Scenario = {
  id: string;
  interaction_id: string;
  handling: {
    response_status: number | null;
    error_code: string | null;
    response_text: string[];
    actions: string[];
  };
  causes: { cause: Cause; example_trigger: string; records: string[] }[];
};
export type RrCase = {
  case: { id: string; name: string };
  interactions: {
    id: string;
    sender: string;
    receiver: string;
    route: string;
    source_refs: Ref[];
  }[];
  concerns: {
    id: string;
    interaction_id: string;
    category: string;
    record_ids: string[];
  }[];
  records: { G: RecordRow[]; E: RecordRow[]; GT: RecordRow[] };
  scenarios: Scenario[];
  pending: { record_id: string; reason: string; channel: string }[];
  comparison: {
    test_id: string;
    E: { status: string };
    G: { status: string };
  }[];
  excluded_tests: { id: string; reason: string }[];
};
const channelNames: Record<string, string> = {
  G: "正向规则生成",
  E: "需求已有异常",
  GT: "逆向测试",
};
const ruleNames: Record<string, string> = {
  required: "必填",
  empty: "非空",
  type: "数据类型",
  minimum: "最小值",
  maximum: "最大值",
  min_length: "最小长度",
  max_length: "最大长度",
  max_size: "最大大小",
  enum: "允许值",
  format: "格式",
  legality: "合法性",
  unique: "唯一性",
  immutable: "不可修改",
  unavailable: "不可用",
  update_failed: "更新失败",
  write_failed: "写入失败",
};
function CauseRule({ cause }: { cause: Cause }) {
  return (
    <p>
      判定规则 · {ruleNames[cause.rule] || cause.rule}
      {cause.spec != null && ` · ${JSON.stringify(cause.spec)}`}
    </p>
  );
}
function Evidence({ rows }: { rows: RecordRow[] }) {
  return (
    <div className="rr-evidence">
      {rows.map((row) => (
        <div key={row.id}>
          <strong>
            {row.channel} · {channelNames[row.channel]}
          </strong>
          <p>{row.trigger}</p>
          <CauseRule cause={row.cause} />
          {row.expected_result && <p>预期处理 · {row.expected_result}</p>}
          {row.source_refs.map((ref, i) => (
            <div key={i} className="rr-quote">
              <small>
                {ref.source_id} · 第 {ref.line_start}
                {ref.line_end !== ref.line_start ? `–${ref.line_end}` : ""} 行
              </small>
              <pre>{ref.quote}</pre>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
export function RrResultsView({
  index,
  requestedCaseId,
}: {
  index: { cases: RrCase[] };
  requestedCaseId?: string;
}) {
  const [caseId, setCase] = useState(
    requestedCaseId || index.cases[0]?.case.id,
  );
  const [stepId, setStep] = useState("");
  const [active, setActive] = useState("全部");
  const selected =
    index.cases.find((row) => row.case.id === caseId) || index.cases[0];
  if (!selected) return <p>尚无 RR 用例结果</p>;
  const step =
    selected.interactions.find((row) => row.id === stepId) ||
    selected.interactions[0];
  const allRecords = Object.values(selected.records).flat();
  const recordById = new Map(allRecords.map((row) => [row.id, row]));
  const concerns = selected.concerns.filter(
    (row) => row.interaction_id === step?.id,
  );
  const scenes = selected.scenarios.filter(
    (row) => row.interaction_id === step?.id,
  );
  const categories = ["全部", ...new Set(concerns.map((row) => row.category))];
  const category = categories.includes(active) ? active : "全部";
  return (
    <div className="management-view rr-results">
      <div className="rr-heading">
        <h2>RR 系统异常场景</h2>
        <span>{index.cases.length} 个用例</span>
      </div>
      <div className="rr-layout">
        <aside aria-label="RR 用例列表">
          {index.cases.map((row) => (
            <button
              key={row.case.id}
              className={row === selected ? "active" : ""}
              aria-pressed={row === selected}
              onClick={() => {
                setCase(row.case.id);
                setStep("");
                setActive("全部");
              }}
            >
              <strong>
                {row.case.id} · {row.case.name}
              </strong>
              <small>
                {row.interactions.length} 条交互 · {row.concerns.length}{" "}
                个关注点 · {row.scenarios.length} 条场景
              </small>
            </button>
          ))}
        </aside>
        <div className="rr-case">
          <h3>
            {selected.case.id} · {selected.case.name}
          </h3>
          <nav aria-label="RR 交互列表">
            {selected.interactions.map((row) => (
              <button
                key={row.id}
                aria-pressed={row === step}
                className={row === step ? "active" : ""}
                onClick={() => setStep(row.id)}
              >
                {row.id} · {row.sender} → {row.receiver}
                <small>{row.route}</small>
              </button>
            ))}
          </nav>
          {step && (
            <details className="rr-original">
              <summary>交互原文</summary>
              {step.source_refs.map((ref, i) => (
                <div key={i}>
                  <small>
                    {ref.source_id} · 第 {ref.line_start} 行
                  </small>
                  <pre>{ref.quote}</pre>
                </div>
              ))}
            </details>
          )}
          <h3>交互上的异常关注点</h3>
          <div className="rr-concerns" aria-label="RR 关注点筛选">
            {categories.map((name) => (
              <button
                key={name}
                aria-pressed={category === name}
                className={category === name ? "active" : ""}
                onClick={() => setActive(name)}
              >
                {name}
                {name !== "全部" &&
                  ` · ${scenes.filter((s) => s.causes.some((c) => c.cause.category === name)).length} 条场景`}
              </button>
            ))}
          </div>
          {!concerns.length && <p>该交互暂无已识别异常关注点。</p>}
          {concerns
            .filter((c) => category === "全部" || category === c.category)
            .map((concern) => {
              const records = concern.record_ids
                .map((id) => recordById.get(id))
                .filter((r): r is RecordRow => !!r);
              const generated = records.filter((row) => row.channel === "G");
              const related = scenes.filter((scene) =>
                scene.causes.some((c) => c.cause.category === concern.category),
              );
              return (
                <section className="rr-concern" key={concern.id}>
                  <h3>{concern.category}</h3>
                  <p className="rr-flow">
                    交互 {concern.interaction_id} → {concern.category} →{" "}
                    {related.length} 条已明确处理的场景
                  </p>
                  <details>
                    <summary>
                      关注点如何生成场景 · G {generated.length} / E{" "}
                      {records.filter((r) => r.channel === "E").length} / GT{" "}
                      {records.filter((r) => r.channel === "GT").length}
                    </summary>
                    <p>
                      从正向约束生成具体触发原因。需求已有异常和逆向测试分别提供原因与处理断言。同一交互中处理路径一致的原因合并展示，每条测试仍逐项核对自己的原因和断言。
                    </p>
                    <Evidence rows={generated} />
                  </details>
                  {related.map((scene) => (
                    <article className="rr-scene" key={scene.id}>
                      <h4>
                        {concern.category === "输入校验"
                          ? "输入校验失败"
                          : concern.category === "数据库异常"
                            ? "数据库异常处理"
                            : "字段约束校验失败"}
                      </h4>
                      <p>
                        <strong>
                          {scene.handling.response_status &&
                            `HTTP ${scene.handling.response_status}`}{" "}
                          {scene.handling.error_code}
                        </strong>
                        {scene.handling.response_text.join("；")}
                      </p>
                      <p>后续处理 · {scene.handling.actions.join("；")}</p>
                      <h4>进入此处理流程的原因（{scene.causes.length}）</h4>
                      {scene.causes.map((cause, i) => {
                        const evidence = cause.records
                          .map((id) => recordById.get(id))
                          .filter((r): r is RecordRow => !!r);
                        const tests = selected.comparison.filter((row) =>
                          cause.records.includes(row.test_id),
                        );
                        return (
                          <details key={i}>
                            <summary>
                              {cause.example_trigger}{" "}
                              <small>
                                {[
                                  ...new Set(evidence.map((r) => r.channel)),
                                ].join(" + ")}
                              </small>
                            </summary>
                            {cause.cause.field && (
                              <p>字段 · {cause.cause.field}</p>
                            )}
                            {tests.map((test) => (
                              <p key={test.test_id}>
                                {test.test_id}
                                <br />E · {test.E.status}
                                <br />G · {test.G.status}
                              </p>
                            ))}
                            <Evidence rows={evidence} />
                          </details>
                        );
                      })}
                    </article>
                  ))}
                  {selected.pending.filter((row) =>
                    records.some((r) => r.id === row.record_id),
                  ).length > 0 && (
                    <details className="rr-pending">
                      <summary>
                        已识别原因、处理路径待定（
                        {
                          selected.pending.filter((row) =>
                            records.some((r) => r.id === row.record_id),
                          ).length
                        }
                        ）
                      </summary>
                      {selected.pending
                        .filter((row) =>
                          records.some((r) => r.id === row.record_id),
                        )
                        .map((item) => {
                          const row = recordById.get(item.record_id);
                          return (
                            <details key={item.record_id}>
                              <summary>{row?.trigger}</summary>
                              <p>{item.reason}</p>
                              {row && <Evidence rows={[row]} />}
                            </details>
                          );
                        })}
                    </details>
                  )}
                </section>
              );
            })}
          {allRecords.some((r) => !r.interaction_id) && (
            <details>
              <summary>尚未定位到唯一交互的原因</summary>
              <Evidence rows={allRecords.filter((r) => !r.interaction_id)} />
            </details>
          )}
          <details>
            <summary>
              本用例范围外的测试（{selected.excluded_tests.length}）
            </summary>
            {selected.excluded_tests.map((row) => (
              <p key={row.id}>
                {row.id} · {row.reason}
              </p>
            ))}
          </details>
        </div>
      </div>
    </div>
  );
}
