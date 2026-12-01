"""火山方舟 Ark 图片生成（豆包 Seedream）——官方 API，默认路径。

核对日期 2026-11（来源：volcengine.com/docs/82379/1541523、/1544106、ark 图片生成教程）：
  * POST https://ark.cn-beijing.volces.com/api/v3/images/generations，Bearer ARK_API_KEY；
  * watermark 默认 true，必须显式 false；
  * 5.5 / 5.0 pro / 5.0 flash 不支持 sequential_image_generation，传了会报错 → 本模块从不发送该字段；
  * 当前文档没有 seed 字段 → 生成结果不可逐字节复现。可复现的是：留档的请求、模型版本、返回图与哈希，
    以及之后完全确定的本地量化/建板。
  * 使用前要在方舟控制台「开通管理」开通对应模型。
价格/尺寸会变：以官网为准。MODELS 表只用于预估与参数校验。
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

ARK_URL = os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3").rstrip("/") + \
    "/images/generations"

MODELS = {
    "seedream-5.5": dict(id="doubao-seedream-5-5-261028", px=(921_600, 4_624_000), cheap_px=2_610_000,
                         price_in=0.05, price_out=(0.13, 0.23), max_refs=10),
    "seedream-5.0-pro": dict(id="doubao-seedream-5-0-pro-260628", px=(921_600, 4_624_000), cheap_px=2_610_000,
                             price_in=0.02, price_out=(0.30, 0.60), max_refs=10),
    "seedream-5.0-flash": dict(id="doubao-seedream-5-0-flash-260915", px=(921_600, 4_624_000), cheap_px=None,
                               price_in=0.0, price_out=(0.12, 0.12), max_refs=10),
    "seedream-5.0-lite": dict(id="doubao-seedream-5-0-260128", px=(3_686_400, 16_777_216), cheap_px=None,
                              price_in=0.0, price_out=(0.22, 0.22), max_refs=14),
    "seedream-4.5": dict(id="doubao-seedream-4-5-251128", px=(3_686_400, 16_777_216), cheap_px=None,
                         price_in=0.0, price_out=(0.25, 0.25), max_refs=14),
    "seedream-4.0": dict(id="doubao-seedream-4-0-250828", px=(921_600, 16_777_216), cheap_px=None,
                         price_in=0.0, price_out=(0.20, 0.20), max_refs=14),
}
DEFAULT_MODEL = "seedream-4.0"   # 最便宜、供货最广；5.5 更新更贵且常未开通，用 --model 显式指定


def resolve_model(name: str) -> tuple[str, dict]:
    if name in MODELS:
        return MODELS[name]["id"], MODELS[name]
    for k, v in MODELS.items():
        if v["id"] == name:
            return name, v
    # 未知 ID（新版本）：允许直接用，但不做尺寸/价格校验
    return name, dict(id=name, px=(921_600, 4_624_000), cheap_px=None, price_in=None, price_out=(None, None),
                      max_refs=10)


def size_for(spec: dict, w: int, h: int, prefer_cheap: bool = True, max_px: int = 4_194_304) -> tuple[int, int]:
    """按原图宽高比算出模型可接受的 W×H（8 的倍数），尽量取大：像素越多，0.1 mm 级细线越不容易糊。
    5.5/5.0 pro 默认压在 ≤2.61M 像素的便宜档；其余模型默认不超过 ~4.2M（2048²）。"""
    lo, hi = spec["px"]
    if prefer_cheap and spec.get("cheap_px"):
        hi = min(hi, spec["cheap_px"])
    hi = max(lo, min(hi, max_px))
    ar = w / h
    if not (1 / 16 <= ar <= 16):
        raise ValueError(f"宽高比 {ar:.3f} 超出 [1/16, 16]")
    target = hi * 0.995
    W = math.sqrt(target * ar)
    H = W / ar
    W, H = int(W // 8 * 8), int(H // 8 * 8)
    while W * H < lo:
        W, H = W + 8, int(round((W + 8) / ar / 8) * 8)
    return W, H


def load_api_key() -> str | None:
    k = os.environ.get("ARK_API_KEY", "").strip()
    if k:
        return k
    for p in (Path.cwd() / ".env", Path.home() / ".pcbforge.env"):
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("ARK_API_KEY="):
                    v = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return v
    return None


def image_data_url(path: str | Path, max_side: int = 4096) -> tuple[str, str]:
    """参考图 → data URL（png，格式名小写）。返回 (data_url, sha256)。超大图先等比缩小。"""
    path = Path(path)
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    im = Image.open(path)
    im.load()
    if max(im.size) > max_side or path.stat().st_size > 25 * 1024 * 1024 or im.format not in ("PNG", "JPEG"):
        im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
        im.thumbnail((max_side, max_side))
        import io
        buf = io.BytesIO()
        im.save(buf, "PNG")
        raw = buf.getvalue()
        fmt = "png"
    else:
        fmt = im.format.lower()
    return f"data:image/{fmt};base64," + base64.b64encode(raw).decode(), sha


def build_payload(model_id: str, prompt: str, image: str | None, size: str) -> dict:
    p = {"model": model_id, "prompt": prompt, "size": size, "response_format": "b64_json",
         "output_format": "png", "watermark": False}
    if image:
        p["image"] = image
    return p


def _post(payload: dict, key: str, timeout: int = 240) -> dict:
    req = urllib.request.Request(ARK_URL, data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class ArkError(RuntimeError):
    pass


def call(payload: dict, key: str, retries: int = 3) -> dict:
    delay = 4.0
    for attempt in range(retries + 1):
        try:
            res = _post(payload, key)
            if "error" in res and res["error"]:
                raise ArkError(json.dumps(res["error"], ensure_ascii=False))
            return res
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:800]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            hint = {401: "ARK_API_KEY 无效或缺失", 403: "无权限：是否已在方舟「开通管理」开通该模型？",
                    404: "模型 ID 不存在或未开通", 400: "参数错误（新模型不认某字段/尺寸超范围/提示词审核）",
                    429: "限流（IPM），稍后再试"}.get(e.code, "")
            raise ArkError(f"HTTP {e.code} {hint}：{body}") from None
        except urllib.error.URLError as e:
            if attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            raise ArkError(f"网络错误：{e}") from None
    raise ArkError("重试次数用尽")


def estimate_cost(spec: dict, W: int, H: int, n: int, refs: int = 1) -> float | None:
    if spec.get("price_out", (None,))[0] is None:
        return None
    out = spec["price_out"][0] if not spec.get("cheap_px") or W * H <= spec["cheap_px"] else spec["price_out"][1]
    return round(n * (out + (spec.get("price_in") or 0) * refs), 3)


def generate(src: str | Path, outdir: str | Path, prompt: str, model: str = DEFAULT_MODEL, n: int = 2,
             size: str | None = None, dry_run: bool = False, key: str | None = None) -> dict:
    """调用 n 次（每次 1 张）生成候选；全部留档到 outdir/run.json。"""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    model_id, spec = resolve_model(model)
    w, h = Image.open(src).size
    if size:
        W, H = (int(v) for v in size.lower().split("x"))
    else:
        W, H = size_for(spec, w, h)
    data_url, sha = image_data_url(src)
    payload = build_payload(model_id, prompt, data_url, f"{W}x{H}")
    record = {"endpoint": ARK_URL, "model": model_id, "size": f"{W}x{H}", "n": n,
              "source": str(src), "source_sha256": sha, "source_size": [w, h],
              "prompt": prompt, "payload_fields": {k: (v if k != "image" else f"<data-url {len(v)} chars>")
                                                   for k, v in payload.items()},
              "estimated_cost_cny": estimate_cost(spec, W, H, n),
              "reproducibility": "Ark 文档无 seed 字段：同一请求两次结果不同。本记录 + 候选图哈希即为复现依据。",
              "candidates": []}
    if W * H < w * h:
        record["size_warning"] = (
            f"输出 {W}×{H}（{W * H / 1e6:.2f}M px）小于源图 {w}×{h}（{w * h / 1e6:.2f}M px）——"
            "模型会先降采样，0.1mm 级细线会先糊掉。要保留细节：换更大像素档、或直接用 --size 指定，"
            "或把板子做大（同样的图放到更大的板上，每 px 对应的 mm 更小）")
    (outdir / "prompt.txt").write_text(prompt, encoding="utf-8")
    if dry_run:
        (outdir / "run.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        record["dry_run"] = True
        return record
    key = key or load_api_key()
    if not key:
        raise ArkError("没有 ARK_API_KEY。设置环境变量，或在当前目录 .env 写 ARK_API_KEY=...；"
                       "也可以改用 handoff（手动去豆包生成）")
    for i in range(n):
        t0 = time.time()
        res = call(payload, key)
        item = (res.get("data") or [{}])[0]
        if item.get("error"):
            record["candidates"].append({"index": i, "error": item["error"]})
            continue
        if item.get("b64_json"):
            raw = base64.b64decode(item["b64_json"])
        elif item.get("url"):
            with urllib.request.urlopen(item["url"], timeout=120) as r:
                raw = r.read()
        else:
            raise ArkError(f"响应里没有图片：{json.dumps(res, ensure_ascii=False)[:400]}")
        p = outdir / f"cand_{i:02d}.png"
        p.write_bytes(raw)
        record["candidates"].append({"index": i, "file": p.name, "sha256": hashlib.sha256(raw).hexdigest(),
                                     "size": item.get("size"), "seconds": round(time.time() - t0, 1),
                                     "usage": res.get("usage"), "created": res.get("created"),
                                     "model": res.get("model")})
        (outdir / "run.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    (outdir / "run.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    return record
