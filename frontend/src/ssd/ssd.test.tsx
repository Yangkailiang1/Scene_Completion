import { afterEach, it, expect, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { Scenarios } from "../Scenarios";
import { anchors, keyFor, roleNote, messageTitle, concise } from "./model";
import { CaseSsd } from "./CaseSsd";

const view = {
  case_id: "C",
  case_name: "修改商品",
  actors: [
    { id: "A", role: "merchant", name: "商家" },
    { id: "B", role: "guest", name: "访客" },
    { id: "S", name: "商城" },
  ],
  entities: [{ id: "Product", name: "商品" }],
  interactions: [
    {
      kind: "request",
      sender: "A",
      receiver: "S",
      step_id: "q",
      ordinal: 1,
      text: "修改请求",
      operations: [],
    },
    {
      kind: "response",
      sender: "S",
      receiver: "A",
      step_id: "r",
      ordinal: 2,
      text: "修改成功",
      operations: [],
    },
  ],
  stage_07_ready: true,
  source_status: "complete",
  published: true,
};
const row = {
  case_id: "C",
  scenario_id: "s",
  step_id: "q",
  mount_step_id: "q",
  targets: ["Product.name"],
  slot: "data.entity",
  branch: { after_step_id: "q" },
  prefix: ["q"],
  template_id: "role_denied",
  role: "guest",
  concern: "vertical",
  reason: "无操作权限",
  trigger: { condition: "无操作权限" },
  steps: [
    {
      no: 1,
      kind: "handling",
      sender: { id: "S", name: "商城" },
      receiver: { id: "A", name: "商家" },
      text: "无法访问",
    },
  ],
};
const ctx = {
  root: "/runs/new",
  progress: {
    cases: [{ case_id: "C", name: "创建商品", last_completed_step: 7 }],
  },
  pin: vi.fn(),
  refresh: vi.fn(),
  open: vi.fn(),
  version: 0,
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

it("同实体属性归一，多实体集合排序，不重复计数", () => {
  const list = anchors(view, [
    row,
    row,
    { ...row, targets: ["Product", "Product.price"], scenario_id: "new" },
  ]);
  expect(list).toHaveLength(1);
  expect(list[0].title).toContain("商品");
  expect(list[0].rows).toHaveLength(2);
  expect(keyFor({ ...row, targets: ["X", "Product"] })).toBe(
    keyFor({ ...row, targets: ["Product.name", "X.id"] }),
  );
  expect(roleNote(view, { ...row, role: "merchant" })).toBe("");
});

it("越权角色不改变生命线，已知对象显示虚线，未知对象不猜测", () => {
  const props = {
    view,
    groups: anchors(view, [row]),
    r: row,
    selected: "",
    onAnchor: vi.fn(),
    onStep: vi.fn(),
    filtered: new Set(["s"]),
    reset: vi.fn(),
  };
  const v = render(<CaseSsd {...props} />);
  expect(v.container.querySelectorAll(".rr-head b")).toHaveLength(2);
  expect(v.container.querySelector(".rr-alt")?.textContent).toContain(
    "越权角色：访客，原路径参与者：商家",
  );
  expect(v.container.querySelector(".rr-alt .reply.left")).toBeTruthy();
  v.rerender(
    <CaseSsd
      {...props}
      r={{ ...row, steps: [{ ...row.steps[0], receiver: null }] }}
    />,
  );
  expect(v.container.querySelector(".rr-alt .reply")).toBeNull();
  expect(v.container.textContent).toContain("反馈对象待确认");
});

it("消失的整个用例只请求基准图，保留旧详情且不可写", async () => {
  const old = { ...row, case_id: "old" };
  const get = vi.fn(async (url: string) => {
    if (url.includes("/diff"))
      return Response.json({
        base: { ref: "base" },
        cases: ["C", "old"],
        items: [{ before: old, kind: "removed", scenario_id: "s" }],
        summary: { removed: 1 },
      });
    if (url.endsWith("/ssd")) return Response.json({ ...view, case_id: "old" });
    if (url.endsWith("/trace"))
      return Response.json({
        stages: { 3: [] },
        absent: [],
        missing_decisions: [],
        evidence: {},
      });
    if (url.endsWith("/scenarios/s"))
      return Response.json({ scenario: old, display: old });
    return Response.json({ items: [old], matched: 1 });
  });
  vi.stubGlobal("fetch", get);
  const v = render(
    <Scenarios ctx={ctx} initial={{}} bases={[{ ref: "base" }]} diff />,
  );
  await screen.findByText(/本轮已移除/);
  fireEvent.click(screen.getByText("仅看有变化的用例"));
  await waitFor(() =>
    expect(v.container.querySelector(".list button")).toBeTruthy(),
  );
  fireEvent.click(v.container.querySelector(".list button")!);
  await waitFor(() =>
    expect(v.container.querySelector(".rr-alt")).toBeTruthy(),
  );
  expect(get.mock.calls.some(([p]) => p === "/runs/base/cases/old/ssd")).toBe(
    true,
  );
  expect(get.mock.calls.some(([p]) => p === "/runs/new/cases/old/ssd")).toBe(
    false,
  );
  expect(screen.queryByRole("button", { name: "通过" })).toBeNull();
  fireEvent.click(v.container.querySelector(".rr-text")!);
  await waitFor(() =>
    expect(
      get.mock.calls.some(
        ([path]) => path === "/runs/base/cases/old/ssd/interaction?step_id=q",
      ),
    ).toBe(true),
  );
  expect(screen.queryByRole("button", { name: "记录漏报" })).toBeNull();
});

it("跨用例检索后展示命中的完整图，Esc 收起分支", async () => {
  const other = { ...row, case_id: "D" };
  const get = vi.fn(async (url: string) => {
    if (url.endsWith("/ssd"))
      return Response.json({
        ...view,
        case_id: url.includes("/D/") ? "D" : "C",
      });
    if (url.endsWith("/trace"))
      return Response.json({
        stages: { 3: [] },
        absent: [],
        missing_decisions: [],
        evidence: {},
      });
    if (url.endsWith("/scenarios/s"))
      return Response.json({
        scenario: other,
        display: other,
        review: { note: "", status: "pending", revision: 0 },
      });
    return Response.json({
      items: url.includes("case_id=C") ? [] : [other],
      matched: 1,
    });
  });
  vi.stubGlobal("fetch", get);
  const v = render(
    <Scenarios
      ctx={{
        ...ctx,
        progress: {
          baseline: true,
          cases: [
            ...ctx.progress.cases,
            { case_id: "D", last_completed_step: 7 },
          ],
        },
      }}
      initial={{}}
      bases={[]}
      diff={false}
    />,
  );
  fireEvent.change(screen.getByPlaceholderText("全项目搜索异常或规则"), {
    target: { value: "权限" },
  });
  fireEvent.click(await screen.findByText(/D · 无操作权限/));
  await waitFor(() =>
    expect(v.container.querySelector(".rr-alt")).toBeTruthy(),
  );
  expect(get.mock.calls.some(([p]) => p === "/runs/new/cases/D/ssd")).toBe(
    true,
  );
  fireEvent.keyDown(window, { key: "Escape" });
  expect(v.container.querySelector(".rr-alt")).toBeNull();
  expect(v.container.querySelectorAll(".rr-event")).toHaveLength(2);
});

const productView = {
  ...view,
  interactions: [
    {
      ...view.interactions[0],
      step_label: "R1",
      text: "更新商品，提交 body.price",
      operations: [
        { operation: "U", target: "Product.name" },
        { operation: "U", target: "Product.price" },
      ],
      input_fields: ["body.price"],
      sr_event_ids: ["evt"],
    },
    { ...view.interactions[1], step_label: "R3", request_id: "q" },
  ],
};

it("按主实体合并短名，保留不同业务动作，返回沿用配对请求", () => {
  const [q, r] = productView.interactions;
  expect(messageTitle(productView, q)).toBe("更新商品");
  expect(messageTitle(productView, r)).toBe("返回更新结果");
  expect(
    messageTitle(productView, {
      ...q,
      operations: [
        ...q.operations!,
        { operation: "Bind", target: "Policy.id" },
      ],
    }),
  ).toBe("更新商品、绑定Policy");
  expect(messageTitle(view, { text: "POST /v1/items?key=a" })).toBe("发起请求");
  expect(messageTitle(view, { kind: "response" })).toBe("返回结果");
  expect(concise("提交很长的一段数据", 5)).toBe("提交很长…");
});

function renderDesk(records: Record<string, any>[]) {
  const get = vi.fn(async (path: string) => {
    if (path.endsWith("/ssd")) return Response.json(productView);
    if (path.includes("/ssd/interaction?"))
      return Response.json({
        request_fields: [{ path: "body.price", minimum: 0 }],
        sr_events: [{ id: "evt", kind: "database", text: "原子读写" }],
        decisions: [
          {
            decision_id: "d",
            status: "skipped",
            concern: "horizontal",
            explanation: "本步跳过",
          },
        ],
        locations: [],
      });
    if (path.endsWith("/trace"))
      return Response.json({
        stages: { 3: [] },
        absent: [],
        missing_decisions: [],
      });
    if (path.endsWith("/scenarios/s"))
      return Response.json({
        scenario: row,
        review: { status: "pending", revision: 0 },
      });
    return Response.json({ items: records, matched: records.length });
  });
  vi.stubGlobal("fetch", get);
  const v = render(
    <Scenarios ctx={ctx} initial={{}} bases={[]} diff={false} />,
  );
  return { ...v, get };
}

it("同一步多个挂载元素仅画一个数字，单条标记仅筛选，左侧再次点击关闭分支", async () => {
  const v = renderDesk([
    row,
    { ...row, scenario_id: "t", slot: "data", concern: "input" },
    { ...row, scenario_id: "u", mount_step_id: "r", slot: "receiver" },
  ]);
  const q = await screen.findByRole("button", { name: /R1 挂载异常 2 条/ });
  const r = screen.getByRole("button", { name: /R3 挂载异常 1 条/ });
  expect(v.container.querySelectorAll(".rr-count")).toHaveLength(2);
  expect(q.title).toContain("目标实体 · 商品");
  expect(q.title).toContain("输入异常");
  expect(v.container.querySelector(".rr-board")?.textContent).not.toContain(
    "body.price",
  );
  fireEvent.click(r);
  expect(v.container.querySelectorAll(".list button")).toHaveLength(1);
  expect(v.container.querySelector(".rr-alt")).toBeNull();
  expect(v.get.mock.calls.some(([p]) => p.endsWith("/scenarios/u"))).toBe(
    false,
  );
  fireEvent.click(r);
  expect(v.container.querySelectorAll(".list button")).toHaveLength(3);
  fireEvent.change(screen.getByLabelText("concern"), {
    target: { value: "vertical" },
  });
  expect(q.textContent).toBe("1/2");
  fireEvent.click(q);
  expect(v.container.querySelectorAll(".list button")).toHaveLength(1);
  const first = v.container.querySelector(".list button")!;
  fireEvent.click(first);
  await waitFor(() =>
    expect(v.container.querySelectorAll(".rr-alt")).toHaveLength(1),
  );
  fireEvent.click(first);
  expect(v.container.querySelector(".rr-alt")).toBeNull();
  expect(q.getAttribute("aria-pressed")).toBe("true");
});

it("交互点击才请求详情，原文和判定分层展示，无异常时仍可登记漏报", async () => {
  const v = renderDesk([]);
  const main = await screen.findByRole("button", { name: /R1 更新商品/ });
  expect(v.container.querySelector(".rr-count")).toBeNull();
  expect(v.get.mock.calls.some(([p]) => p.includes("/ssd/interaction"))).toBe(
    false,
  );
  fireEvent.click(main.querySelector(".rr-arrow")!);
  await screen.findByText("原子读写");
  expect(main.getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByText("更新商品，提交 body.price")).toBeTruthy();
  expect(screen.getByText("原子读写").closest("details")?.open).toBe(false);
  expect(screen.getByText("本步跳过").closest("details")?.open).toBe(false);
  fireEvent.click(screen.getByText(/03 启用与跳过判定/));
  expect(screen.getByRole("button", { name: "记录误跳过" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "记录漏报" })).toBeTruthy();
  expect(
    v.get.mock.calls.some(([p]) => p.endsWith("/ssd/interaction?step_id=q")),
  ).toBe(true);
  fireEvent.keyDown(window, { key: "Escape" });
  expect(v.container.querySelector(".rr-inspect")).toBeNull();
});

it("外部模型格式异常沿用后端的中性返回步骤，超时显示未收到", () => {
  const scenario = {
    ...row,
    template_id: "llm_data",
    step_id: "r",
    mount_step_id: "r",
    prefix: ["q", "r"],
    branch: { after_step_id: "r" },
    steps: [{ rr_step_id: "r", text: "收到外部模型返回的数据" }, ...row.steps],
  };
  const props = {
    view,
    groups: [],
    selected: "",
    onAnchor: vi.fn(),
    onStep: vi.fn(),
    filtered: new Set<string>(),
    reset: vi.fn(),
  };
  const v = render(<CaseSsd {...props} r={scenario} />);
  expect(v.container.querySelectorAll(".rr-title")[1].textContent).toContain(
    "收到外部模型返回的数据",
  );
  v.rerender(
    <CaseSsd
      {...props}
      r={{
        ...scenario,
        template_id: "timeout",
        prefix: ["q"],
        branch: { after_step_id: "q", replaces: "r" },
      }}
    />,
  );
  expect(v.container.querySelectorAll(".rr-title")[1].textContent).toContain(
    "未收到",
  );
});
