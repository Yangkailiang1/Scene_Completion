import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { rrStepNumbers, makeRows } from "./rrRecords";
import { RrPipelineInspector } from "./RrPipelineInspector";

vi.mock("./api", () => ({
  getRrSingleCase: vi.fn(async () => ({
    version: "rr-single-v1",
    case_id: "UC-ORDER-PAY",
    trace: {
      records: [
        {
          record_type: "step",
          record_id: "S1",
          method: "input",
          input_refs: [],
        },
        {
          record_type: "fact",
          record_id: "F01",
          method: "rule",
          input_refs: ["step:S1"],
        },
        {
          record_type: "path",
          record_id: "P01",
          method: "mixed",
          input_refs: ["cause:T01"],
        },
      ],
    },
    run_meta: {
      mode: "ecnu-max",
      requested_model: "ecnu-max",
      response_models: ["deepseek-flash"],
      model_calls: 3,
      prompt_tokens: 1000,
      completion_tokens: 500,
      total_tokens: 1500,
      calls: [],
    },
    extraction_meta: {
      extraction_mode: "ecnu-max-validated",
      validation: { valid: true },
      notes: ["校验通过"],
    },
    project: {
      project_id: "FOOD-DELIVERY",
      participants: [
        {
          id: "TakeawaySystem",
          name: "外卖点餐系统",
          kind: "system",
          source_ids: ["P1"],
        },
        {
          id: "Customer",
          name: "顾客",
          kind: "external_actor",
          source_ids: ["P2"],
        },
      ],
    },
    case: {
      case_id: "UC-ORDER-PAY",
      name: "购物车提交订单并支付",
      controls: [
        {
          id: "LOOP-LOCK-STOCK",
          kind: "loop",
          step_ids: ["S3"],
          item_dependency: "sequential",
          atomic: true,
          description: "逐项锁库存",
        },
      ],
      steps: [
        {
          id: "S1",
          kind: "interaction",
          sender: "Customer",
          receiver: "TakeawaySystem",
          operation: "提交购物车订单",
          direction: "request",
          interaction_mode: "management",
          data: [
            {
              id: "addressId",
              name: "收货地址",
              required: true,
              constraints: [],
            },
          ],
        },
      ],
      operation_effects: [
        {
          step_id: "S1",
          operation: "更新订单PAID",
          preconditions: [],
          effects: [
            {
              order: 4,
              target: "t_order",
              description: "更新为PAID",
              scope: "local",
              reversible: false,
            },
          ],
        },
      ],
      state_machines: [
        {
          entity: "Coupon",
          states: ["UNUSED", "USED"],
          transitions: [
            { from: "UNUSED", action: "核销", to: "USED", step_id: "S4" },
          ],
        },
      ],
      decision_tables: [],
    },
    existing: {
      exceptions: [
        {
          id: "E1",
          step_id: "S2",
          condition: "地址为空",
          expected: "返回修改",
        },
      ],
    },
    facts: {
      facts: [
        {
          id: "F01",
          step_id: "S2",
          request_id: "S1",
          kind: "input",
          subject: "地址",
          predicate: "必填",
          origin: "explicit",
          method: "rule",
          source_ids: ["D1"],
        },
      ],
    },
    anchors: {
      anchors: [
        {
          id: "A01",
          mode: "derived_return",
          step_id: "S2_ERR",
          phase_step_id: "S2",
          request_id: "S1",
          sender: "TakeawaySystem",
          receiver: "Customer",
          operation: "返回异常",
          fact_ids: ["F01"],
        },
      ],
    },
    concerns: {
      concerns: [
        {
          id: "C01",
          anchor_id: "A01",
          phase_step_id: "S2",
          key: "data.syntax.required",
          label: "必填完整性",
          fact_ids: ["F01"],
        },
      ],
      audit_matrix: [
        {
          family: "A1 请求方身份",
          status: "activated",
          concern_keys: ["actor.identity.authentication"],
          reason: "未声明权限",
        },
      ],
    },
    causes: {
      causes: [
        {
          id: "T01",
          concern_id: "C01",
          anchor_id: "A01",
          phase_step_id: "S2",
          concern_key: "data.syntax.required",
          condition: "地址为空",
          origin: "explicit",
          fact_ids: ["F01"],
        },
      ],
    },
    paths: {
      paths: [
        {
          id: "P01",
          cause_id: "T01",
          failure_impact_level: "external_irreversible",
          committed_effects_before_failure: [
            {
              step_id: "S5",
              scope: "external",
              reversible: false,
              description: "微信扣款成功",
            },
          ],
          response: { value: "切勿重复支付" },
          flow: { value: "转异步对账" },
          state: { value: "PAYMENT_SYNC_PENDING" },
          recovery: { value: "对账补偿" },
          derivation_method: "ecnu-max",
        },
      ],
    },
    generated: {
      scenarios: [
        {
          id: "G01",
          anchor_id: "A01",
          phase_step_id: "S2",
          level: "L2",
          failure_impact_level: "external_irreversible",
          title: "外部扣款成功后本地更新失败",
          concern_ids: ["C01"],
          cause_ids: ["T01"],
          expected: "禁止重复扣款",
        },
      ],
      snapshot: { project_sha256: "abc123" },
    },
    diff: {
      summary: {
        total_g_scenarios: 1,
        total_g_causes: 1,
        covered: 1,
        new_candidate: 0,
        matched_existing_e: 1,
        total_existing_e: 1,
      },
      items: [
        {
          scenario_id: "G01",
          cause_id: "T01",
          status: "covered",
          exception_ids: ["E1"],
          method: "rule",
          reason: "对齐",
        },
      ],
    },
  })),
}));

