"""文字链路自检（textspec + typeset）：这是全流程最容易翻车的一段，之前完全没有测试。

覆盖：
  * CJK 拼行不插空格、拉丁词之间插空格；
  * 行内间距过大时拆成独立条目（OCR 常把左右两角编号并成一行）；
  * 擦除余量随字号放大（0.3mm 对 14mm 大字无效，旧字会残留成鬼影）；
  * 坐标从原图映射到生成图（比例 + 平移）；
  * 加粗到工艺下限时**不许吃掉字腔**；
  * 字号过小要判不合格，不谎报通过。

不需要 tesseract：OCR 结果用伪造的 TSV 行喂进去。字体找不到就跳过相关用例。
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pcbforge.text import textspec as TS  # noqa: E402
from pcbforge.text import typeset as TY  # noqa: E402

FONTS = ["C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/msyh.ttc",
         "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/arialbd.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def _word(text, left, top, w, h, conf=90.0, block=1, par=1, line=1):
    return {"level": 5, "text": text, "left": left, "top": top, "width": w,
            "height": h, "conf": conf, "block_num": block, "par_num": par, "line_num": line}


def _font():
    for f in FONTS:
        if Path(f).exists():
            return f
    return None


def test_cjk_join_has_no_spaces():
    rows = [_word("成", 10, 10, 20, 20), _word("品", 32, 10, 20, 20), _word("正面", 54, 10, 40, 20)]
    lines = TS.group_lines(rows, min_conf=50)
    assert lines[0]["text"] == "成品正面", lines[0]["text"]


def test_latin_words_keep_space():
    rows = [_word("I", 10, 10, 8, 20), _word("promise", 20, 10, 60, 20), _word("to", 84, 10, 18, 20)]
    lines = TS.group_lines(rows, min_conf=50)
    assert lines[0]["text"] == "I promise to", lines[0]["text"]


def test_mixed_cjk_latin_no_space():
    rows = [_word("深度", 10, 10, 40, 20), _word("TOKEN", 52, 10, 60, 20)]
    lines = TS.group_lines(rows, min_conf=50)
    assert lines[0]["text"] == "深度TOKEN", lines[0]["text"]


def test_wide_gap_splits_line():
    # 同一行两端：884422（左）…很大空隙…884421（右）
    rows = [_word("884422", 10, 10, 60, 20), _word("884421", 600, 10, 60, 20)]
    lines = TS.group_lines(rows, min_conf=50)
    assert len(lines) == 2, [l["text"] for l in lines]
    assert [l["text"] for l in lines] == ["884422", "884421"]
    # 间距不大时不应拆
    rows2 = [_word("884422", 10, 10, 60, 20), _word("884421", 80, 10, 60, 20)]
    assert len(TS.group_lines(rows2, min_conf=50)) == 1


def test_low_confidence_and_tiny_filtered():
    rows = [_word("噪声", 10, 10, 20, 20, conf=20), _word("x", 10, 40, 3, 3, conf=99)]
    assert TS.group_lines(rows, min_conf=60, min_height_px=6) == []


def test_build_spec_maps_coords_and_scales_pad():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        orig, gen = t / "o.png", t / "g.png"
        Image.fromarray(np.full((200, 400, 3), 255, np.uint8)).save(orig)   # 400x200
        Image.fromarray(np.full((400, 800, 3), 255, np.uint8)).save(gen)    # 800x400 = 2x
        fake = [_word("标题", 100, 50, 80, 40)]      # 原图 px
        real = TS.run_tesseract
        TS.run_tesseract = lambda *a, **k: fake
        try:
            spec, rep = TS.build_spec(orig, gen, mm_per_px=0.05, align="none")
        finally:
            TS.run_tesseract = real
        it = spec["items"][0]
        assert spec["_meta"]["scale"] == [2.0, 2.0], spec["_meta"]["scale"]
        # 原图中心 (140,70) → 生成图 (280,140) → mm (14.0, 7.0)
        assert abs(it["x_mm"] - 14.0) < 0.01 and abs(it["y_mm"] - 7.0) < 0.01, (it["x_mm"], it["y_mm"])
        # bbox 高 40 × 2 × 0.05 × 1.25 = 5.0mm；擦除余量 max(0.3, 0.12×5)=0.6
        assert abs(it["size_mm"] - 5.0) < 0.05, it["size_mm"]
        assert abs(it["clear_pad_mm"] - 0.6) < 0.01, it["clear_pad_mm"]
        assert rep["items"] == 1


def test_estimate_shift_flags_noise_as_unreliable():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        a, b = t / "a.png", t / "b.png"
        rng = np.random.default_rng(0)
        Image.fromarray((rng.random((120, 160, 3)) * 255).astype(np.uint8)).save(a)
        Image.fromarray((rng.random((120, 160, 3)) * 255).astype(np.uint8)).save(b)
        s = TS.estimate_shift(Image.open(a), Image.open(b))
        assert s["reliable"] is False, s["peak"]


def test_typeset_bold_never_eats_counters():
    font = _font()
    if not font:
        print("    (skip: 没有 TrueType 字体)")
        return
    m = TY.render_text("口", font, 120)
    assert TY.counters(m)[0] == 1
    ppm = 0.0345
    spec = {"mm_per_px": ppm, "items": [
        {"text": "口", "font_path": font, "size_mm": 2.0, "x_mm": 3.0, "y_mm": 3.0,
         "layer": "white", "clear_pad_mm": 0.3}]}
    base = np.full((200, 200), 2, dtype=np.int16)
    out, rep = TY.typeset(base, spec, ppm, min_stroke_mm=0.30)
    it = rep["items"][0]
    assert it["bold_px"] > 0, it
    assert it["counters_after"] >= it["counters_before_bold"], it
    assert int((out == 1).sum()) > 0


def test_typeset_reports_fail_for_tiny_text():
    font = _font()
    if not font:
        print("    (skip: 没有 TrueType 字体)")
        return
    ppm = 0.0345
    spec = {"mm_per_px": ppm, "items": [
        {"text": "鲸圆券", "font_path": font, "size_mm": 1.2, "x_mm": 3.0, "y_mm": 3.0,
         "layer": "white"}]}
    _, rep = TY.typeset(np.full((200, 200), 2, dtype=np.int16), spec, ppm, min_stroke_mm=0.40)
    assert rep["passed"] is False, rep["items"][0]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("ok", f.__name__)
    print(f"{len(fns)} passed")
