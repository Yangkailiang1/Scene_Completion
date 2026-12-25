import { afterEach, it, expect, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { Editor, Files } from "./Revisions";
import { TimeDetail, clock, duration } from "./Timing";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const item = {
  state: "proposed",
  status: "pending",
  suggested_text: "原建议",
  suggestion_digest: "abc",
  suggestion_id: "g",
  revision: 3,
  history: [],
  scenario: { reason: "条件", response: "提示" },
  review: { status: "passed" },
  note: "",
};
it("接受提交审定文字和原建议摘要，保留 G", async () => {
  const saved = vi.fn();
  const call = vi.fn(async (_: string, options: RequestInit) =>
    Response.json({ decision: JSON.parse(String(options.body)) }),
  );
  vi.stubGlobal("fetch", call);
  render(<Editor path="/r" locked={false} saved={saved} item={item} />);
  const box = screen.getByLabelText("审定文案");
  fireEvent.change(box, { target: { value: "修订" } });
  fireEvent.click(screen.getByText("恢复原建议"));
  expect((box as HTMLTextAreaElement).value).toBe("原建议");
  fireEvent.change(box, { target: { value: "最终文字" } });
  fireEvent.click(screen.getByText("接受"));
  await waitFor(() => expect(saved).toHaveBeenCalled());
  expect(JSON.parse(String(call.mock.calls[0][1].body))).toMatchObject({
    edited_text: "最终文字",
    status: "accepted",
    suggestion_digest: "abc",
    revision: 3,
  });
  expect(item.suggested_text).toBe("原建议");
});
it("拒绝过期提交时保留修改内容", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json({ message: "修订版本冲突" }, { status: 409 }),
  );
  render(<Editor path="/r" locked={false} saved={vi.fn()} item={item} />);
  fireEvent.change(screen.getByLabelText("审定文案"), {
    target: { value: "保留" },
  });
  fireEvent.click(screen.getByText("接受"));
  await screen.findByText("修订版本冲突");
  expect(screen.getByDisplayValue("保留")).toBeTruthy();
});
it("耗时区分未采集、中断与历史实跑", () => {
  expect(duration(3800000)).toBe("3.80 ms");
  expect(clock()).toBe("未采集");
  expect(clock({ state: "interrupted" })).toBe("计时中断");
  render(
    <TimeDetail
      row={{
        state: "reused",
        reused_from: "b",
        original: { elapsed_ns: 3000000, run_id: "a" },
      }}
    />,
  );
  expect(screen.getByText(/不计入本轮/)).toBeTruthy();
});

it("下载链接使用磁盘短名，页面仍显示原文路径并兼容旧文档", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json({
      release: "abcd",
      sha256: { "accepted/def123.md": "x", "review/source/0.md": "y" },
      source_paths: { "def123.md": "source/深层目录/原文.md" },
    }),
  );
  render(<Files path="/r" info={{ counts: {} }} />);
  const link = await screen.findByText("采纳稿 · source/深层目录/原文.md");
  expect(link.getAttribute("href")).toBe(
    "/r/exports?release=abcd&file=accepted%2Fdef123.md",
  );
  expect(screen.getByText("审阅稿 · source/0.md")).toBeTruthy();
});
