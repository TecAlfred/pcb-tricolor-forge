"""任意图 → 严格三色（逐像素保证），以及验收与工艺体检。

分工（这是整个项目最重要的判断）：
  * 豆包/Seedream 负责"按语义重绘成三色平涂"——蓝头发该变成金描边+黑填充，这是像素量化做不到的；
  * 本模块负责"把每个像素强制压到三色之一"并给出可验收的数字——这是生图模型做不到的。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import imgops
from .palette import (HEX, IDX, NAMES, PALETTE, PALETTE_LAB, ROLE, hex_to_rgb,
                      load_rgb, render, save_palette_png, save_rgb, srgb_to_lab)

# 嘉立创工艺下限（mm）。来源：jlc.com/portal/vtechnology.html、jlcpcb.com/blog/character-design-specifications
# 2026-11 核对；会变，下单前以官网为准。
PROFILES = {
    "jlc": {"silk_stroke": 0.15, "silk_height": 1.0, "copper_stroke": 0.10, "mask_bridge": 0.13,
            "note": "嘉立创标准：丝印 0.15/1.0mm；铜 0.10mm；黑/白油阻焊桥 0.13mm"},
    "jlc-highprec": {"silk_stroke": 0.10, "silk_height": 0.8, "copper_stroke": 0.10, "mask_bridge": 0.13,
                     "note": "嘉立创高精度丝印 0.10/0.8mm（极限值，不建议当默认）"},
    "generic": {"silk_stroke": 0.15, "silk_height": 1.0, "copper_stroke": 0.15, "mask_bridge": 0.15,
                "note": "通用保守值"},
}


# ─────────────────────────── 分类 ───────────────────────────
def classify_nearest(rgb: np.ndarray) -> np.ndarray:
    lab = srgb_to_lab(rgb)
    d = ((lab[..., None, :] - PALETTE_LAB[None, None]) ** 2).sum(-1)
    return np.argmin(d, axis=-1).astype(np.uint8)


def classify_rules(rgb: np.ndarray) -> np.ndarray:
    """明度/饱和度规则 + 最近色回退，更能抵抗"灰色→金色"误判。"""
    r, g, b = (rgb[..., i].astype(np.float64) for i in range(3))
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    mx, mn = rgb.max(-1).astype(np.float64), rgb.min(-1).astype(np.float64)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0.0)
    out = classify_nearest(rgb)
    out[lum >= 200] = IDX["white"]
    out[(sat < 0.18) & (lum <= 60)] = IDX["black"]
    out[(r > g) & (g > b) & (sat > 0.22) & (lum > 45) & (lum < 245)] = IDX["gold"]
    return out


def _fill_from_neighbors(labels: np.ndarray, hole: np.ndarray, max_iter: int = 200) -> np.ndarray:
    """把 hole 像素逐圈填成周围出现最多的类（无 scipy 版"并入最近邻类"）。"""
    out = labels.astype(np.int16).copy()
    out[hole] = -1
    H, W = out.shape
    for _ in range(max_iter):
        todo = out < 0
        if not todo.any():
            break
        p = np.pad(out, 1, constant_values=-1)
        votes = np.zeros((3, H, W), np.int16)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy or dx:
                    nb = p[1 + dy:1 + dy + H, 1 + dx:1 + dx + W]
                    for c in range(3):
                        votes[c] += nb == c
        has = votes.sum(0) > 0
        best = np.argmax(votes, 0).astype(np.int16)
        sel = todo & has
        out[sel] = best[sel]
    out[out < 0] = IDX["black"]
    return out.astype(np.uint8)


def despeckle(labels: np.ndarray, min_px: int, classes=(0, 1, 2)) -> np.ndarray:
    """删掉面积 < min_px 的孤立块并并入邻类。默认不调用：原画小碎点往往是设计特征。"""
    if min_px <= 0:
        return labels
    out = labels
    for c in classes:
        m = out == c
        tiny = m & ~imgops.remove_small(m, min_px)
        if tiny.any():
            out = _fill_from_neighbors(out, tiny)
    return out


def quantize(src: str | Path, outdir: str | Path, mode: str = "nearest", min_area_px: int = 0,
             bg_color: str | None = None, bg_class: str = "black", bg_tol: float = 25.0,
             mm_per_px: float | None = None, compare: bool = True,
             min_area_mm2: float | None = None) -> dict:
    """量化主入口。输出 tricolor.png（P 模式）/ tricolor-rgb.png / compare.png / quantize.json。"""
    src, outdir = Path(src), Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    rgb = load_rgb(src)
    labels = classify_rules(rgb) if mode == "rules" else classify_nearest(rgb)
    forced = 0
    if bg_color:
        ref = np.array(hex_to_rgb(bg_color), np.float64)
        d = np.sqrt(((srgb_to_lab(rgb) - srgb_to_lab(ref[None, None].astype(np.uint8))[0, 0]) ** 2).sum(-1))
        hit = d <= bg_tol
        labels[hit] = IDX[bg_class]
        forced = int(hit.sum())
    if min_area_mm2 and mm_per_px:
        min_area_px = max(min_area_px, int(round(min_area_mm2 / mm_per_px ** 2)))
    labels = despeckle(labels, min_area_px)
    save_palette_png(labels, outdir / "tricolor.png")
    save_rgb(render(labels), outdir / "tricolor-rgb.png")
    if compare:
        save_rgb(np.concatenate([rgb, np.full((rgb.shape[0], 8, 3), 128, np.uint8), render(labels)], 1),
                 outdir / "compare.png")
    total = labels.size
    rep = {"source": str(src), "mode": mode, "min_area_px": min_area_px,
           "bg_override": {"color": bg_color, "class": bg_class, "tol": bg_tol, "px": forced} if bg_color else None,
           "size_px": [int(labels.shape[1]), int(labels.shape[0])], "mm_per_px": mm_per_px,
           "classes": {n: {"px": int((labels == i).sum()), "ratio": round(float((labels == i).sum()) / total, 6),
                           "hex": HEX[n]} for i, n in enumerate(NAMES)},
           "outputs": {"palette_png": str(outdir / "tricolor.png"), "rgb_png": str(outdir / "tricolor-rgb.png")}}
    (outdir / "quantize.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


# ─────────────────────────── 验收 ───────────────────────────
def palette_proximity(rgb: np.ndarray) -> dict:
    """像素离三色调色板有多近（float32，避免 int16 平方溢出）。"""
    flat = rgb.reshape(-1, 3).astype(np.float32)
    pal = np.array(PALETTE, np.float32)
    d = np.sqrt(((flat[:, None] - pal[None]) ** 2).sum(-1)).min(1)
    return {"within_10": round(float((d <= 10).mean()), 4), "within_40": round(float((d <= 40).mean()), 4),
            "p50": round(float(np.percentile(d, 50)), 1), "p95": round(float(np.percentile(d, 95)), 1)}


def _stroke_stats(mask: np.ndarray, mmpp: float | None) -> dict | None:
    w = imgops.stroke_widths(mask)
    if w.size == 0:
        return None
    px = {k: float(np.percentile(w, q)) for k, q in (("min", 0), ("p05", 5), ("p50", 50), ("p95", 95))}
    out = {"ridge_px": int(w.size), "width_px": px}
    if mmpp:
        out["width_mm"] = {k: round(v * mmpp, 4) for k, v in px.items()}
    return out


def verify(path: str | Path, mm_per_px: float | None = None, min_ratio: float = 1e-4,
           profile: str = "jlc", gold_limit: float = 0.20) -> dict:
    """逐像素验收 + 工艺体检（栅格估算，非 Gerber 实测）。"""
    rgb = load_rgb(path)
    flat = rgb.reshape(-1, 3)
    on = np.zeros(len(flat), bool)
    counts = {}
    for i, c in enumerate(PALETTE):
        hit = np.all(flat == np.array(c, np.uint8), axis=1)
        counts[NAMES[i]] = int(hit.sum())
        on |= hit
    off = int((~on).sum())
    total = len(flat)
    checks = []

    def chk(name, ok, detail, soft=False):
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "soft": soft})

    chk("exactly_three_palette_colors", off == 0 and all(v > 0 for v in counts.values()),
        f"off_palette_px={off}, hits={sum(v > 0 for v in counts.values())}/3")
    for n in NAMES:
        chk(f"present:{n}", counts[n] / total >= min_ratio, f"ratio={counts[n] / total:.4%}")
    gr = counts["gold"] / total
    chk("gold_ratio_hint", gr <= gold_limit,
        f"金色占画面 {gr:.2%}（参考阈值 {gold_limit:.0%}；真实沉金比例以 board 的双面口径为准）。"
        "占比过高通常是纸色底纹被判成金——用 --bg-color + --bg-class black 或在提示词里指定底色", soft=True)
    classes = {}
    labels = None
    if off == 0:
        labels = np.full(rgb.shape[:2], 0, np.uint8)
        for i, c in enumerate(PALETTE):
            labels[np.all(rgb == np.array(c, np.uint8), -1)] = i
        prof = PROFILES[profile]
        for i, n in enumerate(NAMES):
            m = labels == i
            lab, k = imgops.label(m, 4)
            info = {"hex": HEX[n], "role": ROLE[n], "ratio": round(counts[n] / total, 6), "px": counts[n],
                    "islands": k, "stroke": _stroke_stats(m, mm_per_px) if n != "black" else None}
            classes[n] = info
            if mm_per_px and n != "black" and info["stroke"]:
                lim = prof["silk_stroke"] if n == "white" else prof["copper_stroke"]
                frac, npx = imgops.thin_fraction(m, lim / mm_per_px)
                info["thin_fraction"] = round(frac, 4)
                chk(f"thin_features:{n}", frac <= 0.02,
                    f"细于 {lim}mm（{profile} 下限）的部分占该层 {frac:.1%}（{npx * mm_per_px ** 2:.3f} mm²）；"
                    "超过 2% 说明有成片细线会被板厂简化——让豆包加粗线条，或做大板子", soft=True)
        if mm_per_px:
            px_per_mm = 1 / mm_per_px
            chk("resolution", px_per_mm >= 10,
                f"{px_per_mm:.1f} px/mm（<10 时 0.1mm 细线只有 1px，后面的几何会锯齿严重）", soft=True)
    rep = {"file": str(path), "size_px": [int(rgb.shape[1]), int(rgb.shape[0])], "mm_per_px": mm_per_px,
           "profile": profile, "off_palette_px": off, "counts": counts, "classes": classes, "checks": checks,
           "passed": all(c["ok"] for c in checks if not c["soft"]),
           "note": "笔画宽度是栅格估算（chessboard 深度脊线），不是 Gerber 实测"}
    return rep


def emit_masks(labels: np.ndarray, outdir: str | Path) -> dict:
    """调试/交接用蒙版：黑=该层图形，白=无（与 pcb-art-keychain read_mask 约定一致）。"""
    from PIL import Image
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    files = {}
    for n in ("gold", "white"):
        m = labels == IDX[n]
        p = outdir / f"{'gold' if n == 'gold' else 'silk'}-front.png"
        Image.fromarray(np.where(m, 0, 255).astype(np.uint8), "L").convert("RGBA").save(p)
        files[p.name] = str(p)
    return files
