"""Run against a temporary copy of mini-mall with a real local API."""

import os
import socket
import time
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from threading import Thread

import uvicorn
from playwright.sync_api import expect, sync_playwright

from evaluation.cli import evaluate, prepare
from observability.run import main as timed
from rr_revision.__main__ import main as revise
from scene_completion.common.io import ROOT, read, write
from workbench.api import create_app


def check(root):
    for part in ("datasets/mini-mall/input", "datasets/mini-mall/baseline", "frontend/dist"):
        copytree(ROOT / part, root / part)
    assert (
        timed(
            ["run", "--input", str(root / "datasets/mini-mall/input"), "--runs", str(root / "runs")],
            root,
        )
        == 0
    )
    dest = next((root / "runs").iterdir())
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(root), log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            with sync_playwright() as pl:
                browser = pl.chromium.launch(executable_path=os.getenv("CHROMIUM") or None)
                p = browser.new_page(viewport={"width": 1380, "height": 900})
                p.set_default_timeout(5000)
                errors = []
                p.on("pageerror", lambda e: errors.append(str(e)))
                p.goto("http://127.0.0.1:" + str(sock.getsockname()[1]))

                def click(text):
                    p.get_by_text(text, exact=True).first.click()

                try:
                    expect(p.locator(".matrix tbody tr")).to_have_count(5)
                    expect(p.locator(".timings")).to_contain_text("复用 0%")
                    p.screenshot(path="/tmp/scene-progress.png")
                    p.get_by_label("UC-003 适用判定").click()
                    click("标记误跳过")
                    p.get_by_label("期望异常描述").fill("排查误跳过")
                    click("保存漏报")
                    p.locator(".bare").filter(has_text="更新商品").click()
                    p.locator(".list button").filter(has_text="未保存就退出").click()
                    expect(p.locator(".alt")).to_contain_text("首步之前")
                    expect(p.locator(".msg")).to_have_count(0)
                    click("存疑")
                    p.get_by_label("问题归因").select_option("05_attach")
                    p.locator(".proof textarea").fill("更新备注")
                    p.get_by_text("已保存", exact=False).first.wait_for()
                    p.screenshot(path="/tmp/scene-review.png")
                    click("跨轮对比")
                    expect(p.locator(".list button")).to_have_count(33)
                    click("三方评审")
                    expect(p.locator(".empty")).to_contain_text("未评估")
                    # Only temporary fixtures, never a published customer assessment.
                    d = prepare(root, "mini-mall", dest.name, "smoke")
                    g = next(
                        v
                        for v in read(d / "frozen.json")["scenarios"]
                        if v["template_id"] == "request_invalid"
                    )
                    for ch in ("e", "gt"):
                        write(
                            d / (ch + ".jsonl"),
                            [
                                dict(
                                    id=ch,
                                    case_id=g["case_id"],
                                    step_id=g["step_id"],
                                    source_id=ch,
                                    test_id="T1",
                                    kind="input_validation",
                                    condition="参数错误" if ch == "e" else "价格越界",
                                    expected="拒绝",
                                    refs=["fixture#1"],
                                )
                            ],
                        )
                    write(
                        d / "completion.json",
                        dict(e_complete=True, gt_complete=True, alignment_complete=True),
                    )
                    evaluate(root, "mini-mall", "smoke", "score", "smoke-1")
                    expect(p.locator(".metric").last).to_contain_text("3.03%", timeout=12000)
                    click("G 与 GT 对应")
                    expect(p.locator(".evidence tbody tr")).to_have_count(1)
                    expect(p.locator(".evidence")).to_contain_text("原文已有")
                    p.reload()
                    p.get_by_text("问题 2", exact=False).first.click()
                    expect(p.get_by_role("dialog")).to_contain_text("更新备注")
                    src = root / "datasets/mini-mall/rr.md"
                    src.write_text(
                        "## UC-001 创建商品\n### 主成功场景\nR1. 创建商品。\n### 已有异常分支\n- 用户无权创建。\n"
                    )
                    sample = next(
                        x
                        for x in read(d / "frozen.json")["scenarios"]
                        if x["template_id"] == "unsaved_exit"
                    )
                    anchors = d / "anchors.json"
                    write(
                        anchors,
                        dict(
                            files={"rr.md": sha256(src.read_bytes()).hexdigest()},
                            cases={"UC-001": dict(file="rr.md", heading="UC-001 创建商品")},
                            suggestions={
                                sample["scenario_id"]: dict(
                                    step="R1 提交前", suggested_text="R1 提交前，未保存就退出。"
                                )
                            },
                        ),
                    )
                    assert (
                        revise(
                            [
                                "prepare",
                                "--root",
                                str(root),
                                "--project",
                                "mini-mall",
                                "--run",
                                dest.name,
                                "--eval-id",
                                "smoke-1",
                                "--anchors",
                                str(anchors),
                            ]
                        )
                        == 0
                    )
                    p.keyboard.press("Escape")
                    click("原文修订")
                    edit = p.get_by_label("审定文案")
                    expect(edit).to_have_value("R1 提交前，未保存就退出。")
                    edit.fill("R1 提交前，商家离开时提示未保存。")
                    click("接受")
                    expect(p.locator(".rr-editor b")).to_have_text("已接受")
                    p.screenshot(path="/tmp/scene-rr.png")
                    click("仅已接受")
                    expect(p.locator(".rr-prose")).to_contain_text("商家离开时提示未保存")
                    click("下载本版文档")
                    with p.expect_download() as dl:
                        p.get_by_text("采纳稿 · rr.md", exact=True).click()
                    assert "- R1 提交前，商家离开时提示未保存。" in dl.value.path().read_text()
                    click("恢复待定")
                    expect(p.locator(".rr-editor b")).to_have_text("待决定")
                    click("拒绝")
                    expect(p.locator(".rr-editor b")).to_have_text("已拒绝")
                    assert not errors, errors
                    print("浏览器验收通过")
                except Exception:
                    print(p.locator("body").inner_text()[:500], errors)
                    raise
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    with TemporaryDirectory() as d:
        check(Path(d))
