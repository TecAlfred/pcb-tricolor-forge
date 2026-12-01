#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从**原始图片**用 OCR 提取文字与位置，生成 `typeset` 可以直接吃的文案表。

为什么要"从原图取字、往生成图贴字"
----------------------------------
- 原图上的文字是**真字**（作者排的版），OCR 认得出内容与位置；
- 豆包生成的图上文字是"画出来的"，OCR 认不准，而且已经糊了；
- 所以：**内容与坐标来自原图，字形用系统字体重新渲染**。这样文字必然清晰、且不会乱码。

一个必须先解决的坑：两张图的画布不一样
--------------------------------------
原图 W×H，豆包输出通常被重绘成另一个尺寸（例如 2K 方图）。
直接把原图坐标贴到生成图上，字会整体偏移/缩放错位。本模块做三件事：

1. **比例映射**：把原图 bbox 按 `生成图尺寸 / 原图尺寸` 缩放；
2. **平移估计**：用 FFT 相位相关在边缘图上估 (dx, dy)，并给出置信度；
3. **可人工覆盖**：`--dx-px/--dy-px` 手动微调，`--align none` 完全关闭自动估计。

若相位相关置信度低（构图被大改），会明确警告：此时应当人工核对，或改用豆包"保持构图"重出一版。

依赖：numpy + pillow，外加外部 `tesseract` 可执行文件（不是 python 包）。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

TESSERACT_CANDIDATES = [
    "tesseract",
    "D:/tesseract-ocr/tesseract.exe",
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    "/usr/bin/tesseract",
    "/usr/local/bin/tesseract",
]

# 随仓库打包的语言包（chi_sim / eng + configs），没有就退回系统 tessdata
BUNDLED_TESSDATA = next((p for p in (
    Path(os.environ.get("PCBFORGE_TESSDATA", "")) if os.environ.get("PCBFORGE_TESSDATA") else None,
    Path(__file__).resolve().parents[3] / "tools" / "tessdata",       # 源码仓库布局
    Path(__file__).resolve().parent / "tessdata",
) if p and p.exists()), Path(__file__).resolve().parents[3] / "tools" / "tessdata")


