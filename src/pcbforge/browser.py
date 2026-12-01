"""【实验性，默认关闭】用你自己登录的浏览器操作豆包网页版生图。

先读风险（2026-11 核对）：
  * 豆包用户协议（2026-09-17 版）5.1.1 禁止未经授权的插件/外挂/第三方工具，9.4 禁止爬虫——
    自动操作网页可能被认定违约，账号风险由你自己承担；
  * 下载的图右下角有「豆包AI生成」可见水印 + 元数据隐式标识；本工具不做任何去除；
  * 页面结构随时会改，选择器失效时本模块会退回"你手动点，我只负责等图和取图"。
推荐顺序：官方 API（pcbforge gen）> 人工中转（pcbforge handoff）> 本模块。

依赖：pip install "pcbforge[browser]" && playwright install chromium
"""
from __future__ import annotations

import base64
import json
import time
from pathlib import Path

DOUBAO_URL = "https://www.doubao.com/chat/"
PROFILE_DIR = Path.home() / ".pcbforge" / "doubao-profile"
ACK_FLAG = "--i-understand-doubao-tos-risk"

_FIND_INPUT = ["textarea", "div[contenteditable='true']", "[data-testid*='input'] textarea"]
_COLLECT_IMGS = """() => Array.from(document.images)
  .filter(i => i.naturalWidth >= 512 && i.naturalHeight >= 512)
  .map(i => i.currentSrc || i.src)"""
_FETCH_B64 = """async (u) => { const r = await fetch(u); const b = await r.blob();
  return await new Promise(res => { const fr = new FileReader(); fr.onload = () => res(fr.result); fr.readAsDataURL(b); }); }"""


def run(src: str | Path, prompt: str, outdir: str | Path, acknowledged: bool = False,
        timeout_s: int = 300, headless: bool = False) -> dict:
    if not acknowledged:
        raise PermissionError(f"实验模式需要显式确认风险：加上 {ACK_FLAG}（见模块说明）")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:  # pragma: no cover
        raise RuntimeError('需要 playwright：pip install "pcbforge[browser]" && playwright install chromium') from e
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    log = {"mode": "browser-experimental", "url": DOUBAO_URL, "steps": []}

    def step(msg):
        log["steps"].append({"t": round(time.time(), 1), "msg": msg})
        print("[browser]", msg)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(PROFILE_DIR), headless=headless, accept_downloads=True)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(DOUBAO_URL)
        step("已打开豆包。若未登录，请在弹出的浏览器里手动登录（只需一次，登录态保存在本机）。")
        box = None
        t0 = time.time()
        while time.time() - t0 < timeout_s and box is None:
            for sel in _FIND_INPUT:
                loc = page.locator(sel)
                if loc.count() and loc.first.is_visible():
                    box = loc.first
                    break
            if box is None:
                time.sleep(2)
        before = set(page.evaluate(_COLLECT_IMGS))
        auto_ok = False
        if box is not None:
            try:
                fi = page.locator("input[type=file]")
                if fi.count():
                    fi.first.set_input_files(str(src))
                    step("已上传参考图")
                    time.sleep(3)
                box.click()
                box.fill(prompt) if box.evaluate("e => e.tagName") == "TEXTAREA" else page.keyboard.insert_text(prompt)
                page.keyboard.press("Enter")
                step("已提交提示词，等待出图…")
                auto_ok = True
            except Exception as e:  # 选择器失效 → 人工
                step(f"自动填写失败（{type(e).__name__}），请在浏览器里手动：上传 art、粘贴提示词、发送")
        else:
            step("没找到输入框（页面改版或未登录）。请在浏览器里手动上传、粘贴提示词、发送")
        (outdir / "prompt.txt").write_text(prompt, encoding="utf-8")
        got = None
        t0 = time.time()
        stable = {}
        while time.time() - t0 < timeout_s:
            now = [u for u in page.evaluate(_COLLECT_IMGS) if u not in before]
            for u in now:
                stable[u] = stable.get(u, 0) + 1
            ready = [u for u, k in stable.items() if k >= 3]
            if ready:
                got = ready[-1]
                break
            time.sleep(2)
        if not got:
            ctx.close()
            log["result"] = "timeout"
            (outdir / "browser_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
            raise TimeoutError("等不到新图。可改用 handoff：手动下载后放成 raw.png 再 intake")
        data = page.evaluate(_FETCH_B64, got)
        raw = base64.b64decode(data.split(",", 1)[1])
        dst = outdir / "raw.png"
        from io import BytesIO
        from PIL import Image
        Image.open(BytesIO(raw)).save(dst)
        step(f"已取回 {dst}（注意：网页图通常带水印，且可能不是原始分辨率）")
        log.update(result="ok", auto_filled=auto_ok, image_src=got[:200])
        ctx.close()
    (outdir / "browser_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"raw": str(dst), **log}
