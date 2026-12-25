import { afterEach, it, expect, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { Scenarios } from "../Scenarios";
import { anchors, keyFor, roleNote } from "./model";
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