def resolve_tessdata(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit
    if (BUNDLED_TESSDATA / "chi_sim.traineddata").exists():
        return str(BUNDLED_TESSDATA)
    return None


def find_tesseract(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    for cand in TESSERACT_CANDIDATES:
        path = shutil.which(cand) or (cand if Path(cand).exists() else None)
        if path:
            return path
    raise FileNotFoundError(
        "找不到 tesseract。装一个（Windows: https://github.com/UB-Mannheim/tesseract/wiki），"
        "或用 --tesseract 指定路径。中文语言包已随仓库放在 tools/tessdata/。"
    )


# ─────────────────────────── OCR ───────────────────────────
def run_tesseract(img_path: Path, lang: str = "chi_sim+eng", psm: int = 3,
                  tesseract: str | None = None, tessdata: str | None = None) -> list[dict]:
    """跑 tesseract --tsv，返回词级行（含 level/left/top/width/height/conf/text）。"""
    exe = find_tesseract(tesseract)
    env = dict(os.environ)
    td = resolve_tessdata(tessdata)
    if td:
        env["TESSDATA_PREFIX"] = td
    with tempfile.TemporaryDirectory() as td_dir:
        base = Path(td_dir) / "ocr"
        cmd = [exe, str(img_path), str(base), "--psm", str(psm), "-l", lang, "tsv"]
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env)
        tsv = base.with_suffix(".tsv")
        if not tsv.exists():
            raise RuntimeError(f"tesseract 失败：{(proc.stderr or proc.stdout)[:400]}")
        lines = tsv.read_text(encoding="utf-8", errors="replace").splitlines()

    rows = []
    header = None
    for ln in lines:
        cells = ln.split("\t")
        if header is None:
            header = cells
            continue
        if len(cells) < len(header):
            continue
        rec = dict(zip(header, cells))
        try:
            rec["level"] = int(rec["level"])
            rec["left"] = int(rec["left"])
            rec["top"] = int(rec["top"])
            rec["width"] = int(rec["width"])
            rec["height"] = int(rec["height"])
            rec["conf"] = float(rec["conf"])
        except (KeyError, ValueError):
            continue
        rec["text"] = (rec.get("text") or "").strip()
        rows.append(rec)
    return rows


def _is_cjk(ch: str) -> bool:
    """判断是否 CJK（含中文标点）。用于拼行时决定要不要插空格。"""
    if not ch:
        return False
    o = ord(ch)
    return (0x3000 <= o <= 0x303F or 0x3400 <= o <= 0x4DBF or 0x4E00 <= o <= 0x9FFF
            or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF)


def _join_words(words: list[str]) -> str:
    """中文之间不插空格（tesseract 会把汉字切成单字），拉丁词之间插一个空格。"""
    out = ""
    for w in words:
        if not out:
            out = w
        elif _is_cjk(out[-1]) or _is_cjk(w[0]):
            out += w
        else:
            out += " " + w
    return out


def _split_runs(words: list[dict], factor: float = 1.5) -> list[list[dict]]:
    """同一"行"里如果词间距远大于字高，就拆成多段。

    OCR 常把左右两角不相干的文字（如编号 884422 和 884421）并成一行，
    合并 bbox 后会横跨整板，重排时位置就飞了。
    """
    if not words:
        return []
    runs, cur = [], [words[0]]
    for w in words[1:]:
        prev = cur[-1]
        gap = w["left"] - (prev["left"] + prev["width"])
        if gap > factor * max(prev["height"], w["height"]):
            runs.append(cur)
            cur = [w]
        else:
            cur.append(w)
    runs.append(cur)
    return runs


def group_lines(rows: list[dict], min_conf: float = 60.0, min_height_px: int = 6,
                split_gap_factor: float = 1.5) -> list[dict]:
    """把词按 tesseract 的 block/par/line 归并成"行"，合并 bbox 与文本。

    `split_gap_factor`：行内词间距超过 `factor × 字高` 就拆成独立条目，
    避免把左右两角的编号并成一条横跨整板的文字。
    """
    buckets: dict[tuple, list[dict]] = {}
    for r in rows:
        if r["level"] != 5 or not r["text"] or r["conf"] < min_conf:
            continue
        if r["height"] < min_height_px:
            continue
        key = (r.get("block_num"), r.get("par_num"), r.get("line_num"))
        buckets.setdefault(key, []).append(r)

    out = []
    for key, words in buckets.items():
        words.sort(key=lambda w: w["left"])
        for run in _split_runs(words, split_gap_factor):
            left = min(w["left"] for w in run)
            top = min(w["top"] for w in run)
            right = max(w["left"] + w["width"] for w in run)
            bottom = max(w["top"] + w["height"] for w in run)
            text = _join_words([w["text"] for w in run])
            if not text.strip():
                continue
            out.append({
                "text": text,
                "bbox_px": [left, top, right - left, bottom - top],
                "conf": round(float(np.mean([w["conf"] for w in run])), 2),
                "words": len(run),
            })
    out.sort(key=lambda r: (r["bbox_px"][1], r["bbox_px"][0]))
    return out


# ─────────────────────────── 配准 ───────────────────────────
def _edges(gray: np.ndarray) -> np.ndarray:
    g = gray.astype(np.float64)
    gy, gx = np.gradient(g)
    e = np.hypot(gx, gy)
    m = e.mean()
    return (e / m) if m > 0 else e


def estimate_shift(orig: Image.Image, gen: Image.Image) -> dict:
    """在边缘图上做 FFT 相位相关，估 orig→gen 的平移量（gen 为基准坐标系）。"""
    w, h = gen.size
    a = np.asarray(orig.convert("L").resize((w, h), Image.BILINEAR), dtype=np.float64)
    b = np.asarray(gen.convert("L").resize((w, h), Image.BILINEAR), dtype=np.float64)
    ea, eb = _edges(a), _edges(b)
    ea -= ea.mean()
    eb -= eb.mean()
    fa = np.fft.rfft2(ea)
    fb = np.fft.rfft2(eb)
    cross = fa * np.conj(fb)
    mag = np.abs(cross)
    cross = cross / (mag + 1e-12)
    corr = np.fft.irfft2(cross, s=ea.shape)
    peak_idx = np.unravel_index(int(np.argmax(corr)), corr.shape)
    dy, dx = int(peak_idx[0]), int(peak_idx[1])
    if dy > h // 2:
        dy -= h
    if dx > w // 2:
        dx -= w
    peak = float(corr.max())
    return {"dx_px": dx, "dy_px": dy, "peak": round(peak, 4),
            "reliable": peak >= 0.10,
            "note": "peak<0.10 说明两张图结构差异大（构图可能被重绘），坐标仅供参考"}


# ─────────────────────────── 生成文案表 ───────────────────────────
def build_spec(orig_path: Path, gen_path: Path, mm_per_px: float,
               lang: str = "chi_sim+eng", psm: int = 3, min_conf: float = 60.0,
               layer: str = "white", font_path: str = "", font_alias: str = "main",
               size_factor: float = 1.25, pad_mm: float = 0.3,
               align: str = "auto", dx_px: int | None = None, dy_px: int | None = None,
               min_size_mm: float = 0.8, tesseract: str | None = None,
               tessdata: str | None = None, pad_factor: float = 0.12,
               split_gap_factor: float = 1.5) -> tuple[dict, dict]:
    orig = Image.open(orig_path)
    gen = Image.open(gen_path)
    wo, ho = orig.size
    wg, hg = gen.size
    sx, sy = wg / wo, hg / ho

    shift = {"dx_px": 0, "dy_px": 0, "peak": None, "reliable": True, "note": "align=none"}
    if align == "auto":
        shift = estimate_shift(orig, gen)
    if dx_px is not None:
        shift["dx_px"] = dx_px
    if dy_px is not None:
        shift["dy_px"] = dy_px

    rows = run_tesseract(orig_path, lang, psm, tesseract, tessdata)
    lines = group_lines(rows, min_conf, split_gap_factor=split_gap_factor)

    items, skipped = [], []
    for ln in lines:
        x, y, w, h = ln["bbox_px"]
        # 原图 px → 生成图 px（先缩放，再平移）
        gx = x * sx + shift["dx_px"]
        gy = y * sy + shift["dy_px"]
        gw, gh = w * sx, h * sy
        size_mm = gh * mm_per_px * size_factor
        if size_mm < min_size_mm:
            skipped.append({**ln, "reason": f"size {size_mm:.2f}mm < {min_size_mm}mm"})
            continue
        items.append({
            "text": ln["text"],
            "font": font_alias,
            "size_mm": round(size_mm, 2),
            "x_mm": round((gx + gw / 2) * mm_per_px, 2),
            "y_mm": round((gy + gh / 2) * mm_per_px, 2),
            "layer": layer,
            # 擦除余量要随字号走：0.3mm 对 14mm 的大字根本不够，旧字会残留成鬼影
            "clear_pad_mm": round(max(pad_mm, pad_factor * size_mm), 2),
            "confirmed": False,  # OCR 结果（形近字、字体）必须人工核对后改成 true，typeset 才会排
            "_ocr_conf": ln["conf"],
            "_bbox_orig_px": [x, y, w, h],
            "_bbox_gen_px": [round(gx, 1), round(gy, 1), round(gw, 1), round(gh, 1)],
        })

    spec = {
        "mm_per_px": mm_per_px,
        "fonts": {font_alias: font_path} if font_path else {},
        "items": items,
        "_meta": {
            "source_original": str(orig_path),
            "source_generated": str(gen_path),
            "orig_size_px": [wo, ho],
            "gen_size_px": [wg, hg],
            "scale": [round(sx, 5), round(sy, 5)],
            "shift": shift,
            "ocr": {"engine": "tesseract", "lang": lang, "psm": psm, "min_conf": min_conf},
            "size_factor": size_factor,
            "warning": ("配准置信度低，坐标可能整体偏移；请先看预览图人工核对，"
                        "或让豆包按原图宽高比重出一版" if not shift.get("reliable", True) else None),
        },
    }
    report = {
        "lines_total": len(lines),
        "items": len(items),
        "skipped": len(skipped),
        "skipped_detail": skipped[:20],
        "shift": shift,
    }
    return spec, report


# ─────────────────────────── CLI ───────────────────────────
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="OCR 原图 → 生成 typeset 文案表")
    ap.add_argument("--orig", type=Path, required=True, help="原始图片（有真字的那张）")
    ap.add_argument("--gen", type=Path, required=True, help="豆包生成的三色图（或它的 raw.png）")
    ap.add_argument("--out", required=True, help="输出文案表 JSON（可直接给 typeset --spec）")
    ap.add_argument("--mm-per-px", dest="mm_per_px", type=float, required=True,
                    help="**生成图**的 mm/px（不是原图的）")
    ap.add_argument("--lang", default="chi_sim+eng",
                    help="tesseract 语言（chi_sim/eng 已随仓库打包）")
    ap.add_argument("--tessdata", default=None, help="指定 tessdata 目录（默认用仓库内 tools/tessdata）")
    ap.add_argument("--psm", type=int, default=3)
    ap.add_argument("--min-conf", dest="min_conf", type=float, default=60.0)
    ap.add_argument("--layer", default="white", choices=["gold", "white", "black"])
    ap.add_argument("--font-alias", dest="font_alias", default="main")
    ap.add_argument("--font-path", dest="font_path", default="")
    ap.add_argument("--size-factor", dest="size_factor", type=float, default=1.25,
                    help="bbox 高度 → 字号 的换算系数（拉丁大写约 1.4，混排约 1.2）")
    ap.add_argument("--pad-mm", dest="pad_mm", type=float, default=0.3,
                    help="擦除旧文字时向外扩的最小余量")
    ap.add_argument("--pad-factor", dest="pad_factor", type=float, default=0.12,
                    help="擦除余量随字号放大：clear_pad = max(pad_mm, factor × 字号)")
    ap.add_argument("--split-gap-factor", dest="split_gap_factor", type=float, default=1.5,
                    help="行内词间距超过 factor×字高 就拆成独立条目")
    ap.add_argument("--align", choices=["auto", "none"], default="auto")
    ap.add_argument("--dx-px", dest="dx_px", type=int)
    ap.add_argument("--dy-px", dest="dy_px", type=int)
    ap.add_argument("--min-size-mm", dest="min_size_mm", type=float, default=0.8)
    ap.add_argument("--tesseract", default=None)
    ap.add_argument("--report", default=None, help="另存一份统计报告")
    args = ap.parse_args(argv)

    spec, report = build_spec(
        args.orig, args.gen, args.mm_per_px, args.lang, args.psm, args.min_conf,
        args.layer, args.font_path, args.font_alias, args.size_factor, args.pad_mm,
        args.align, args.dx_px, args.dy_px, args.min_size_mm, args.tesseract, args.tessdata,
        args.pad_factor, args.split_gap_factor,
    )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                     encoding="utf-8", newline="\n")

    print(json.dumps(report, ensure_ascii=False, indent=1))
    warn = spec["_meta"].get("warning")
    if warn:
        print("\n⚠️ " + warn, file=sys.stderr)
    print(f"\n文案表已写入 {out}（{report['items']} 条，跳过 {report['skipped']} 条）")
    print("下一步：typeset --base <tricolor.png> --spec " + str(out) + " --out <dir> --mm-per-px ...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
