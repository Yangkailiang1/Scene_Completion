import { useState } from "react";
import { Context, Row, steps, url, useRead, Warn } from "./common";

export function duration(ns?: number | null) {
  if (ns == null) return "—";
  if (ns < 1000000) return (ns / 1000).toFixed(1) + " µs";
  if (ns < 1000000000) return (ns / 1000000).toFixed(2) + " ms";
  return (ns / 1000000000).toFixed(2) + " s";
}
export function clock(row?: Row) {
  if (row?.state === "reused") return "复用";
  if (row?.state === "interrupted") return "计时中断";
  if (row?.state === "running") return "约 " + duration(row.live_ns);
  return row?.elapsed_ns == null ? "未采集" : duration(row.elapsed_ns);
}
export function TimeDetail({ row }: { row?: Row }) {
  if (!row) return null;
  return (
    <section>
      <strong>步骤耗时　{clock(row)}</strong>
      {row.started_at && (
        <p>
          {new Date(row.started_at).toLocaleString()} 至{" "}
          {row.finished_at
            ? new Date(row.finished_at).toLocaleString()
            : "未结束"}
        </p>
      )}
      {row.reused_from && (
        <p>
          复用自 {row.reused_from}
          <br />
          {row.original
            ? "原实跑 " +
              duration(row.original.elapsed_ns) +
              " · " +
              row.original.run_id +
              "（不计入本轮）"
            : "原实跑耗时不可用"}
        </p>
      )}
    </section>
  );
}
function overview(t: Row) {
  if (t.coverage === "unmeasured") return "未采集";
  const filters = Object.values(t.scope).filter(Boolean).join(" · ");
  return [
    clock(t.run),
    filters || "全部用例",
    "至 0" + t.requested_until,
    t.reuse_ratio == null
      ? "无已完成步骤"
      : "复用 " + Math.round(t.reuse_ratio * 100) + "%",
    t.coverage === "partial" ? "部分记录" : "",
  ]
    .filter(Boolean)
    .join("　·　");
}
export function Timing({
  ctx,
  data,
  runs,
}: {
  ctx: Context;
  data?: Row;
  runs: Row[];
}) {
  const [base, set] = useState("");
  const prev = useRead(
    base
      ? ctx.root.slice(0, ctx.root.lastIndexOf("/") + 1) + url(base) + "/timing"
      : "",
    ctx.version,
  );
  if (!data) return null;
  return (
    <details className="panel timings">
      <summary>
        执行耗时　<span>{overview(data)}</span>
      </summary>
      <div className="line wrap">
        <p>
          缓存查找与校验 {duration(data.lookup_ns)}　其他开销{" "}
          {duration(data.other_ns)}
        </p>
        <select
          value={base}
          aria-label="耗时对比运行"
          onChange={(e) => set(e.target.value)}
        >
          <option value="">选择对比运行</option>
          {runs
            .filter((r) => r.run_id !== ctx.progress.run_id)
            .map((r) => (
              <option key={r.ref} value={r.ref}>
                {r.run_id}
              </option>
            ))}
        </select>
      </div>
      {prev.error && <Warn text={prev.error} />}
      {prev.value && <p>对比轮　{overview(prev.value)}</p>}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "步骤",
                "实跑成功",
                "复用",
                "累计",
                "平均",
                "最慢用例",
                "失败 / 耗时",
                ...(base ? ["对比轮平均"] : []),
              ].map((x) => (
                <th key={x}>{x}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.stages.map((r: Row, i: number) => (
              <tr key={i}>
                <td>{steps[i]}</td>
                <td>{r.executed}</td>
                <td>{r.reused}</td>
                <td>{duration(r.total_ns)}</td>
                <td>{duration(r.mean_ns)}</td>
                <td>
                  {r.slowest} {duration(r.max_ns)}
                </td>
                <td>
                  {r.failed} / {duration(r.failed_ns)}
                </td>
                {base && <td>{duration(prev.value?.stages[i].mean_ns)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <small>
        累计与平均仅统计成功实跑的步骤，复用来源耗时请点击矩阵中的对应步骤查看。
      </small>
    </details>
  );
}
