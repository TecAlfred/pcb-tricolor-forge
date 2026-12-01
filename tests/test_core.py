"""离线自检（不需要 API Key / EDA / 网络）。pytest 或直接 `python tests/test_core.py` 都能跑。"""
from __future__ import annotations

import base64
import io
import json
import re
import sys
import tempfile
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pcbforge import ark, eda_script, geometry, gerber, gerber_verify, imgops, prompt, quantize, vectorize  # noqa: E402
from pcbforge.palette import NAMES, PALETTE, load_labels  # noqa: E402


def _bfs(m, conn):
    H, W = m.shape
    lab = np.zeros((H, W), int)
    n = 0
    nb = [(1, 0), (-1, 0), (0, 1), (0, -1)] + ([(1, 1), (1, -1), (-1, 1), (-1, -1)] if conn == 8 else [])
    for y in range(H):
        for x in range(W):
            if m[y, x] and not lab[y, x]:
                n += 1
                q = deque([(y, x)])
                lab[y, x] = n
                while q:
                    a, b = q.popleft()
                    for dy, dx in nb:
                        c, d = a + dy, b + dx
                        if 0 <= c < H and 0 <= d < W and m[c, d] and not lab[c, d]:
                            lab[c, d] = n
                            q.append((c, d))
    return lab, n


def _scan_fill(comps, H, W):
    out = np.zeros((H, W), bool)
    yc, xc = np.arange(H) + 0.5, np.arange(W) + 0.5
    for c in comps:
        for ring in [c["outer"]] + c["holes"]:
            for (x0, y0), (x1, y1) in zip(ring, np.roll(ring, -1, 0)):
                if y0 == y1:
                    continue
                for r in np.nonzero((yc > min(y0, y1)) & (yc < max(y0, y1)))[0]:
                    x = x0 + (yc[r] - y0) * (x1 - x0) / (y1 - y0)
                    out[r, xc > x] ^= True
    return out


def test_label_matches_bfs():
    rng = np.random.default_rng(1)
    for _ in range(40):
        m = rng.random((rng.integers(1, 25), rng.integers(1, 25))) < rng.uniform(.2, .7)
        for conn in (4, 8):
            a, na = imgops.label(m, conn)
            b, nb = _bfs(m, conn)
            assert na == nb and len(set(zip(a[m], b[m]))) == na


def test_dilate_is_exact_disk():
    rng = np.random.default_rng(2)
    m = rng.random((30, 40)) < 0.03
    Y, X = np.mgrid[:30, :40]
    for r in (0.5, 1, 1.5, 2.3):
        ref = np.zeros_like(m)
        for y, x in zip(*np.nonzero(m)):
            ref |= (Y - y) ** 2 + (X - x) ** 2 <= r * r + 1e-9
        assert (imgops.dilate(m, r) == ref).all()


def test_trace_is_pixel_exact():
    rng = np.random.default_rng(3)
    for _ in range(60):
        H, W = rng.integers(1, 22), rng.integers(1, 22)
        m = rng.random((H, W)) < rng.uniform(.2, .8)
        comps = vectorize.trace(m)
        assert len(comps) == imgops.label(m, 4)[1]
        assert (_scan_fill(comps, H, W) == m).all()
        assert abs(sum(c["area_px"] for c in comps) - m.sum()) < 1e-9


def _synthetic(path, w=600, h=300):
    im = Image.new("RGB", (w, h), (240, 188, 129))          # 纸色底纹（离金比离白近）
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, w - 20, h - 20], outline=(200, 150, 60), width=8)
    d.ellipse([200, 80, 330, 210], fill=(40, 70, 200))     # 蓝色色块
    d.ellipse([230, 110, 300, 180], fill=(250, 250, 250))
    d.rectangle([380, 120, 540, 170], fill=(255, 255, 255))
    for i in range(6):
        d.line([60 + 20 * i, 60, 60 + 20 * i, 240], fill=(10, 10, 10), width=4)
    im = im.filter(ImageFilter.GaussianBlur(1.2))  # 模拟抗锯齿/过渡色
    im.save(path)
    return path


