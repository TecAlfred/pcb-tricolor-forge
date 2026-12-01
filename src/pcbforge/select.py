"""候选图自动打分：比例对不对、像不像三色、构图有没有被重绘跑掉。

生图没有 seed，所以"可复现"的做法是：一次出 n 张，用确定的规则挑最好的一张，并把每张的分数留档。
打分只是筛选，不替代人看 compare.png。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from . import imgops
from .palette import load_rgb
from .quantize import classify_nearest, palette_proximity


def _edges(rgb: np.ndarray, size=(512, 512)) -> np.ndarray:
    g = np.asarray(Image.fromarray(rgb).convert("L").resize(size, Image.BILINEAR), np.float32)
    gx = np.abs(np.diff(g, axis=1, prepend=g[:, :1]))
    gy = np.abs(np.diff(g, axis=0, prepend=g[:1]))
    mag = gx + gy
    return mag >= np.percentile(mag, 90)


def structure_f1(orig: np.ndarray, cand: np.ndarray, tol_px: float = 3.0) -> float:
    """两张图边缘的容差 F1（0~1）。低于 ~0.35 通常说明构图/位置被重绘了。"""
    a, b = _edges(orig), _edges(cand)
    if not a.any() or not b.any():
        return 0.0
    ad, bd = imgops.dilate(a, tol_px), imgops.dilate(b, tol_px)
    prec = (b & ad).sum() / b.sum()
    rec = (a & bd).sum() / a.sum()
    return float(2 * prec * rec / max(prec + rec, 1e-9))


def watermark_suspect(rgb: np.ndarray) -> dict:
    """豆包网页/App 下载图右下角有"豆包AI生成"字样；检查右下角是否有明显的非三色浅色文字块。"""
    h, w = rgb.shape[:2]
    roi = rgb[int(h * 0.90):, int(w * 0.75):]
    prox = palette_proximity(roi)
    lum = roi.mean(-1)
    grayish = ((roi.max(-1).astype(int) - roi.min(-1)) < 25) & (lum > 90) & (lum < 235)
    frac = float(grayish.mean())
    return {"bottom_right_gray_frac": round(frac, 4), "bottom_right_within_40": prox["within_40"],
            "suspect": frac > 0.01}


def score(cand_path: str | Path, orig_path: str | Path) -> dict:
    o, c = load_rgb(orig_path), load_rgb(cand_path)
    ar_o, ar_c = o.shape[1] / o.shape[0], c.shape[1] / c.shape[0]
    d_ar = abs(ar_c - ar_o) / ar_o
    prox = palette_proximity(c)
    f1 = structure_f1(o, c)
    lab = classify_nearest(np.asarray(Image.fromarray(c).resize((512, int(512 / ar_c)))))
    gold = float((lab == 0).mean())
    wm = watermark_suspect(c)
    s = (0.45 * f1 + 0.35 * prox["within_40"] + 0.20 * max(0.0, 1 - d_ar / 0.02)
         - (0.25 if gold > 0.5 else 0) - (0.1 if wm["suspect"] else 0))
    return {"file": str(cand_path), "score": round(s, 4), "structure_f1": round(f1, 4),
            "aspect_delta": round(d_ar, 5), "palette": prox, "gold_ratio_est": round(gold, 4),
            "watermark": wm,
            "flags": [m for m, bad in (("构图可能被重绘（structure_f1<0.35）", f1 < 0.35),
                                       ("宽高比偏差 >2%", d_ar > 0.02),
                                       ("颜色离三色太远（within_40<0.85）", prox["within_40"] < 0.85),
                                       ("金色占比 >50%，可能把底色画成了金", gold > 0.5),
                                       ("右下角疑似水印", wm["suspect"])) if bad]}


def select(cands: list[str | Path], orig: str | Path, out_json: str | Path | None = None) -> dict:
    rows = sorted((score(c, orig) for c in cands), key=lambda r: -r["score"])
    rep = {"original": str(orig), "ranking": rows, "best": rows[0]["file"] if rows else None}
    if out_json:
        Path(out_json).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


def contact_sheet(orig: str | Path, cands: list[str | Path], out: str | Path, height: int = 360) -> Path:
    ims = [Image.open(p).convert("RGB") for p in [orig, *cands]]
    ims = [im.resize((int(im.width * height / im.height), height)) for im in ims]
    W = sum(im.width for im in ims) + 10 * (len(ims) - 1)
    sheet = Image.new("RGB", (W, height), (128, 128, 128))
    x = 0
    for im in ims:
        sheet.paste(im, (x, 0))
        x += im.width + 10
    sheet.save(out)
    return Path(out)
