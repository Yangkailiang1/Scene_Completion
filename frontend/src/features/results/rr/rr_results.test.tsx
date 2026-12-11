import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { RrResultsView, type RrCase } from "./RrResultsView";

afterEach(cleanup);
function fixture(id: string, name: string): RrCase {
  return {
    case: { id, name },
    interactions: [
      {
        id: id + "-REQ",
        sender: "商家",
        receiver: "系统",
        route: "GET /products",
        source_refs: [],
      },
      {
        id: id + "-NEXT",
        sender: "商家",
        receiver: "系统",
        route: "POST /products",
        source_refs: [],
      },
    ],
    concerns: [
      {
        id: id + "-C",
        interaction_id: id + "-REQ",
        category: "输入校验",
        record_ids: [id + "-G"],
      },
    ],
    records: {
      G: [
        {
          id: id + "-G",
          channel: "G",
          interaction_id: id + "-REQ",
          cause: {
            category: "输入校验",
            field: "query.page",
            rule: "minimum",
            spec: 1,
          },
          trigger: name + "页码小于1",
          expected_result: null,
          source_refs: [
            {
              source_id: "RR.md",
              line_start: 10,
              line_end: 10,
              quote: "page >= 1",
            },
          ],
        },
      ],
      E: [],
      GT: [],
    },
    scenarios: [],
    pending: [
      { record_id: id + "-G", channel: "G", reason: "来源未明确完整处理路径" },
    ],
    comparison: [],
    excluded_tests: [],
  };
}
test("case and interaction navigation keeps concern bindings scoped", () => {
  render(
    <RrResultsView
      index={{ cases: [fixture("UC1", "查询"), fixture("UC2", "创建")] }}
    />,
  );
  fireEvent.click(
    within(screen.getByLabelText("RR 用例列表")).getByRole("button", {
      name: /UC2/,
    }),
  );
  expect(screen.getByRole("heading", { name: "UC2 · 创建" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /UC2-NEXT/ }));
  expect(screen.queryByText(/交互 UC2-REQ →/)).toBeNull();
  expect(screen.getByText("该交互暂无已识别异常关注点。")).toBeTruthy();
});
test("unresolved generated causes expose their rule and original evidence", () => {
  render(<RrResultsView index={{ cases: [fixture("UC1", "查询")] }} />);
  fireEvent.click(screen.getByText(/已识别原因、处理路径待定/));
  const summary = screen.getByText("查询页码小于1", { selector: "summary" });
  fireEvent.click(summary);
  const reason = within(summary.parentElement!);
  expect(screen.getByText("来源未明确完整处理路径")).toBeTruthy();
  expect(reason.getByText("page >= 1")).toBeTruthy();
  expect(reason.getByText(/判定规则 · 最小值/)).toBeTruthy();
});
