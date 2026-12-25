import { Row, Json, Warn } from "./common";

export function IsolationGaps({ rows = [] }: { rows?: Row[] }) {
  if (!rows.length) return null;
  return (
    <details className="scope-gaps">
      <summary>
        水平越权缺少隔离依据 · {rows.length} 项 <small>不阻塞生成与评审</small>
      </summary>
      <p>以下操作未生成水平越权场景。补充用户与实体的归属依据后可重新判定。</p>
      <ul>
        {rows.map((x) => (
          <li key={x.decision_id}>
            {x.case_id} · {x.step_id}　
            <b>
              {x.operation} × {x.targets.join("、")}
            </b>
          </li>
        ))}
      </ul>
    </details>
  );
}

export function Citation({ item: x }: { item: Row }) {
  const coordinate = x.cell_range
    ? (x.sheet || x.locator) + "!" + x.cell_range
    : "L" +
      x.line_start +
      (x.line_end !== x.line_start ? "–" + x.line_end : "");
  if (x.gap)
    return (
      <p className="gap">
        {x.ref} · 缺少原文定位（{x.gap}）
      </p>
    );
  return (
    <details className="citation">
      <summary>
        <span>{x.path.replace(/^source\//, "")}</span> <b>{coordinate}</b>
        {x.step_label && " · " + x.step_label}
      </summary>
      <blockquote>
        <mark>{x.text}</mark>
      </blockquote>
      <small>{x.ref}</small>
      <small>SHA-256 · {x.sha256}</small>
    </details>
  );
}

export function Origins({ trace: t, row }: { trace: Row; row: Row }) {
  const source = t.origins;
  const direct = new Set<string>(source?.direct || []);
  const list = Object.entries<Row>(t.evidence || {});
  const used = list.filter(
    ([ref]) =>
      direct.has(ref) || [...direct].some((k) => k.startsWith(ref + "/")),
  );
  const other = list.filter((e) => !used.includes(e));
  const item = ([k, v]: [string, Row]) => (
    <Json
      key={k}
      title={(v.error ? "⚠ " + v.error + " · " : "") + k}
      data={v.value ?? v}
    />
  );
  const e = source?.existing;
  return (
    <div className="origin-list">
      <h3>原文定位</h3>
      <p>
        {row.step_id} → {row.mount_step_id}
      </p>
      {!source?.archived && <p>该运行未归档原文定位，可查看标准输入。</p>}
      {source?.errors.map((text: string) => (
        <Warn key={text} text={text} />
      ))}
      {source?.locations.map((x: Row, i: number) => (
        <Citation key={i} item={x} />
      ))}
      {row.response_source === "template" && (
        <p>
          处理来自模板 · <code>{row.source_id}</code>
        </p>
      )}
      <h3>原文已有异常 E</h3>
      {!e ? (
        <p>尚无已发布评审</p>
      ) : (
        <>
          <small>评审版本 · {e.eval_id}</small>
          {!e.members.length && <p>本版暂无已确认的原文对应。</p>}
          {e.members.map((m: Row) => (
            <div className="e-fact" key={m.id}>
              <b>{m.condition}</b>
              <p>{m.expected}</p>
              <small>{m.refs.join(" · ")}</small>
            </div>
          ))}
        </>
      )}
      <details>
        <summary>判定依据 · {used.length}</summary>
        {used.map(item)}
      </details>
      {other.length > 0 && (
        <details>
          <summary>其他候选资料 · {other.length}</summary>
          {other.map(item)}
        </details>
      )}
    </div>
  );
}