def test_quantize_strict_and_bg_override():
    with tempfile.TemporaryDirectory() as t:
        src = _synthetic(Path(t) / "a.png")
        q = quantize.quantize(src, Path(t) / "q")
        assert q["classes"]["gold"]["ratio"] > 0.5            # 纸色被判成金——正是要防的坑
        q2 = quantize.quantize(src, Path(t) / "q2", bg_color="F0BC81", bg_class="black", bg_tol=30)
        assert q2["classes"]["gold"]["ratio"] < 0.2
        v = quantize.verify(Path(t) / "q2" / "tricolor.png", mm_per_px=0.1)
        assert v["passed"] and v["off_palette_px"] == 0
        img = Image.open(Path(t) / "q2" / "tricolor.png")
        assert img.mode == "P" and len(set(np.asarray(img).ravel())) == 3


def test_board_checks_gerber_and_script():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        src = _synthetic(t / "a.png")
        quantize.quantize(src, t / "q", bg_color="F0BC81", bg_class="black", bg_tol=30)
        r = geometry.build_board(t / "q" / "tricolor.png", t / "b", 60, hole={"d": 2.0, "x": 30, "y": 4})
        c = r["checks"]
        assert c["passed_geometry_checks"], [x for x in c["checks"] if not x["ok"] and not x["soft"]]
        names = {x["name"]: x for x in c["checks"]}
        assert names["vector_roundtrip"]["ok"] and names["construction:front:silk_not_on_gold"]["ok"]
        # 构造断言与独立检查要能区分开，否则 passed 会被过度解读
        assert names["outline_single_ring"]["kind"] == "independent" and names["outline_single_ring"]["value"] > 0
        assert names["construction:front:opening_within_copper"]["kind"] == "construction"
        assert c["checks_by_kind"]["construction"] >= 8 and c["checks_by_kind"]["independent"] >= 6
        # 沉金比例是硬门槛（曾经是 soft，意味着 74% 全金的图也能 passed）
        assert names["gold_ratio"]["soft"] is False
        geo = r["geometry"]
        assert geo["mirroring"]["eda_bottom_horizonMirror"] is False and geo["hole"]["type"] == "NPTH"
        # 背面可读：存储坐标的底层开窗 = 正面开窗绕板轴镜像（同一张三色图时）
        fb, bb = geo["images"]["front"]["bbox_mil"], geo["images"]["back"]["bbox_mil"]
        ob = geometry._outline_size_mm(geo["outline"])[0] / geometry.MIL
        assert abs((fb[0] + bb[2]) - ob) < 1.0 and abs(fb[1] - bb[1]) < 1e-6
        gerber.export_gerber(t / "b" / "geometry.json", t / "b" / "g")
        rep = gerber_verify.verify_dir(t / "b" / "g", t / "b" / "checks.json", quiet=True)
        assert rep["passed"], rep["summary"]["failed"]
        assert (t / "b" / "g" / "drill.drl").exists()
        js = eda_script.build_script(geo, "bridge")
        assert "return {started:true" in js and "horizonMirror" not in js.split("const g=")[0]
        emb = json.loads(re.search(r"const g=(\{.*?\});\n", js, re.S).group(1))
        assert emb["delivery"] == geo["delivery"]
        assert ",0,false,false);" in js                     # rotation=0, horizonMirror=false, lock=false
        m = eda_script.build_script(geo, "manual")
        assert "return {" not in m.split("(async()=>")[0]


def test_ark_payload_is_safe_for_new_models():
    mid, spec = ark.resolve_model("seedream-5.5")
    W, H = ark.size_for(spec, 1440, 693)
    assert W * H <= spec["cheap_px"] and abs(W / H / (1440 / 693) - 1) < 0.01
    p = ark.build_payload(mid, "x", "data:image/png;base64,AA", f"{W}x{H}")
    assert p["watermark"] is False and "sequential_image_generation" not in p and "seed" not in p
    assert p["response_format"] == "b64_json" and p["output_format"] == "png"


def test_prompt_under_300_chars():
    pr = prompt.build_prompt(None, "mask", (2320, 1112))
    assert pr["chars"] <= 300 and pr["warning"] is None
    for c in ("199,141,70", "255,255,255", "0,0,0", "100%"):
        assert c in pr["prompt"]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for f in fns:
        f()
        print("ok", f.__name__)
    print(f"{len(fns)} passed")