describe("RrPipelineInspector", () => {
  it("renders all stages 00->07 and toggles raw JSON view", async () => {
    const user = userEvent.setup();
    render(
      <RrPipelineInspector
        project="proj-1"
        index={{
          cases: [{ case_id: "UC-ORDER-PAY", name: "购物车提交订单并支付" }],
        }}
      />,
    );

    await waitFor(() =>
      expect(screen.getByText(/LOOP-LOCK-STOCK/)).toBeTruthy(),
    );

    await user.click(screen.getByRole("button", { name: /F01.*必填/ }));
    expect(
      document
        .querySelector("[data-record='fact:F01']")
        ?.getAttribute("aria-current"),
    ).toBe("true");
    await user.click(screen.getByRole("button", { name: /00.*输入契约/ }));
    await user.click(screen.getByRole("button", { name: /更新订单PAID/ }));
    await user.click(screen.getByRole("button", { name: "JSON" }));
    const raw = () =>
      JSON.parse(document.querySelector(".rr-inspect-body pre")!.textContent!);
    expect(raw().effects[0].description).toBe("更新为PAID");
    await user.click(screen.getByText("完整阶段"));
    expect(raw().case.steps[0].operation).toBe("提交购物车订单");
    expect(raw().existing).toBeUndefined();
    await user.click(screen.getByText("推导过程"));
    await user.click(screen.getByRole("button", { name: /05.*后续处理/ }));
    expect(
      screen.getAllByText(/外部操作已完成且不可逆/).length,
    ).toBeGreaterThan(0);
    expect(screen.getByText(/微信扣款成功/, { selector: "p" })).toBeTruthy();
    expect(screen.getAllByText("规则 + LLM")).toHaveLength(2);
    await user.click(screen.getByText("模型参与依据与采用结果"));
    expect(screen.getByText("可追溯的输入依据")).toBeTruthy();
    expect(screen.getByText("经校验后采用的结构化结果")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: /07 原文对照/ }));
    expect(screen.getByRole("button", { name: /已覆盖/ })).toBeTruthy();
  });
});

it("numbers missing replies per original request and keeps internal components out of Actor", () => {
  const steps = [
    ["S1", "main_flow", null],
    ["V", "derived_return", "S1"],
    ["L", "derived_return", "S1"],
    ["S5", "main_flow", null],
    ["T", "expected_return", "S5"],
    ["S6", "main_flow", "S5"],
    ["F", "derived_return", "S1"],
    ["S8", "main_flow", "S1"],
  ].map(([id, rr_anchor_mode, parent_id], i) => ({
    id,
    order: i + 1,
    rr_anchor_mode,
    parent_id,
  }));
  expect([...rrStepNumbers(steps).values()]).toEqual([
    "1",
    "1.a",
    "1.b",
    "2",
    "2.a",
    "3",
    "1.c",
    "4",
  ]);
  expect(rrStepNumbers([{ id: "normal", order: 1 }]).size).toBe(0);
  const participants = [
    "system",
    "external_actor",
    "internal_component",
    "external_service",
  ].map((kind) => ({ id: kind, kind, name: kind }));
  expect(makeRows({ project: { participants } }).map((r) => r.id)).toEqual([
    "external_actor",
    "external_service",
  ]);
});
