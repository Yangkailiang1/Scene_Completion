import { describe, expect, it } from "vitest";
import { makeRows, relatedRows } from "./rrRecords";

describe("RR v2 upstream records", () => {
  it("separates actors, effects and prerequisites, and traces a single cause", () => {
    const records = [
      ["fact", "F1", ["step:S1", "pre:S1"]],
      ["fact", "F2", ["step:S1", "change:S1"]],
      ["anchor", "A1", ["fact:F1", "fact:F2"]],
      ["concern", "C1", ["anchor:A1", "fact:F1", "fact:F2"]],
      ["cause", "T1", ["concern:C1", "fact:F1"]],
      ["cause", "T2", ["concern:C1", "fact:F2"]],
    ].map(([record_type, record_id, input_refs]) => ({
      record_id,
      record_type,
      input_refs,
    }));
    const rows = makeRows({
      project: {
        participants: [
          { id: "U", kind: "external_actor" },
          { id: "SYS", kind: "system" },
          { id: "DB", kind: "internal_component" },
        ],
      },
      case: {
        steps: [
          { id: "S1", kind: "interaction", sender: "U", receiver: "SYS" },
        ],
        effects: [{ id: "S1", step_id: "S1", description: "写入" }],
        preconditions: [{ id: "S1", step_id: "S1", subject: "状态" }],
      },
      trace: { records },
      facts: { facts: [{ id: "F1" }, { id: "F2" }] },
      anchors: { anchors: [{ id: "A1" }] },
      concerns: { concerns: [{ id: "C1" }] },
      causes: { causes: [{ id: "T1" }, { id: "T2" }] },
    });
    expect(rows.filter((r) => r.kind === "actor").map((r) => r.id)).toEqual([
      "U",
    ]);
    const related = relatedRows(
      rows,
      rows.find((r) => r.key === "cause:T1")!,
    ).map((r) => r.key);
    expect(related).toContain("pre:S1");
    expect(related).not.toContain("change:S1");
    expect(related).not.toContain("fact:F2");
    expect(rows.find((r) => r.key === "change:S1")?.raw.description).toBe(
      "写入",
    );
  });
});
