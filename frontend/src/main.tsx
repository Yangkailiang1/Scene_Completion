import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Layers,
  FilePenLine,
  Activity,
  FileSearch,
  MessageSquareWarning,
  ChartNoAxesColumn,
  Radio,
  Box,
} from "lucide-react";
import {
  Context,
  api,
  Row,
  Panel,
  Drawer,
  useRead,
  short,
  url,
  Warn,
  Empty,
  Tag,
  Json,
  name,
} from "./common";
import { Progress, Metrics } from "./Progress";
import { Scenarios } from "./Scenarios";
import { Issues } from "./Issues";
import { Revisions } from "./Revisions";
import { Evaluation } from "./Evaluation";
import "./style.css";
function useLive(path: string) {
  const [data, set] = useState<Row>(),
    [error, warn] = useState(""),
    [time, tick] = useState("");
  useEffect(() => {
    if (!path) return;
    let timer: number,
      tag = "",
      delay = 2000,
      active = true;
    const ctl = new AbortController();
    async function poll() {
      window.clearTimeout(timer);
      if (!active || document.hidden) return;
      try {
        const r = await fetch(path, {
          signal: ctl.signal,
          headers: tag ? { "If-None-Match": tag } : {},
        });
        if (r.status === 304) delay = Math.min(delay + 2000, 10000);
        else if (r.ok) {
          const value = await r.json();
          if (!active) return;
          tag = r.headers.get("etag") || "";
          delay = 2000;
          set(value);
        } else throw Error();
        tick(new Date().toLocaleTimeString("zh-CN", { hour12: false }));
        warn("");
      } catch {
        if (active) warn("连接中断，保留上次结果并自动重连");
      }
      if (active) timer = window.setTimeout(poll, delay);
    }
    poll();
    document.addEventListener("visibilitychange", poll);
    return () => {
      active = false;
      ctl.abort();
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", poll);
    };
  }, [path]);
  return { data, error, time };
}
function Desk({
  pid,
  projects,
  select,
}: {
  pid: string;
  projects: Row[];
  select: (s: string) => void;
}) {
  const path = api + "/" + url(pid);
  const { data: live, time, error } = useLive(path + "/live");
  const [pin, setPin] = useState(""),
    [version, bump] = useState(0),
    [view, tab] = useState(0),
    [initial, start] = useState<Row>({}),
    [panel, open] = useState<Panel | null>(null);
  const bases = useRead<Row[]>(path + "/baselines", version);
  const locked = bases.value?.filter((x) => x.valid) || [];
  const ref = pin || live?.latest || locked.find((x) => x.default)?.ref || "";
  const root = path + "/runs/" + url(ref);
  useEffect(() => bump((n) => n + 1), [live]);
  const { value: p, error: problem } = useRead(
    ref ? root + "/progress" : "",
    version,
  );
  const ctx: Context = {
    progress: p || {},
    revise: (r: Row) => go(4, { cid: r.case_id, sid: r.scenario_id }),
    root,
    version,
    refresh: () => bump((n) => n + 1),
    open,
    pin: () => setPin(ref),
  };
  const go = (n: number, seed: Row = {}) => {
    start(seed);
    tab(n);
    open(null);
    if (n > 0 && ref) setPin(ref);
  };
  const jump = (sid: string) => go(1, { sid }),
    review = (cid: string) => go(1, { cid });
  const runs: Row[] = live?.runs || [];
  const compare = [
    ...runs
      .slice(Math.max(0, runs.findIndex((x) => x.ref === ref) + 1))
      .filter(
        (x) =>
          x.complete != null &&
          JSON.stringify(x.scope) === JSON.stringify(p?.scope),
      ),
    ...locked,
    ...runs,
  ];
  const unique = compare.filter(
    (v, i) => v.ref !== ref && compare.findIndex((b) => b.ref === v.ref) === i,
  );
  return (
    <>
      <header>
        <nav>
          <div className="brand">
            <b>
              <Layers />
            </b>
            异常场景工作台
          </div>
          <button aria-pressed={!view} onClick={() => go(0)}>
            <Activity />
            运行进度
          </button>
          <button aria-pressed={view > 0 && view < 4} onClick={() => go(1)}>
            <FileSearch />
            场景核验
          </button>
          <button aria-pressed={view === 4} onClick={() => go(4)}>
            <FilePenLine />
            原文修订
          </button>
          <div className="grow" />
          <Box size={17} />
          <select
            aria-label="项目"
            value={pid}
            onChange={(e) => select(e.target.value)}
          >
            {projects.map((x) => (
              <option key={x.project_id}>{x.project_id}</option>
            ))}
          </select>
        </nav>
      </header>
      <main>
        <div className="line headline">
          <h1>{view === 4 ? "原文修订" : view ? "场景核验" : "运行进度"}</h1>
          <div className="row">
            {p && (
              <>
                <button
                  onClick={() =>
                    open({ title: "运行统计", body: <Metrics ctx={ctx} /> })
                  }
                >
                  <ChartNoAxesColumn />
                  统计
                </button>
                <button
                  onClick={() => {
                    ctx.pin();
                    open({
                      title: "核验问题",
                      body: <Issues ctx={ctx} jump={jump} />,
                    });
                  }}
                >
                  <MessageSquareWarning />
                  问题{" "}
                  {p.reviews.missing +
                    (p.reviews.counts.false_positive || 0) +
                    (p.reviews.counts.uncertain || 0)}
                </button>
              </>
            )}
            <select
              aria-label="运行版本"
              value={pin}
              onChange={(e) => {
                setPin(e.target.value);
                start({});
              }}
            >
              <option value="">自动跟随最新运行</option>
              {[...runs, ...locked].map((x) => (
                <option value={x.ref} key={x.ref}>
                  {x.valid
                    ? "黄金基线 · " + x.run_id
                    : short(x.ref) + (x.complete ? " · 完整" : " · 局部")}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="line strap">
          <div className="row wrap">
            <Radio size={16} />
            {pin ? "固定版本" : "自动跟随"}
            <span className="mono">{p?.run_id || "等待运行"}</span>
            {p && (
              <Tag
                value={
                  p.baseline
                    ? "黄金基线 · 只读"
                    : p.complete
                      ? "全量已汇总"
                      : p.complete === false
                        ? "局部结果"
                        : p.requested_until < 7
                          ? "排查至 0" + p.requested_until
                          : "未汇总"
                }
              />
            )}
            {pin && live?.latest && live.latest !== pin && (
              <button
                className="link"
                onClick={() => {
                  setPin("");
                  go(0);
                }}
              >
                查看最新进展
              </button>
            )}
          </div>
          <small>上次同步　{time}</small>
        </div>
        {(error || problem || p?.stale) && (
          <Warn
            text={error || problem || "运行正在更新，暂时保留上次一致结果"}
          />
        )}
        {live?.warnings.map((w: string) => (
          <Warn key={w} text={w} />
        ))}
        {live && Object.keys(live.errors).length > 0 && (
          <Json title="映射失败的用例" data={live.errors} />
        )}
        {live?.unknown && <Warn text="暂无新进展，进程状态未知" />}
        {live?.pending.length > 0 && (
          <Json
            title={"待交付用例 · " + live?.pending.length}
            data={live?.pending}
          />
        )}
        {live?.agent && (
          <p>
            Agent 自报 · {live.agent.phase}　
            {!live.agent.expired && name(live.agent.state)}　
            {live.agent.message}　{live.agent.updated_at}
          </p>
        )}
        {!p || !live ? (
          <div className="panel">
            <Empty
              text={
                live
                  ? "已提交 " + live.ready.length + " 个用例，等待运行快照"
                  : "正在连接工作台…"
              }
            />
          </div>
        ) : (
          <div key={root}>
            {!view ? (
              <Progress ctx={ctx} live={live} jump={jump} review={review} />
            ) : view === 4 ? (
              <Revisions ctx={ctx} initial={initial} />
            ) : (
              <>
                <div className="tabs row">
                  {["生成结果", "跨轮对比", "三方评审"].map((s, i) => (
                    <button
                      key={s}
                      aria-pressed={view === i + 1}
                      onClick={() => go(i + 1)}
                    >
                      {s}
                    </button>
                  ))}
                </div>
                {view === 3 ? (
                  <Evaluation ctx={ctx} />
                ) : (
                  <Scenarios
                    key={view + JSON.stringify(initial)}
                    ctx={ctx}
                    initial={initial}
                    bases={unique}
                    diff={view === 2}
                  />
                )}
              </>
            )}
          </div>
        )}
      </main>
      {panel && <Drawer panel={panel} close={() => open(null)} />}
    </>
  );
}
function App() {
  const [pid, set] = useState("");
  const { data, error } = useLive(api);
  if (!data?.items.length)
    return <Empty text={error || "等待 Agent 交付项目…"} />;
  const id = pid || data.items[0].project_id;
  return <Desk key={id} pid={id} projects={data.items} select={set} />;
}
createRoot(document.getElementById("root")!).render(<App />);
