import { afterEach, it, expect, vi } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { CaseSsd } from "./ssd/CaseSsd";
import { Scenarios } from "./Scenarios";
import { Review } from "./Issues";
import { Evaluation } from "./Evaluation";
const ctx = {
  root: "/projects/p/runs/a",
  progress: { cases: [] },
  pin: vi.fn(),
  open: vi.fn(),
  refresh: vi.fn(),
  version: 0,
};
function SSD({ row, interactions }: { row: any; interactions: any[] }) {
  const r = {
    ...row,
    trigger: { condition: row.reason },
    steps: [
      {
        kind: "handling",
        sender: { id: "商城", name: "商城" },
        receiver: { id: "商家", name: "商家" },
        text: row.response,
      },
    ],
  };
  return (
    <CaseSsd
      view={{ interactions }}
      r={r}
      groups={[]}
      selected=""
      onAnchor={() => {}}
      onStep={() => {}}
      filtered={new Set()}
      reset={() => {}}
    />
  );
}
const interactions = [
  {
    sender: "商家",
    receiver: "商城",
    step_id: "R",
    operations: [{ operation: "U", target: "商品" }],
  },
  {
    sender: "商城",
    receiver: "商家",
    step_id: "S",
    operations: [],
    kind: "response",
  },
];
const row = {
  reason: "退出",
  slot: "receiver",
  response: "确认离开",
  branch: { position: "before", after_step_id: null },
  mount_step_id: "S",
  scenario_id: "g",
  step_id: "R",
  prefix: [],
  review: { status: "pending", revision: 0, note: "" },
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("未提交时只展示异常分支，正常步骤仅作对照", () => {
  const v = render(<SSD row={row} interactions={interactions} />);
  expect(v.container.querySelectorAll(".rr-event")).toHaveLength(2);
  expect(v.container.querySelectorAll(".rr-dim")).toHaveLength(2);
});
it("替换原返回且保留已执行请求", () => {
  const v = render(
    <SSD
      row={{
        ...row,
        prefix: ["R"],
        branch: { position: "after", after_step_id: "R", replaces: "S" },
      }}
      interactions={interactions}
    />,
  );
  expect(v.container.querySelectorAll(".rr-dim")).toHaveLength(1);
  expect(v.container.textContent).toContain("已替代");
});
it("冲突后保留草稿", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ message: "版本冲突" }, { status: 409 })),
  );
  render(<Review row={row} ctx={ctx} />);
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "保留此备注" },
  });
  fireEvent.click(screen.getByText("存疑"));
  await screen.findByText("版本冲突");
  expect(screen.getByDisplayValue("保留此备注")).toBeTruthy();
});
it("对比先返回，列表延迟加载也不使用无核验信息的旧行", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (p: string) =>
      p.includes("/diff")
        ? Response.json({
            items: [{ kind: "added", scenario_id: "g", before: null }],
            summary: { added: 1 },
          })
        : new Promise(() => {}),
    ),
  );
  render(
    <Scenarios ctx={ctx} bases={[{ ref: "baseline" }]} diff initial={{}} />,
  );
  await screen.findByText("新增 1");
  expect(screen.getByText("当前范围没有场景")).toBeTruthy();
});
it("三方展示只含两项场景指标", async () => {
  const m = { numerator: 1, denominator: 2, value: 50 };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (p: string) =>
      Response.json(
        p.endsWith("evaluations")
          ? [{ eval_id: "trial" }]
          : {
              metrics: {
                generation_validity: m,
                missing_exception_miss_rate: m,
              },
              items: [],
              pending: [],
            },
      ),
    ),
  );
  render(<Evaluation ctx={ctx} />);
  await screen.findByText(/漏报率/);
  expect(screen.getAllByText("50.00%")).toHaveLength(2);
  expect(screen.queryByText("关注点层")).toBeNull();
});

it.each([
  ["confirm_action", "二次确认"],
  ["return_empty", "返回空列表"],
])("SSD 显示动作 %s 的中文名称", (action, label) => {
  const v = render(
    <SSD row={{ ...row, action }} interactions={interactions} />,
  );
  expect(v.container.querySelector(".rr-alt small")?.textContent).toBe(label);
});
it("外部服务不可用与指标未评估分别显示", async () => {
  const { options } = await import("./common");
  vi.stubGlobal(
    "fetch",
    vi.fn(async (p: string) =>
      Response.json(
        p.endsWith("evaluations")
          ? [{ eval_id: "sample" }]
          : {
              metrics: {
                generation_validity: {
                  status: "unavailable",
                  value: null,
                  numerator: 0,
                  denominator: 0,
                },
              },
              items: [],
              pending: [],
            },
      ),
    ),
  );
  render(
    <>
      <select>{options(["unavailable"])}</select>
      <Evaluation ctx={ctx} />
    </>,
  );
  expect((await screen.findByText("未评估")).tagName).toBe("B");
  expect(screen.getByRole("option", { name: "外部服务不可用" })).toBeTruthy();
});
