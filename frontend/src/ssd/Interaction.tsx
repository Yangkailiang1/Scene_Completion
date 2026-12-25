import { Context, Json, Row, Tag, Warn, name, url, useRead } from "../common";
import { missing } from "../Issues";
import { Citation } from "../Origins";
import { actor, Anchor, messageTitle, numberLabel } from "./model";

export function Distribution({ groups }: { groups: Anchor[] }) {
  if (!groups.length) return <p>当前没有已挂载的场景。</p>;
  return (
    <div className="rr-distribution">
      {groups.map((g) => (
        <div key={g.key}>
          <div className="line">
            <b>{g.title}</b>
            <b>{g.rows.length}</b>
          </div>
          <small>{g.concerns}</small>
        </div>
      ))}
    </div>
  );
}

const terms: Record<string, string> = {
  type: "类型",
  required: "必填",
  format: "格式",
  values: "枚举",
  min_length: "最短长度",
  max_length: "最长长度",
  minimum: "最小值",
  maximum: "最大值",
  max_bytes: "最大字节数",
};

export function Interaction({
  ctx,
  root,
  view,
  message: m,
  groups,
  locked,
}: {
  ctx: Context;
  root: string;
  view: Row;
  message: Row;
  groups: Anchor[];
  locked: boolean;
}) {
  const cid = view.case_id,
    step = m.step_id;
  const { value: data, error } = useRead(
    root + "/cases/" + url(cid) + "/ssd/interaction?step_id=" + url(step),
    ctx.version,
  );
  const fields: Row[] = data?.request_fields || [];
  const decisions: Row[] | undefined = data?.decisions;
  const input = m.input_fields ?? fields.map((f) => f.path);
  const targets = [
    ...new Set<string>(m.operations.map((o: Row) => o.target.split(".")[0])),
  ].map((id) => view.entities?.find((e: Row) => e.id === id)?.name || id);
  return (
    <div className="pad rr-inspect">
      <small>{numberLabel(m)} · 交互详情</small>
      <h2>{messageTitle(view, m)}</h2>
      <dl>
        <dt>发送方</dt>
        <dd>{actor(view, m.sender)}</dd>
        <dt>操作</dt>
        <dd>
          {m.kind === "response"
            ? "返回"
            : [...new Set(m.operations.map((o: Row) => o.operation))].join(
                "、",
              ) || "请求"}
        </dd>
        <dt>数据</dt>
        <dd>
          {input.length
            ? input.length + " 个输入字段"
            : targets.join("、") ||
              (m.kind === "response" ? "响应数据" : "未标明")}
        </dd>
        <dt>接收方</dt>
        <dd>{actor(view, m.receiver)}</dd>
      </dl>
      <p>{m.text || "无同版交互正文"}</p>
      <h3>挂载分布</h3>
      <Distribution groups={groups} />
      {error && <Warn text={error} />}
      {!!m.operations.length && (
        <details>
          <summary>操作实体及属性</summary>
          {m.operations.map((o: Row, i: number) => (
            <p key={i}>
              {o.operation} · {o.target}
            </p>
          ))}
        </details>
      )}
      {(input.length > 0 || m.interface_id) && (
        <details>
          <summary>接口字段及约束</summary>
          {m.interface_id && <code>{m.interface_id}</code>}
          {input.map((path: string) => {
            const field = fields.find((f) => f.path === path);
            return (
              <p key={path}>
                <b>{path}</b>
                <br />
                {field
                  ? Object.entries(field)
                      .filter(([k]) => k !== "path")
                      .map(
                        ([k, v]) =>
                          (terms[k] || k) +
                          " " +
                          (typeof v === "boolean"
                            ? v
                              ? "是"
                              : "否"
                            : Array.isArray(v)
                              ? v.join("、")
                              : String(v)),
                      )
                      .join(" · ")
                  : data
                    ? "无同版字段约束"
                    : "待加载"}
              </p>
            );
          })}
          {data && !input.length && <p>无本次输入字段</p>}
        </details>
      )}
      {!!m.sr_event_ids?.length && (
        <details>
          <summary>SR 辅助事件 · {m.sr_event_ids.length}</summary>
          {m.sr_event_ids.map((id: string) => {
            const event = data?.sr_events?.find((e: Row) => e.id === id);
            return (
              <p key={id}>
                <b>
                  {(
                    {
                      validation: "输入校验",
                      authentication: "身份认证",
                      database: "数据库操作",
                    } as Record<string, string>
                  )[event?.kind] || id}
                </b>
                <br />
                {event?.text || (data ? "无同版辅助事件正文" : "待加载")}
              </p>
            );
          })}
        </details>
      )}
      <details>
        <summary>
          03 启用与跳过判定{decisions && " · " + decisions.length}
        </summary>
        {data && !decisions?.length && (
          <p>{decisions ? "此步没有识别判定" : "03 尚未完成"}</p>
        )}
        {decisions?.map((x) => (
          <section key={x.decision_id}>
            <Tag value={x.status} /> {name(x.concern)}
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
      </details>
      <details>
        <summary>原文依据与技术信息</summary>
        {data && !data.locations?.length && <p>无可验证的同版原文定位</p>}
        {data?.locations?.map((x: Row, i: number) => (
          <Citation key={i} item={x} />
        ))}
        <p>交互 ID · {step}</p>
        <Json title="交互原始记录" data={m} />
      </details>
      {!locked && (
        <button onClick={() => missing(ctx, { case_id: cid, step_id: step })}>
          记录漏报
        </button>
      )}
    </div>
  );
}
