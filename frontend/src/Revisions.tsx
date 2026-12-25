import { useEffect, useState } from "react";
import Markdown from "react-markdown";
import {
  Check,
  X,
  Undo2,
  Download,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import {
  Context,
  Row,
  Empty,
  Warn,
  Json,
  url,
  useRead,
  request,
  name,
} from "./common";
import "./revisions.css";

const labels: Record<string, string> = {
  pending: "待决定",
  accepted: "已接受",
  rejected: "已拒绝",
  blocked: "待核对",
  covered: "已覆盖",
};
function Summary({ counts }: { counts: Row }) {
  return (
    <span className="rr-counts">
      {Object.entries(labels).map(([k, v]) =>
        counts[k] ? (
          <span key={k} className={"rr-" + k}>
            {v} {counts[k]}
          </span>
        ) : null,
      )}
    </span>
  );
}

export function Files({ path, info }: { path: string; info: Row }) {
  const [tick, refresh] = useState(0);
  const q = useRead(path + "/exports", tick);
  const [error, warn] = useState("");
  const retry = async () => {
    try {
      const r = await fetch(path + "/exports", { method: "POST" });
      if (!r.ok) throw Error((await r.json()).message);
      warn("");
      refresh((t) => t + 1);
    } catch (e) {
      warn((e as Error).message);
    }
  };
  if (!q.value)
    return q.error ? (
      <div className="row">
        <Warn text={error || q.error} />
        <button onClick={retry}>重试导出</button>
      </div>
    ) : null;
  const m = q.value;
  return (
    <details className="rr-files">
      <summary>
        <Download size={15} /> 下载本版文档
      </summary>
      <div>
        <strong>
          仅采纳稿纳入已接受内容 · 共 {info.counts.accepted || 0} 条
        </strong>
        {Object.keys(m.sha256).map((f) => (
          <a
            key={f}
            href={
              path + "/exports?release=" + url(m.release) + "&file=" + url(f)
            }
          >
            {f
              .replace(
                /^(accepted|review)\/(.+)$/,
                (_, kind, name) =>
                  kind + "/" + (m.source_paths?.[name] ?? name),
              )
              .replace(/^accepted\//, "采纳稿 · ")
              .replace(/^review\//, "审阅稿 · ")
              .replace(/^changes.jsonl$/, "决定与文案清单")
              .replace(/^changes.diff$/, "原文差异")
              .replace(/^suggestions.jsonl$/, "建议清单")}
          </a>
        ))}
      </div>
    </details>
  );
}

export function Editor({
  item,
  path,
  locked,
  saved,
}: {
  item: Row;
  path: string;
  locked: boolean;
  saved: (message: string) => void;
}) {
  const [text, edit] = useState(item.edited_text ?? item.suggested_text),
    [note, setNote] = useState(item.note);
  const [busy, setBusy] = useState(false),
    [error, warn] = useState("");
  async function submit(status: string) {
    setBusy(true);
    warn("");
    try {
      const result = await request(
        path + "/suggestions/" + item.suggestion_id,
        {
          status,
          edited_text: text.trim() === item.suggested_text ? null : text.trim(),
          note,
          revision: item.revision,
          suggestion_digest: item.suggestion_digest,
        },
      );
      saved(result.export_error ? "决定已保存，导出失败，请重试" : "");
    } catch (e) {
      warn((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="rr-editor panel">
      <div className="line">
        <h2>审阅建议</h2>
        <b className={"rr-" + item.status}>{labels[item.status]}</b>
      </div>
      {item.reason && <Warn text={item.reason} />}
      {item.state === "proposed" && (
        <>
          <p className="rr-label">原始建议 · {item.step}</p>
          <p>{item.suggested_text}</p>
          <div className="line">
            <label htmlFor="edit-suggestion">审定文案</label>
            <button
              className="link"
              disabled={locked || busy}
              onClick={() => edit(item.suggested_text)}
            >
              恢复原建议
            </button>
          </div>
          <textarea
            id="edit-suggestion"
            value={text}
            disabled={locked || busy}
            rows={5}
            maxLength={4000}
            onChange={(e) => edit(e.target.value)}
          />
          <label>
            业务备注
            <textarea
              rows={2}
              disabled={locked || busy}
              value={note}
              maxLength={4000}
              onChange={(e) => setNote(e.target.value)}
            />
          </label>
          {error && <Warn text={error} />}
          {locked ? (
            <small>历史版本只读</small>
          ) : (
            <div className="row wrap">
              <button
                className="primary"
                disabled={busy || !text.trim() || /[\r\n]/.test(text.trim())}
                onClick={() => submit("accepted")}
              >
                <Check size={16} />
                接受
              </button>
              <button disabled={busy} onClick={() => submit("rejected")}>
                <X size={16} />
                拒绝
              </button>
              <button disabled={busy} onClick={() => submit("pending")}>
                <Undo2 size={16} />
                恢复待定
              </button>
            </div>
          )}
          {item.inherited_from && <p>沿用 {item.inherited_from.run_id}</p>}
        </>
      )}
      <hr />
      <small>生成依据 · {item.scenario.template_id}</small>
      <p>{item.scenario.reason}</p>
      <p>{item.scenario.response}</p>
      <small>算法核验　{name(item.review.status)}</small>
      <Json
        title="切点和原文证据"
        data={{
          挂载步骤: item.mount_step_id,
          切点: item.branch,
          证据: item.evidence,
          场景: item.scenario_ids,
        }}
      />
      {!!item.history.length && (
        <Json title="业务决定历史" data={item.history} />
      )}
    </section>
  );
}

function Article({
  data,
  mode,
  selected,
  pick,
}: {
  data: Row;
  mode: number;
  selected: string;
  pick: (id: string) => void;
}) {
  const list = data.items.filter((x: Row) => x.state === "proposed");
  useEffect(() => {
    document
      .getElementById("rr-" + selected)
      ?.scrollIntoView?.({ block: "nearest" });
  }, [selected, mode]);
  const prose = (value: string) => (
    <Markdown skipHtml disallowedElements={["img", "a"]} unwrapDisallowed>
      {value}
    </Markdown>
  );
  if (mode !== 1)
    return (
      <div className="rr-prose">
        {prose(mode === 2 ? data.accepted : data.before + data.after)}
      </div>
    );
  return (
    <div className="rr-prose">
      {prose(data.before)}
      {data.location &&
        !!list.length &&
        data.location.new_heading &&
        prose(data.location.new_heading)}
      {list.map((x: Row) => (
        <button
          id={"rr-" + x.suggestion_id}
          key={x.suggestion_id}
          className={"rr-insert rr-" + x.status}
          aria-pressed={selected === x.suggestion_id}
          onClick={() => pick(x.suggestion_id)}
        >
          <small>
            {x.status === "pending" ? "建议新增" : labels[x.status]} · {x.step}
          </small>
          {x.status !== "rejected" || selected === x.suggestion_id ? (
            <ins>{x.edited_text || x.suggested_text}</ins>
          ) : null}
        </button>
      ))}
      {data.items
        .filter((x: Row) => x.state === "blocked")
        .map((x: Row) => (
          <button
            key={x.suggestion_id}
            id={"rr-" + x.suggestion_id}
            className="rr-insert rr-blocked"
            onClick={() => pick(x.suggestion_id)}
          >
            待核对 · {x.reason}
          </button>
        ))}
      {prose(data.after)}
    </div>
  );
}

export function Revisions({ ctx, initial }: { ctx: Context; initial: Row }) {
  const root = ctx.root + "/rr-revisions";
  const [tick, bump] = useState(0),
    [version, choose] = useState(""),
    [cid, select] = useState(initial.cid || ""),
    [sid, pick] = useState(initial.sid || ""),
    [mode, view] = useState(1),
    [pending, filter] = useState(false),
    [msg, warn] = useState("");
  useEffect(() => {
    const t = setInterval(() => {
      if (!document.hidden) bump((n) => n + 1);
    }, 5000);
    return () => clearInterval(t);
  }, []);
  const list = useRead(root, tick + ctx.version);
  const latest = list.value?.latest;
  useEffect(() => {
    if (!version && latest) choose(latest.version);
  }, [version, latest]);
  const locked = version !== latest?.version;
  const path = root + "/" + version;
  const old = useRead(version && locked ? path : "", ctx.version);
  const info = locked ? old.value : latest;
  const cases: Row[] = info?.cases || [];
  const shown = cases.filter((c) => !pending || c.counts.pending);
  const active =
    shown.find((c) => c.case_id === cid)?.case_id || shown[0]?.case_id;
  const result = useRead(
    active ? path + "/cases/" + url(active) : "",
    ctx.version,
  );
  const data = result.error ? undefined : result.value;
  const entries: Row[] = (data?.items || []).filter(
    (x: Row) => !pending || x.status === "pending",
  );
  const current =
    entries.find(
      (x) => x.suggestion_id === sid || x.scenario_ids.includes(sid),
    ) ||
    entries.find((x) => x.status === "pending") ||
    entries[0];
  const pos = entries.indexOf(current);
  const ci = shown.findIndex((c) => c.case_id === active);
  const move = (delta: number) => {
    const target = entries[pos + delta];
    if (target) pick(target.suggestion_id);
    else if (shown[ci + delta]) {
      select(shown[ci + delta].case_id);
      pick("");
    }
    view(1);
  };
  if (!info)
    return (
      <Empty
        text={
          list.error ||
          old.error ||
          (list.value && !latest
            ? "此轮尚无原文修订稿。请由内网 Agent 准备原文锚点与评审结果。"
            : "读取修订稿…")
        }
      />
    );
  return (
    <>
      <div className="panel rr-toolbar line wrap">
        <div className="row wrap">
          <select
            aria-label="修订版本"
            value={version}
            onChange={(e) => choose(e.target.value)}
          >
            {list.value?.versions.map((v: string, i: number) => (
              <option key={v} value={v}>
                {i ? "历史" : "最新"} · {v.slice(0, 10)}
              </option>
            ))}
          </select>
          <Summary counts={info.counts} />
        </div>
        <Files key={version + info.release} path={path} info={info} />
      </div>
      {locked && (
        <Warn text="新修订稿已就绪，当前展示历史版本。请切换至最新版本后审阅。" />
      )}
      {(msg || result.error || list.error) && (
        <Warn text={msg || result.error || list.error || ""} />
      )}
      <div className="rr-grid">
        <section className="panel rr-cases">
          <label>
            <input
              checked={pending}
              onChange={(e) => filter(e.target.checked)}
              type="checkbox"
            />{" "}
            仅看待决定
          </label>
          {shown.map((c) => (
            <button
              key={c.case_id}
              aria-pressed={active === c.case_id}
              onClick={() => {
                select(c.case_id);
                pick("");
                view(1);
              }}
            >
              <b>
                {ctx.progress.cases.find((x: Row) => x.case_id === c.case_id)
                  ?.name || c.case_id}
              </b>
              <small>{c.case_id}</small>
              <Summary counts={c.counts} />
            </button>
          ))}
        </section>
        {!active && <Empty text="没有待决定的建议" />}
        {data && (
          <section className="panel rr-paper">
            <div className="line wrap">
              <div className="row">
                {["原文", "显示修订", "仅已接受"].map((v, i) => (
                  <button
                    key={v}
                    aria-pressed={mode === i}
                    onClick={() => view(i)}
                  >
                    {v}
                  </button>
                ))}
              </div>
              <div className="row">
                <button
                  aria-label="上一条"
                  disabled={pos === 0 && ci === 0}
                  onClick={() => move(-1)}
                >
                  <ChevronLeft size={16} />
                </button>
                {pos + 1} / {entries.length}
                <button
                  aria-label="下一条"
                  disabled={
                    pos === entries.length - 1 && ci === shown.length - 1
                  }
                  onClick={() => move(1)}
                >
                  <ChevronRight size={16} />
                </button>
              </div>
            </div>
            <small>{data.location?.file || "原文位置待核对"}</small>
            <Article
              data={pending ? { ...data, items: entries } : data}
              mode={mode}
              selected={current?.suggestion_id}
              pick={(id) => {
                pick(id);
              }}
            />
          </section>
        )}
        {current && (
          <Editor
            key={version + current.suggestion_id + current.revision}
            item={current}
            locked={locked}
            path={path}
            saved={(message) => {
              pick(current.suggestion_id);
              warn(message);
              ctx.refresh();
            }}
          />
        )}
      </div>
    </>
  );
}
