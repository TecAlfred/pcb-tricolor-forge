"""对抗性自检：不去重复"正常路径"，而是主动攻击它宣称的能力。

每一条都对应一次评审意见：
  1. 沉金比例是不是真的**硬**失败（评审前它是 soft，74% 全金的图也能 passed）；
  2. 挂孔贴边时 `hole_wall` 是不是真的拦得住；
  3. 宽高比与图不一致时会不会静默糊过去；
  4. 非严格三色输入会不会被拒（而不是被"最近色"悄悄吃掉）；
  5. 有人改了 geometry 的图元计数，生成的 EDA 脚本会不会拒绝执行（用 node mock 跑）；
  6. 构造断言与独立检查是否被正确标记。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pcbforge import eda_script, geometry, quantize  # noqa: E402
from pcbforge.palette import PALETTE, load_labels, save_palette_png  # noqa: E402

GOLD, WHITE, BLACK = 0, 1, 2


def _labels(shape=(300, 300), fill=GOLD, border=0, border_class=BLACK) -> np.ndarray:
    lab = np.full(shape, fill, np.uint8)
    if border:
        lab[:border, :] = border_class
        lab[-border:, :] = border_class
        lab[:, :border] = border_class
        lab[:, -border:] = border_class
    return lab


def test_gold_ratio_is_hard_fail():
    """整板几乎全金 → 必须判不通过（评审前是 soft，等于放行）。"""
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        tri = t / "tri.png"
        save_palette_png(_labels(fill=GOLD, border=8), tri)
        r = geometry.build_board(tri, t / "b", 40.0, back="same")
        c = r["checks"]
        names = {x["name"]: x for x in c["checks"]}
        assert c["gold_surface_ratio"] > 0.5, c["gold_surface_ratio"]
        assert names["gold_ratio"]["ok"] is False, names["gold_ratio"]
        assert names["gold_ratio"]["soft"] is False
        assert c["passed_geometry_checks"] is False, "全金的板竟然通过了"


def test_hole_wall_rejects_edge_hole():
    """挂孔贴边（离边 1mm）→ hole_wall 必须硬失败。"""
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        tri = t / "tri.png"
        save_palette_png(_labels(shape=(300, 600), fill=BLACK, border=0), tri)
        r = geometry.build_board(tri, t / "b", 60.0, hole={"d": 2.0, "x": 1.0, "y": 1.0},
                                 back="none", gold_limit=1.0)
        names = {x["name"]: x for x in r["checks"]["checks"]}
        assert "hole_wall" in names, list(names)
        assert names["hole_wall"]["ok"] is False, names["hole_wall"]
        assert r["checks"]["passed_geometry_checks"] is False


def test_aspect_mismatch_raises():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        tri = t / "tri.png"
        save_palette_png(_labels(shape=(300, 600)), tri)   # 2:1
        try:
            geometry.build_board(tri, t / "b", 60.0, height_mm=60.0)   # 1:1 → 应报错
        except ValueError as e:
            assert "宽高比" in str(e), e
        else:
            raise AssertionError("宽高比不一致竟然没有报错")


def test_non_palette_input_rejected():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        p = t / "four.png"
        arr = np.full((60, 60, 3), 255, np.uint8)
        arr[:20] = PALETTE[0]
        arr[20:40] = (10, 200, 10)          # 第 4 种颜色
        Image.fromarray(arr, "RGB").save(p)
        try:
            load_labels(p)
        except ValueError as e:
            assert "不是严格三色" in str(e), e
        else:
            raise AssertionError("四色图竟然被接受了")


def test_verify_rejects_fourth_colour():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        p = t / "v.png"
        arr = np.full((40, 40, 3), 255, np.uint8)
        arr[:10] = PALETTE[0]
        arr[10:20] = (0, 0, 0)
        arr[20:25] = (7, 7, 7)              # 差 7 个灰度，不是调色板色
        Image.fromarray(arr, "RGB").save(p)
        rep = quantize.verify(p)
        assert rep["off_palette_px"] > 0 and rep["passed"] is False, rep["counts"]


def test_tampered_geometry_is_refused_by_script():
    """把 geometry 的图元计数改错，脚本必须拒绝执行（用真 node 跑 mock）。"""
    node = shutil.which("node")
    if not node:
        print("    (skip: 没有 node)")
        return
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        tri = t / "tri.png"
        save_palette_png(_labels(shape=(160, 320), fill=BLACK), tri)
        r = geometry.build_board(tri, t / "b", 40.0, back="none", gold_limit=1.0)
        geo = json.loads((t / "b" / "geometry.json").read_text(encoding="utf-8"))
        geo["delivery"]["image_counts"]["silkFront"] += 7      # 篡改
        js = eda_script.build_script(geo, "manual")
        p = t / "bad.js"
        p.write_text(js, encoding="utf-8")
        proc = subprocess.run([node, str(ROOT / "tools" / "mock_eda.mjs"), str(p)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert proc.returncode != 0, (proc.returncode, proc.stdout[-500:])
        out = (proc.stdout or "") + (proc.stderr or "")
        assert "图元数" in out or "不一致" in out or "error" in out.lower(), out[-500:]


def test_hole_y_is_measured_from_top_edge():
    """`--hole-y` 用图像坐标系（从上边缘往下量）。这是踩过的坑：
    按 CAD 习惯填 37（想放顶部）结果孔跑到下边缘。导出时统一取负，整板位于 y ∈ [-H, 0]。"""
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        tri = t / "tri.png"
        save_palette_png(_labels(shape=(200, 400), fill=BLACK), tri)
        r = geometry.build_board(tri, t / "b", 40.0, hole={"d": 2.0, "x": 20.0, "y": 2.0},
                                 back="none", gold_limit=1.0)
        h = r["geometry"]["hole"]
        y_mm = h["y_mil"] * 0.0254
        assert abs(y_mm + 2.0) < 0.1, f"孔应在 -2mm（距上边缘 2mm），实际 {y_mm:.3f} mm"
        names = {x["name"]: x for x in r["checks"]["checks"]}
        assert names["hole_wall"]["ok"], names["hole_wall"]


def test_all_layers_in_fourth_quadrant():
    """双面板必须整块落在第四象限（x≥0, y≤0）。镜像绕原点会让底层跑到二/三象限并与正面错位——
    这是用户在 EDA 里实测踩过的坑。"""
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        tri = t / "tri.png"
        save_palette_png(_labels(shape=(200, 400), fill=BLACK), tri)
        r = geometry.build_board(tri, t / "b", 40.0, back="same", gold_limit=1.0)
        checks = {c["name"]: c for c in r["checks"]["checks"]}
        q = checks["quadrant_fourth"]
        assert q["ok"] is True, q["detail"]
        assert q["kind"] == "independent"
        for key, v in q["value"].items():
            if not v:
                continue
            x0, y0, x1, y1 = v
            assert x0 >= 0 and y1 <= 0, f"{key} 不在第四象限: {(x0, y0, x1, y1)}"


def test_no_image_exceeds_width_limit():
    """每个 IMAGE 的横向跨度必须 ≤ max_image_width_mm。
    起因：嘉立创EDA 里横向跨度过大的 IMAGE 会翻到负 x、盖住整板（实测 66.7mm 的块飞出到 -55mm）。
    """
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        # 一整条横贯的色块（会被切成多段）
        lab = np.full((200, 600), 2, np.uint8)
        lab[80:120, :] = 0
        tri = t / "tri.png"
        save_palette_png(lab, tri)
        r = geometry.build_board(tri, t / "b", 60.0, back="same", gold_limit=1.0)
        checks = {c["name"]: c for c in r["checks"]["checks"]}
        w = checks["image_width_limit"]
        assert w["ok"] is True, w["detail"]
        assert w["kind"] == "independent"
        # 关掉切分时应当会失败（证明这个检查真的能拦住）
        r2 = geometry.build_board(tri, t / "b2", 60.0, back="same", gold_limit=1.0,
                                  max_image_width_mm=0)
        checks2 = {c["name"]: c for c in r2["checks"]["checks"]}
        assert checks2["image_width_limit"]["ok"] is False, checks2["image_width_limit"]["detail"]
        assert checks2["image_width_limit"]["value"]["over"] > 0


def test_copper_is_split_and_rounded():
    """整片铜必须被切成 ≤ max_image_width_mm 的段，且保持圆角。

    起因：铜是接近整板的单一巨型多边形（79.4mm 宽），嘉立创EDA 会把它渲染成直角矩形，
    导致板边看起来是直角。切开后每段都能正确呈现圆角。
    """
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        lab = np.full((200, 600), 2, np.uint8)
        lab[60:140, 60:540] = 0
        tri = t / "tri.png"
        save_palette_png(lab, tri)
        r = geometry.build_board(tri, t / "b", 60.0, back="same", gold_limit=1.0)
        G = r["geometry"]
        for key in ("copperFront", "copperBack"):
            srcs = G[key]
            assert len(srcs) > 1, f"{key} 应被切成多段，实际 {len(srcs)}"
            widths = []
            for s in srcs:
                b = geometry._bbox_mil([s])
                widths.append((b[2] - b[0]) * 0.0254)
            assert max(widths) <= 25.0 + 0.5, f"{key} 仍有超宽段 {max(widths):.1f}mm"
        checks = {c["name"]: c for c in r["checks"]["checks"]}
        assert checks["image_width_limit"]["ok"] is True
        assert checks["vector_roundtrip"]["ok"] is True, checks["vector_roundtrip"]["detail"]


def test_no_hole_by_default():
    """默认不打挂孔：hole 为 None。挂孔由用户在 EDA 里自己放。"""
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        lab = np.full((200, 400), 2, np.uint8)
        lab[60:140, 60:340] = 0
        tri = t / "tri.png"
        save_palette_png(lab, tri)
        r = geometry.build_board(tri, t / "b", 40.0, back="same", gold_limit=1.0)
        assert r["geometry"]["hole"] is None, r["geometry"]["hole"]


def test_kinds_are_marked():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        tri = t / "tri.png"
        save_palette_png(_labels(shape=(200, 200), fill=BLACK), tri)
        r = geometry.build_board(tri, t / "b", 30.0, back="none")
        kinds = {x["kind"] for x in r["checks"]["checks"]}
        assert kinds == {"independent", "construction"}, kinds
        assert r["checks"]["checks_by_kind"]["construction"] >= 8
        # 独立检查里必须真的有能失败的项，不能全是构造恒真
        assert r["checks"]["checks_by_kind"]["independent"] >= 6


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("ok", f.__name__)
    print(f"{len(fns)} passed")
