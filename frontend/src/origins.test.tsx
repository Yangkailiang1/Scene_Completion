import { it, expect, afterEach } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";
import { Origins, IsolationGaps } from "./Origins";
afterEach(cleanup);
it("显示非阻塞缺口及操作目标", () => {
  const { rerender } = render(<IsolationGaps />);
  expect(screen.queryByText(/水平越权缺少/)).toBeNull();
  rerender(
    <IsolationGaps
      rows={[
        {
          decision_id: "d",
          case_id: "UC-03",
          step_id: "R1",
          operation: "U",
          targets: ["Product"],
        },
      ]}
    />,
  );
  fireEvent.click(screen.getByText(/水平越权缺少/));
  expect(screen.getByText("U × Product")).toBeTruthy();
  expect(screen.getByText(/不阻塞/)).toBeTruthy();
});
it("原文行、表格位置和已评审异常独立于候选输入", () => {
  const trace = {
    evidence: { a: { value: 1 }, b: { value: 2 } },
    origins: {
      archived: true,
      errors: [],
      direct: ["a"],
      locations: [
        {
          ref: "a",
          path: "source/rr.md",
          line_start: 10,
          line_end: 12,
          text: "名称不得重复",
        },
        {
          ref: "b",
          path: "source/表.xlsx",
          sheet: "商户",
          cell_range: "A1:B2",
          text: "编辑",
        },
      ],
      existing: {
        eval_id: "v1",
        members: [
          {
            id: "e",
            condition: "重名",
            expected: "提示重复",
            refs: ["rr.md#L81"],
          },
        ],
      },
    },
  };
  render(
    <Origins trace={trace} row={{ step_id: "R1", mount_step_id: "R2" }} />,
  );
  fireEvent.click(screen.getByText("L10–12"));
  expect(screen.getByText("名称不得重复").tagName).toBe("MARK");
  expect(screen.getByText("商户!A1:B2")).toBeTruthy();
  expect(screen.getByText("rr.md#L81")).toBeTruthy();
  expect(screen.getByText("其他候选资料 · 1")).toBeTruthy();
});
