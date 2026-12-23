"""Run against a temporary copy of mini-mall with a real local API."""

import os
import socket
import time
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from threading import Thread

import uvicorn
from playwright.sync_api import expect, sync_playwright

from evaluation.cli import evaluate, prepare
from scene_completion.common.io import ROOT, read, write
from scene_completion.engine import run
from workbench.api import create_app


def check(root):
    for part in ("datasets/mini-mall/input", "datasets/mini-mall/baseline", "frontend/dist"):
        copytree(ROOT / part, root / part)
    dest = run(root / "datasets/mini-mall/input", root / "runs")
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
                    expect(p.locator("tbody tr")).to_have_count(5)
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
