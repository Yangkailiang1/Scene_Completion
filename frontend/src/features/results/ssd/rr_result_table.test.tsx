import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { SsdAlignmentTable } from "./SsdAlignmentTable";
import type { Observation } from "./types";

afterEach(cleanup);
test("standard three-party table exposes each RR trigger with its own original source", () => {
  const onSources = vi.fn();
  const scene: Observation = {
    id: "GT-input",
    step_id: "RR-REQ",
    target: "data",
    key: "rr.input_data",
    label: "输入数据异常",
    condition: "输入校验失败",
    analysis: "页码错误、分页大小错误",
    expected: "返回400；不执行查询",
    status: "active",
    concern_ids: ["GT-input-concern"],
    source_refs: [],
    rr_records: [
      {
        id: "test-page",
        trigger: "page=0",
        expected_result: "返回400；不执行查询",
        source_refs: [
          {
            source_id: "tests.json",
            line_start: 12,
            line_end: 15,
            quote: "page=0",
          },
        ],
        comparison: {
          E: { status: "同处理路径，缺该触发原因" },
          G: { status: "原因命中，处理路径待定" },
        },
      },
      {
        id: "test-size",
        trigger: "pageSize=101",
        expected_result: "返回400；不执行查询",
        source_refs: [
          {
            source_id: "tests.json",
            line_start: 20,
            line_end: 23,
            quote: "pageSize=101",
          },
        ],
      },
    ],
  };
  render(
    <SsdAlignmentTable
      rows={[
        {
          id: "input",
          key: scene.key,
          target: "data",
          status: "single",
          cells: { E: [], G: [], GT: [scene] },
        },
      ]}
      bundle={{
        registry: {
          definitions: { "rr.input_data": { label: "输入数据异常" } },
        },
      }}
      layer="scenarios"
      readonly
      selected={{ E: [], G: [], GT: [] }}
      onSelect={vi.fn()}
      onNew={vi.fn()}
      onMerge={vi.fn()}
      onEdit={vi.fn()}
      onSplit={vi.fn()}
      onRemove={vi.fn()}
      onSources={onSources}
      onMatch={vi.fn()}
      onScenarios={vi.fn()}
    />,
  );
  expect(
    screen.getByText("交互级关注点 › RR 系统级 › 输入数据异常"),
  ).toBeTruthy();
  fireEvent.click(screen.getByText("触发原因与测试断言（2）"));
  expect(screen.getByText("page=0")).toBeTruthy();
  expect(screen.getByText(/同处理路径，缺该触发原因/)).toBeTruthy();
  fireEvent.click(screen.getAllByText("查看此原因的原始出处")[1]);
  expect(onSources.mock.calls[0][0].source_refs).toEqual([
    {
      document_id: "tests.json",
      start_line: 20,
      end_line: 23,
      quote: "pageSize=101",
      kind: "origin",
    },
  ]);
});

test("G-only view hides comparison columns and keeps generated candidates visible", () => {
  const record: Observation = {
    id: "G-page",
    step_id: "REQ",
    target: "data",
    key: "rr.input_data",
    label: "输入数据异常",
    condition: "query.page < 1",
    status: "active",
    expected: "",
    source_refs: [],
    concern_ids: ["G-input"],
    handling_status: "unspecified",
  };
  render(
    <SsdAlignmentTable
      rows={[
        {
          id: "page",
          key: record.key,
          target: "data",
          status: "single",
          cells: { E: [], G: [record], GT: [] },
        },
      ]}
      bundle={{
        registry: {
          definitions: { "rr.input_data": { label: "输入数据异常" } },
        },
      }}
      layer="scenarios"
      readonly
      generatedOnly
      selected={{ E: [], G: [], GT: [] }}
      onSelect={vi.fn()}
      onNew={vi.fn()}
      onMerge={vi.fn()}
      onEdit={vi.fn()}
      onSplit={vi.fn()}
      onRemove={vi.fn()}
      onSources={vi.fn()}
      onMatch={vi.fn()}
      onScenarios={vi.fn()}
    />,
  );
  expect(screen.queryByText("需求文档已有")).toBeNull();
  expect(screen.queryByText("独立测试")).toBeNull();
  expect(screen.getAllByText("query.page < 1").length).toBeGreaterThan(0);
  expect(screen.getByText("候选场景 · 处理待补充")).toBeTruthy();
  expect(screen.queryByText(/GT不覆盖/)).toBeNull();
});

test("G merged scene shows shared treatment and retains each cause", () => {
  const record: Observation = {
    id: "G-shared",
    step_id: "REQ",
    target: "data",
    key: "rr.input_data",
    label: "输入数据异常",
    condition: "校验失败",
    status: "active",
    source_refs: [],
    expected: "提示校验失败；不执行本次业务操作；返回输入步骤",
    concern_ids: ["G-range", "G-field"],
    handling_status: "method_policy",
    rr_concern_labels: ["数据范围", "字段约束"],
    rr_records: ["page < 1", "名称重复"].map((trigger, index) => ({
      id: String(index),
      trigger,
      concern_label: index === 0 ? "数据范围" : "字段约束",
      expected_result: "返回输入步骤",
      source_refs: [],
    })),
  };
  render(
    <SsdAlignmentTable
      rows={[
        {
          id: "shared",
          key: record.key,
          target: "data",
          status: "single",
          cells: { E: [], G: [record], GT: [] },
        },
      ]}
      bundle={{
        registry: {
          definitions: { "rr.input_data": { label: "输入数据异常" } },
        },
      }}
      layer="scenarios"
      readonly
      generatedOnly
      selected={{ E: [], G: [], GT: [] }}
      onSelect={vi.fn()}
      onNew={vi.fn()}
      onMerge={vi.fn()}
      onEdit={vi.fn()}
      onSplit={vi.fn()}
      onRemove={vi.fn()}
      onSources={vi.fn()}
      onMatch={vi.fn()}
      onScenarios={vi.fn()}
    />,
  );
  expect(screen.getByText("已归并 · 2 个原因")).toBeTruthy();
  expect(
    screen.getByText("处理依据 · RR 异常处理策略（方法生成建议）"),
  ).toBeTruthy();
  expect(screen.getByText("关联关注点 · 数据范围、字段约束")).toBeTruthy();
  fireEvent.click(screen.getByText("触发原因与规则依据（2）"));
  expect(screen.getByText("page < 1")).toBeTruthy();
  expect(screen.getByText("名称重复")).toBeTruthy();
  expect(screen.getByText("关注点 · 字段约束")).toBeTruthy();
  expect(screen.getByText("关注点 · 数据范围")).toBeTruthy();
});
