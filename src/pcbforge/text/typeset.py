#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用真实字体重排文字，替换掉 AI 生成的那堆"画出来的字"。

为什么这是唯一正解
------------------
AI 生成的文字是像素，不是字形。一旦笔画粘连或字腔（O / 口 / D 的内孔）被填平，
像素里就没有"这里本该是空的"的信息了——形态学越修越糟，这叫**信息不可逆**。

所以文字只能**重画**：给文案 + 字体 + 位置，用 PIL 以真实字库渲染，
再把原来那块位图文字"擦掉"（填成阻焊底色），把新字形贴进去。

两条硬约束（本模块的核心价值）
------------------------------
1. **可制造**：渲染后按 `min_stroke_mm` 检查笔画，不够就自动加粗，并报告加了多少 px。
2. **不许吃掉字腔**：加粗前后分别数字腔内孔数；加粗把字腔糊住就判失败。
   这两条正好对应项目里真实踩过的坑（V3.2 的 D/P/R 字腔被填、V3.1 的细线被并）。

依赖：numpy + pillow（不需要 scipy / opencv）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from . import _nd as ndimage

from ..palette import NAMES, PALETTE, load_rgb, render, save_palette_png, save_rgb
from ..quantize import PROFILES as _P

PROFILES = {k: {"gold": {"stroke": v["copper_stroke"]}, "white": {"stroke": v["silk_stroke"]},
                "black": {"stroke": v["silk_stroke"]}} for k, v in _P.items()}

NEIGH8 = np.ones((3, 3), dtype=bool)
SUPERSAMPLE = 4

# 嘉立创字符高度下限：常规 ≥1mm，高精字符 ≥0.8mm
MIN_HEIGHT_MM = {"jlc": 1.0, "jlc-highprec": 0.8, "generic": 1.0}


# ─────────────────────────── 渲染 ───────────────────────────
def load_font(font_path: str, size_px: int) -> ImageFont.FreeTypeFont:
    p = Path(font_path)
    if not p.exists():
        raise FileNotFoundError(f"字体不存在：{font_path}")
    return ImageFont.truetype(str(p), max(1, int(size_px)))


