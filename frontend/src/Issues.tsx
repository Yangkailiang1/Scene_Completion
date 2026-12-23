import { useState, useRef, useEffect } from "react";
import {
  Context,
  Row,
  Warn,
  options,
  categories,
  request,
  Tag,
  useRead,
  Json,
  name,
  Empty,
} from "./common";
export function Review({ ctx, row }: { ctx: Context; row: Row }) {
  const [draft, set] = useState<Row>(row.review);
  const [message, info] = useState(""),
    [failure, fail] = useState("");
  const rev = useRef(draft.revision),
    timer = useRef<number>(),
    queue = useRef(Promise.resolve()),
    latest = useRef(0);
  const path = ctx.root + "/scenarios/" + row.scenario_id;
  useEffect(() => {
    if (!latest.current) {
      rev.current = row.review.revision;
      set(row.review);
    }
  }, [row.review]);
  function change(patch: Row, delay = 0) {
    ctx.pin();
    const next = { ...draft, ...patch };
    if (["pending", "passed"].includes(next.status)) next.issue_category = null;
    set(next);
    info("保存中…");
    fail("");
    const seq = ++latest.current;
    window.clearTimeout(timer.current);
    const submit = () => {
      queue.current = queue.current.then(async () => {
        try {
          const { status, note, issue_category } = next;
          const saved = await request(path + "/review", {
            status,
            note,
            issue_category,
            revision: rev.current,
          });
          rev.current = saved.revision;
          if (seq === latest.current) {
            set(saved);
            info("已保存 · r" + saved.revision);
            ctx.refresh();
          }
        } catch (e) {
          if (seq === latest.current) {
            fail((e as Error).message);
            info("");
          }
        }
      });
    };
    if (delay) timer.current = window.setTimeout(submit, delay);
    else submit();
  }
  async function reconcile() {
    const v = await request(path);
    if (
      window.confirm(
        "当前记录为" +
          name(v.review.status) +
          " " +
          v.review.note +
          "。确定用本页草稿覆盖此版本？",
      )
    ) {
      rev.current = v.review.revision;
      change({});
    }
  }
  return (
    <section>
      <div className="line">
        <h3>核验结论</h3>
        <small>
          {message ||
            (draft.origin === "inherited" ? "沿用 " + draft.run_id : "")}
        </small>
      </div>
      <div className="row marks">
        {["passed", "uncertain", "false_positive", "pending"].map((s) => (
          <button
            key={s}
            aria-pressed={draft.status === s}
            onClick={() => change({ status: s })}
          >
            {s === "pending" ? "撤销" : name(s)}
          </button>
        ))}
      </div>
      {["uncertain", "false_positive"].includes(draft.status) && (
        <select
          aria-label="问题归因"
          value={draft.issue_category || ""}
          onChange={(e) => change({ issue_category: e.target.value || null })}
        >
          <option value="">选择归因（可选）</option>
          {options(categories)}
        </select>
      )}
      <textarea
        placeholder="填写核验备注，自动保存"
        maxLength={4000}
        value={draft.note}
        onChange={(e) => change({ note: e.target.value }, 600)}
      />
      {failure && (
        <>
          <Warn text={failure} />
          <button onClick={reconcile}>核对最新记录并重试</button>
        </>
      )}
    </section>
  );
}
export function MissingForm({ ctx, start }: { ctx: Context; start: Row }) {
  const [data, set] = useState<Row>({
    revision: 0,
    status: "open",
    expected_concern: "",
    expected_exception: "",
    note: "",
    ...start,
  });
  const [id] = useState(start.id || crypto.randomUUID());
  const [error, fail] = useState("");
  const update = (k: string, v: string) => set({ ...data, [k]: v });
  async function save(status: string) {
    const fields =
      "case_id step_id decision_id expected_group expected_concern expected_exception note issue_category revision".split(
        " ",
      );
    const body = Object.fromEntries(
      fields.map((k) => [
        k,
        data[k] === "" && ["expected_group", "issue_category"].includes(k)
          ? null
          : data[k],
      ]),
    );
    try {
      await request(ctx.root + "/missing/" + id, { ...body, status });
      ctx.refresh();
      ctx.open(null);
    } catch (e) {
      fail((e as Error).message);
    }
  }
  return (
    <div className="form">
      <p>
        {data.case_id} · {data.step_id}
      </p>
      {data.explanation && <Warn text={data.explanation} />}
      {["expected_group", "expected_concern", "expected_exception", "note"].map(
        (k, i) => (
          <label key={k}>
            {
              [
                "期望分组（选填）",
                "期望关注点",
                "期望异常描述",
                "备注（选填）",
              ][i]
            }
            <textarea
              value={data[k] || ""}
              rows={i > 1 ? 3 : 1}
              maxLength={i > 1 ? 4000 : 200}
              onChange={(e) => update(k, e.target.value)}
            />
          </label>
        ),
      )}
      <select
        aria-label="问题归因"
        value={data.issue_category || ""}
        onChange={(e) => update("issue_category", e.target.value)}
      >
        <option value="">选择归因（可选）</option>
        {options(categories)}
      </select>
      {error && <Warn text={error} />}
      <div className="row">
        <button
          className="primary"
          disabled={
            !data.expected_concern.trim() || !data.expected_exception.trim()
          }
          onClick={() => save("open")}
        >
          {data.status === "withdrawn" ? "恢复记录" : "保存漏报"}
        </button>
        {data.id && data.status === "open" && (
          <button onClick={() => save("withdrawn")}>撤销漏报</button>
        )}
      </div>
    </div>
  );
}
export function missing(ctx: Context, start: Row) {
  ctx.pin();
  ctx.open({
    title: start.decision_id ? "记录误跳过" : "记录漏报",
    body: <MissingForm ctx={ctx} start={start} />,
  });
}
export function Issues({
  ctx,
  jump,
}: {
  ctx: Context;
  jump: (id: string) => void;
}) {
  const [filters, set] = useState<Row>({});
  const rows = useRead<Row[]>(ctx.root + "/issues", ctx.version, true);
  const withdrawn = useRead<Row[]>(
    ctx.root + "/missing?status=withdrawn",
    ctx.version,
    true,
  );
  const all = [
    ...(rows.value || []),
    ...(withdrawn.value || []).map(
      (r): Row => ({ ...r, type: "withdrawn", concern: r.expected_concern }),
    ),
  ];
  const list = all.filter((r) =>
    Object.entries(filters).every(([k, v]) => !v || r[k] === v),
  );
  return (
    <>
      <div className="row wrap">
        {["type", "issue_category", "case_id", "step_id", "concern"].map(
          (k, i) => (
            <select
              key={k}
              onChange={(e) => set({ ...filters, [k]: e.target.value })}
            >
              <option value="">
                全部{["类型", "归因", "用例", "步骤", "关注点"][i]}
              </option>
              {options(all.map((r) => r[k]))}
            </select>
          ),
        )}
      </div>
      <p>
        <a href={ctx.root + "/review_digest"} download="review_digest.json">
          下载问题摘要与证据
        </a>
      </p>
      {rows.error && <Warn text={rows.error} />}
      {!list.length && <Empty text="当前没有匹配的问题" />}
      {list.map((r) => (
        <section key={r.id || r.scenario_id}>
          <div className="line">
            <Tag value={r.type} />
            <small>
              {r.case_id} · {r.step_id} · r{r.revision}
            </small>
          </div>
          <p>
            {name(r.concern)} · {name(r.issue_category) || "未归因"}
          </p>
          <p>
            {r.expected_exception} {r.note}
          </p>
          <button
            onClick={() =>
              r.scenario_id ? jump(r.scenario_id) : missing(ctx, r)
            }
          >
            {r.scenario_id ? "查看场景" : "编辑记录"}
          </button>
          <Json data={r} />
        </section>
      ))}
    </>
  );
}
