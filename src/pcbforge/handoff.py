"""人工中转（零成本、零条款风险）：生成交接包 → 你在豆包里生成 → 把图放回来 → intake 验收。"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from PIL import Image

from .palette import load_rgb
from .quantize import palette_proximity
from .select import structure_f1, watermark_suspect

INSTRUCTIONS = """# 人工中转：三步（不需要 API Key）

1. 打开豆包（doubao.com 网页 / App）→「图像生成」，有模型可选时选 Seedream 5.5。
2. 上传本文件夹的 `art.png`，把 `prompt.txt` **整段**粘贴进去，发送。
3. 下载生成的图，**另存为本文件夹的 `raw.png`**，然后运行：

```bash
pcbforge intake --dir "{dir}"
```

`intake` 会检查比例、三色贴合度、构图是否跑偏、右下角是否有水印。

## 注意

- 豆包下载的图右下角带「豆包AI生成」水印，量化后会变成一块杂色。本工具**不提供去水印**
  （用户协议 6.4 条禁止删除 AI 标识）。要无水印，请改用官方 API：`pcbforge gen`（watermark=false）。
- 豆包不听话时补一句：
  | 现象 | 补这句 |
  |---|---|
  | 比例变了 | "输出画布必须是 {w}×{h}，不要改比例" |
  | 有渐变阴影 | "只要三种100%纯色，禁止渐变、阴影、高光" |
  | 颜色跑偏 | "只允许金 #C78D46、白 #FFFFFF、黑 #000000" |
  | 人物糊成一团黑 | 把配色方案里该元素写成"金色描边加黑色填充" |
"""


def write_handoff(src: str | Path, outdir: str | Path, prompt: str, canvas: tuple[int, int]) -> dict:
    d = Path(outdir)
    d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, d / "art.png")
    (d / "prompt.txt").write_text(prompt, encoding="utf-8")
    w, h = canvas
    (d / "expected.json").write_text(json.dumps({"source": str(src), "canvas_px": [w, h],
                                                 "aspect": round(w / h, 5), "drop_file_as": "raw.png"},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "INSTRUCTIONS.md").write_text(INSTRUCTIONS.replace("{dir}", str(d)).replace("{w}", str(w)).replace("{h}", str(h)), encoding="utf-8")
    return {"dir": str(d), "prompt": prompt, "next": f'把豆包出的图存成 {d / "raw.png"}，再运行 intake'}


def intake(dirpath: str | Path, file: str | Path | None = None, min_coverage: float = 0.85) -> dict:
    d = Path(dirpath)
    cand = Path(file) if file else d / "raw.png"
    if not cand.exists():
        imgs = sorted([p for p in d.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
                       and p.name not in ("art.png",)], key=lambda p: p.stat().st_mtime, reverse=True)
        if not imgs:
            raise FileNotFoundError(f"{d} 里没有 raw.png")
        cand = imgs[0]
    rgb = load_rgb(cand)
    h, w = rgb.shape[:2]
    checks = []

    def chk(name, ok, detail, soft=False):
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "soft": soft})

    exp = d / "expected.json"
    if exp.exists():
        e = json.loads(exp.read_text(encoding="utf-8"))
        ew, eh = e["canvas_px"]
        dar = abs(w / h - ew / eh) / (ew / eh)
        chk("aspect_match", dar <= 0.02, f"宽高比偏差 {dar:.2%}（拿到 {w}×{h}，期望 {ew}×{eh}）")
    prox = palette_proximity(rgb)
    chk("palette_coverage", prox["within_40"] >= min_coverage,
        f"{prox['within_40']:.1%} 像素在调色板 40 半径内（阈值 {min_coverage:.0%}）")
    art = d / "art.png"
    if art.exists():
        f1 = structure_f1(load_rgb(art), rgb)
        chk("structure_kept", f1 >= 0.35, f"与原图边缘 F1={f1:.3f}（<0.35 说明构图被重绘了）", soft=True)
    wm = watermark_suspect(rgb)
    chk("no_watermark", not wm["suspect"], f"右下角灰色像素占比 {wm['bottom_right_gray_frac']:.2%}"
        "（疑似「豆包AI生成」水印；改用 API 出图，或接受这块会变杂色）", soft=True)
    if min(w, h) < 768:
        chk("resolution", False, f"{w}×{h} 太小，细节会丢（建议短边 ≥1024）", soft=True)
    passed = all(c["ok"] for c in checks if not c["soft"])
    rep = {"file": str(cand), "size_px": [w, h], "palette": prox, "checks": checks, "passed": passed}
    (d / "intake.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


def canvas_of(src: str | Path) -> tuple[int, int]:
    return Image.open(src).size
