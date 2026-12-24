import { useEffect, useState } from "react";
import { X, AlertCircle } from "lucide-react";
export type Row = Record<string, any>;
export type Panel = { title: string; body: React.ReactNode };
export type Context = {
  root: string;
  progress: Row;
  refresh: () => void;
  open: (p: Panel | null) => void;
  pin: () => void;
  version: number;
  revise?: (row: Row) => void;
};
export const api = "/api/v1/projects";
export const steps = [
  "交互关联",
  "收集输入",
  "适用判定",
  "生成候选",
  "交互挂载",
  "推导返回",
  "构建场景",
];
export const labels: Record<string, string> = {
  enabled: "启用",
  skipped: "跳过",
  missing_input: "缺输入",
  error: "错误",
  pending: "待核验",
  uncertain: "存疑",
  false_positive: "误报",
  passed: "通过",
  missing: "漏报",
  open: "待处理",
  withdrawn: "已撤销",
  added: "新增",
  modified: "变更",
  removed: "消失",
  unchanged: "未变",
  input: "输入异常",
  misuse: "用户误操作",
  vertical: "垂直越权",
  horizontal: "水平越权",
  authentication: "身份认证",
  target_object: "目标对象",
  database: "数据库失败",
  entity: "实体",
  human: "人类参与者",
  external: "外部服务",
  internal: "系统内部",
  data: "数据",
  relations: "实体间约束",
  inter_entity: "实体间约束",
  single_entity: "单实体约束",
  before: "执行前",
  replace: "替换返回",
  after: "请求后",
  receiver: "接收方",
  sender: "发送方",
  "data.entity": "目标实体",
  stop: "结束",
  confirm_leave: "确认离开",
  confirm_action: "二次确认",
  return_empty: "返回空列表",
  empty_list: "返回空列表",
  mapping: "前置映射",
  "03_applicability": "03 适用判定",
  "04_template": "04 异常模板",
  "05_attach": "05 交互挂载",
  "06_response": "06 返回处理",
  spec_ambiguous: "需求歧义",
  done: "已完成",
  failed: "失败",
  excluded: "未选中",
  running: "进行中",
  reached: "已达目标",
  available: "可用",
  interface: "接口",
  generic: "通用",
  active: "进行中",
  waiting: "等待中",
  unavailable: "外部服务不可用",
};
const evaluationStatuses: Record<string, string> = {
  unavailable: "未评估",
  not_applicable: "不适用",
  partial: "部分结果",
  complete: "已评估",
};
export const evaluationStatus = (s: string) => evaluationStatuses[s] || s;
export const name = (s: string) => labels[s] || s;
export const url = encodeURIComponent;
export function options(keys: string[]) {
  return [...new Set(keys)].filter(Boolean).map((k) => (
    <option key={k} value={k}>
      {name(k)}
    </option>
  ));
}
export function Tag({ value }: { value: string }) {
  return <span className={"tag " + value}>{name(value)}</span>;
}
export function Json({
  data,
  title = "查看原始记录",
}: {
  data: unknown;
  title?: string;
}) {
  return (
    <details>
      <summary>{title}</summary>
      <pre>{JSON.stringify(data, null, 2)}</pre>
    </details>
  );
}
export function Empty({ text }: { text: string }) {
  return <div className="empty">{text}</div>;
}
export function Warn({ text }: { text: string }) {
  return (
    <div className="warn">
      <AlertCircle size={16} />
      {text}
    </div>
  );
}
export function Drawer({ panel, close }: { panel: Panel; close: () => void }) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [close]);
  return (
    <div
      className="overlay"
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <aside role="dialog" aria-label={panel.title}>
        <div className="line sticky">
          <h2>{panel.title}</h2>
          <button aria-label="关闭" onClick={close}>
            <X />
          </button>
        </div>
        {panel.body}
      </aside>
    </div>
  );
}
export async function request(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
) {
  const r = await fetch(path, {
    signal,
    ...(body
      ? {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {}),
  });
  const data = await r.json();
  if (!r.ok) throw Error(data.message || "请求失败，请检查输入或稍后重试");
  return data;
}
export async function all(path: string, signal?: AbortSignal): Promise<Row[]> {
  const out: Row[] = [];
  for (;;) {
    const d = await request(
      path +
        (path.includes("?") ? "&" : "?") +
        "limit=500&offset=" +
        out.length,
      undefined,
      signal,
    );
    out.push(...d.items);
    if (!d.items.length || out.length >= d.matched) return out;
  }
}
export function useRead<T = Row>(path: string, version = 0, many = false) {
  const [state, set] = useState<{ path: string; value?: T; error?: string }>({
    path: "",
  });
  useEffect(() => {
    if (!path) return;
    const ctl = new AbortController();
    const read = many
      ? all(path, ctl.signal)
      : request(path, undefined, ctl.signal);
    read
      .then((value) => {
        if (!ctl.signal.aborted) set({ path, value });
      })
      .catch((e) => {
        if (!ctl.signal.aborted)
          set((old) => ({
            path,
            error: e.message,
            value: old.path === path ? old.value : undefined,
          }));
      });
    return () => ctl.abort();
  }, [path, version, many]);
  return state.path === path ? state : ({ path } as typeof state);
}
export const categories = [
  "mapping",
  "03_applicability",
  "04_template",
  "05_attach",
  "06_response",
  "spec_ambiguous",
];
export function short(ref: string) {
  return ref.startsWith("baseline")
    ? "黄金基线"
    : ref.replace(/^(....)(..)(..)T(..)(..)(..)-/, "$2/$3 $4:$5:$6 · ");
}