def render_text(text: str, font_path: str, size_px: int, bold_px: int = 0,
                rotate_deg: float = 0.0) -> np.ndarray:
    """渲染成布尔掩膜。4× 超采样再阈值，得到"无抗锯齿"的干净边缘。"""
    scale = SUPERSAMPLE
    font = load_font(font_path, size_px * scale)
    stroke = max(0, int(round(bold_px * scale)))
    bbox = font.getbbox(text, stroke_width=stroke)
    w = max(1, bbox[2] - bbox[0])
    h = max(1, bbox[3] - bbox[1])
    pad = stroke + 4 * scale
    img = Image.new("L", (w + pad * 2, h + pad * 2), 0)
    draw = ImageDraw.Draw(img)
    draw.text((pad - bbox[0], pad - bbox[1]), text, font=font, fill=255, stroke_width=stroke)
    if rotate_deg:
        img = img.rotate(rotate_deg, expand=True, resample=Image.BICUBIC)
    img = img.resize((max(1, img.width // scale), max(1, img.height // scale)), Image.LANCZOS)
    return np.asarray(img) >= 128


def counters(mask: np.ndarray) -> tuple[int, list]:
    """数内孔（字腔）。返回 (个数, 面积列表 px)。"""
    if not mask.any():
        return 0, []
    filled = ndimage.binary_fill_holes(mask)
    holes = filled & ~mask
    if not holes.any():
        return 0, []
    lab, n = ndimage.label(holes, structure=NEIGH8)
    areas = sorted((int(a) for a in ndimage.sum(holes, lab, range(1, n + 1))), reverse=True)
    return int(n), areas


def stroke_p05_px(mask: np.ndarray) -> float:
    """最细 5% 笔画的宽度（px）。

    必须用**距离变换脊线**，不能对整块掩膜取分位：边界像素的 2*dt 恒等于 ~2，
    对全掩膜取 p05 永远是 2px，加粗就会"看起来没效果"（本项目实测踩过）。
    """
    if not mask.any():
        return 0.0
    dt = ndimage.distance_transform_edt(mask)
    ridge = (dt > 0) & (dt >= ndimage.maximum_filter(dt, size=3) - 1e-9)
    if not ridge.any():
        return 0.0
    return float(np.percentile(2.0 * dt[ridge], 5))


# ─────────────────────────── 贴版 ───────────────────────────
def paste_item(labels: np.ndarray, mask: np.ndarray, target: int,
               cx: int, cy: int, clear_pad_px: int = 0) -> dict:
    """把字形贴到 labels 上；先按 clear_pad 把原位图文字擦成阻焊底色（class 2）。"""
    h, w = labels.shape
    gh, gw = mask.shape
    x0 = int(round(cx - gw / 2))
    y0 = int(round(cy - gh / 2))
    x1, y1 = x0 + gw, y0 + gh

    # 与画布求交
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    dx1, dy1 = min(w, x1), min(h, y1)
    if dx1 <= dx0 or dy1 <= dy0:
        return {"placed": False, "reason": "completely outside canvas"}
    sub = mask[sy0:sy0 + (dy1 - dy0), sx0:sx0 + (dx1 - dx0)]

    # 1) 擦掉旧位图文字（含 pad）
    if clear_pad_px > 0:
        cx0, cy0 = max(0, dx0 - clear_pad_px), max(0, dy0 - clear_pad_px)
        cx1, cy1 = min(w, dx1 + clear_pad_px), min(h, dy1 + clear_pad_px)
        labels[cy0:cy1, cx0:cx1] = 2

    # 2) 贴新字形
    labels[dy0:dy1, dx0:dx1][sub] = target
    return {"placed": True, "bbox_px": [dx0, dy0, dx1 - dx0, dy1 - dy0],
            "clipped": bool(sx0 or sy0 or x1 > w or y1 > h)}


def typeset(base_labels: np.ndarray, spec: dict, mm_per_px: float,
            min_stroke_mm: float | None = None, min_height_mm: float | None = None,
            profile: str = "jlc") -> tuple[np.ndarray, dict]:
    """按文案表重排文字。

    阈值按 `profile` 逐层取：金=铜层线宽下限，白=丝印字符线宽下限；
    字符高度按工艺档位（常规 1mm / 高精 0.8mm）。显式传参会覆盖。
    """
    prof = PROFILES.get(profile) or PROFILES["jlc"]
    h_min = min_height_mm if min_height_mm is not None else MIN_HEIGHT_MM.get(profile, 1.0)
    labels = base_labels.copy()
    layer_of = {"gold": 0, "white": 1, "black": 2}
    report = {"mm_per_px": mm_per_px, "profile": profile,
              "min_height_mm": h_min,
              "thresholds": {n: (min_stroke_mm if min_stroke_mm is not None else prof[n]["stroke"])
                             for n in ("gold", "white")},
              "items": [], "passed": True}

    for i, item in enumerate(spec.get("items", [])):
        if item.get("confirmed") is False and not spec.get("_place_unconfirmed"):
            report["items"].append({"index": i, "text": item.get("text"), "placed": False,
                                    "skipped": "confirmed=false：OCR 结果需人工核对后改成 true 才会排版"})
            continue
        text = str(item.get("text", ""))
        font_path = item.get("font_path") or spec.get("fonts", {}).get(item.get("font", ""), "")
        size_mm = float(item.get("size_mm", 6))
        size_px = max(2, int(round(size_mm / mm_per_px)))
        layer = item.get("layer", "white")
        if layer not in layer_of:
            raise ValueError(f"item[{i}] layer 必须是 gold/white/black，收到 {layer}")
        target = layer_of[layer]
        th_stroke = min_stroke_mm if min_stroke_mm is not None else prof.get(layer, prof["white"])["stroke"]

        # 渲染 + 可制造性闭环
        bold = int(item.get("bold_px", 0))
        mask = render_text(text, font_path, size_px, bold, float(item.get("rotate_deg", 0)))
        c0, a0 = counters(mask)
        s0 = stroke_p05_px(mask)
        tries = 0
        while mm_per_px and s0 * mm_per_px < th_stroke and tries < 12:
            bold += 1
            cand = render_text(text, font_path, size_px, bold, float(item.get("rotate_deg", 0)))
            c1, _ = counters(cand)
            if c1 < c0:            # 加粗会糊住字腔 → 停止，宁可报不合格也不许毁字腔
                bold -= 1
                break
            mask, s0 = cand, stroke_p05_px(cand)
            tries += 1
        c1, a1 = counters(mask)

        cx = int(round(float(item.get("x_mm", 0)) / mm_per_px))
        cy = int(round(float(item.get("y_mm", 0)) / mm_per_px))
        clear_pad = int(round(float(item.get("clear_pad_mm", 0)) / mm_per_px))
        place = paste_item(labels, mask, target, cx, cy, clear_pad)

        stroke_mm = round(s0 * mm_per_px, 4) if mm_per_px else None
        ok_stroke = (stroke_mm is None) or (stroke_mm >= th_stroke - 1e-9)
        ok_counter = c1 >= c0
        ok_height = size_mm >= h_min - 1e-9
        row = {
            "index": i, "text": text, "layer": layer,
            "size_mm": size_mm, "size_px": size_px,
            "bold_px": bold, "stroke_mm": stroke_mm, "stroke_limit_mm": th_stroke,
            "counters_before_bold": c0, "counters_after": c1,
            "counter_areas_px": a1[:8],
            "ok_stroke": ok_stroke, "ok_counters": ok_counter, "ok_height": ok_height,
            **place,
        }
        report["items"].append(row)
        if place.get("placed") and not (ok_stroke and ok_counter and ok_height):
            report["passed"] = False

    report["note"] = ("stroke/height 不达标时已尽量加粗；若仍不达标说明这行字太小，"
                      "需放大 size_mm 或减少字数——不要靠继续加粗，那会先毁掉字腔。")
    return labels, report


# ─────────────────────────── CLI ───────────────────────────
def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="用真实字体重排文字，替换 AI 生成的字")
    ap.add_argument("--base", required=True, help="严格三色底图（tricolor.png）")
    ap.add_argument("--spec", required=True, help="文案表 JSON")
    ap.add_argument("--out", required=True)
    ap.add_argument("--profile", choices=["jlc", "jlc-highprec", "generic"], default="jlc",
                    help="工艺档位：决定线宽与字符高度下限")
    ap.add_argument("--min-stroke-mm", dest="min_stroke_mm", type=float, default=None,
                    help="覆盖该层的线宽下限（默认按 profile 与 layer 取）")
    ap.add_argument("--min-height-mm", dest="min_height_mm", type=float, default=None,
                    help="字符高度下限（默认 jlc=1.0 / 高精=0.8）")
    ap.add_argument("--mm-per-px", dest="mm_per_px", type=float)
    args = ap.parse_args(argv)

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    mm_per_px = args.mm_per_px or float(spec.get("mm_per_px", 0) or 0)
    if mm_per_px <= 0:
        print("必须提供 --mm-per-px 或 spec 里的 mm_per_px", file=sys.stderr)
        return 2

    rgb = load_rgb(Path(args.base))
    labels = np.full(rgb.shape[:2], -1, dtype=np.int16)
    for idx, color in enumerate(PALETTE):
        labels[np.all(rgb == np.array(color, dtype=np.uint8), axis=-1)] = idx
    if (labels < 0).any():
        print("底图不是严格三色，先跑 quantize", file=sys.stderr)
        return 2

    out_labels, report = typeset(labels, spec, mm_per_px, args.min_stroke_mm,
                                 args.min_height_mm, args.profile)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    save_palette_png(out_labels, out / "tricolor-typeset.png")
    save_rgb(render(out_labels), out / "tricolor-typeset-rgb.png")
    (out / "typeset.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                      encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    print("\nRESULT =", "PASS" if report["passed"] else "FAIL")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
