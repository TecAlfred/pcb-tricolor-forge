"""严格三色图 → 装饰 PCB 制造几何（板框 / 真实 NPTH 挂孔 / 双面铜 / 阻焊开窗 / 丝印）+ checks.json。

规则来源：本项目鲸圆券 R1→R9、TOKEN BANK V1→V3.3 的实测结论（见 references/pcb-rules.md）。
  * 金 = 该面铜 ∩ 该面阻焊开窗（ENIG）；铜用整片连续铜皮，开窗只承载图案；
  * 黑 = 阻焊覆盖，不画任何图元；白 = 普通丝印，避让露金；
  * 底层铜与正面同坐标、不镜像；底层开窗/丝印按板轴 x 预镜像；所有 IMAGE horizonMirror=false；
  * 挂孔必须是钻孔对象（NPTH 焊盘），画圆不算。
全部图层在同一张栅格上生成（共享缩放与套准），再精确矢量化——多边形面积 = 像素面积，
所以 checks.json 的每一项都可以在栅格上逐像素判定，不靠肉眼。
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import imgops, vectorize
from .palette import IDX, load_labels
from .quantize import PROFILES

MIL = 0.0254  # mm


# ─────────────────────────── 参数 ───────────────────────────
DEFAULTS = dict(
    ppm=20.0,               # 工作栅格 px/mm（0.05 mm/px）
    shape="rect",           # rect | silhouette
    corner_radius=3.18,
    outline_margin=0.9,     # silhouette：艺术外扩多少 mm 作为板边
    hole=None,              # None | {"d":2.0, "x":mm, "y":mm} | {"d":2.0, "pos":"auto"}
                            # 注意：x/y 用**图像坐标系**（y 从上边缘往下量），
                            # 导出到 EDA 时统一取负 → 整块板位于 y ∈ [-H, 0]
    ear_wall=1.7,           # 挂孔外壁厚 mm
    min_hole_wall=1.0,
    back="auto",            # auto | same | through | none | <path to tricolor png>
    copper_edge=0.34,       # 铜距板边
    copper_hole=0.32,       # 铜距孔边
    opening_inset=0.05,     # 开窗内缩于铜
    silk_clearance=0.15,    # 丝印距露铜（嘉立创中文页 ≥0.15）
    silk_edge=0.15,         # 丝印距板边
    min_silk_island_mm2=0.004,
    min_gold_island_mm2=0.0,
    min_feature=0.0,        # >0 时对开窗/丝印做 opening，删掉细于该宽度(mm)的部分（会删细节，默认关）
    mask_color="black", silk_color="white", finish="ENIG", thickness=1.6,
    profile="jlc", gold_limit=0.20, silk_budget=950,
    # 单个 IMAGE 图元允许的最大横向跨度（mm）。超过就先切段再矢量化。
    # 依据：嘉立创EDA 对横向跨度过大的 IMAGE 处理有缺陷——实测底层最宽的 4 块
    # （66.7/62.5/56.1/47.8mm）会翻到负 x 并盖住整板，窄块全部正常。
    max_image_width_mm=25.0,
)


def _rounded_rect_mm(w, h, r, seg=16):
    r = max(0.0, min(r, w / 2, h / 2))
    pts = []
    for cx, cy, a0 in ((w - r, r, -90), (w - r, h - r, 0), (r, h - r, 90), (r, r, 180)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return np.array(pts)  # y 向下坐标（mm），顺序在 y 向下坐标系里是顺时针（面积>0）


def _raster_polygon(poly_mm, H, W, ppm):
    """像素中心采样的多边形填充（even-odd）。"""
    from PIL import Image, ImageDraw
    k = 4  # 超采样后按中心取样
    im = Image.new("L", (W * k, H * k), 0)
    ImageDraw.Draw(im).polygon([(x * ppm * k, y * ppm * k) for x, y in poly_mm], fill=255)
    a = np.asarray(im)
    return a[k // 2::k, k // 2::k][:H, :W] > 127


def _disk(H, W, cx, cy, r):
    yy, xx = np.mgrid[:H, :W]
    return (xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2 <= r * r


def _px2mil(pts_px, ppm, flip_y=True):
    x = pts_px[:, 0] / ppm / MIL
    y = pts_px[:, 1] / ppm / MIL
    return np.stack([x, -y if flip_y else y], 1)


def _ring_path(pts_mil):
    p = np.round(pts_mil, 4)
    out = [float(p[0, 0]), float(p[0, 1]), "L"]
    for x, y in p[1:]:
        out += [float(x), float(y)]
    return out


def _split_wide(mask, max_w_px, overlap_px=0):
    """把掩膜横向切成若干段（每段宽 ≤ max_w_px），返回 [(seg, x_offset_px)]。

    为什么要切：嘉立创EDA 对**横向跨度过大的 IMAGE 图元**处理有缺陷——实测同一脚本在
    底层会把最宽的 4 块（最宽 66.7mm）翻到负 x 并盖住整板（Gerber 里 x 跑到 -55mm），
    而窄块全部正常。切成窄段后每块都能正确落地。

    overlap_px > 0 时相邻段重叠该列数（用于整片铜，避免接缝漏光）；
    overlap_px = 0 时切点只选**整列为空**的列，面积零误差。
    """
    if max_w_px <= 0:
        return [(mask, 0)]
    H, W = mask.shape
    if W <= max_w_px:
        return [(mask, 0)]
    col_empty = ~mask.any(axis=0)          # True = 该列全空
    bounds = [0]
    x = 0
    while x < W:
        end = min(W, x + max_w_px)
        if not overlap_px:
            lo = min(end - 1, x + max(max_w_px // 2, 1))
            cand = [i for i in range(lo, end) if col_empty[i]]
            if cand:
                end = cand[-1] + 1
        bounds.append(end)
        x = end
    bounds.append(W)
    out = []
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        if b <= a:
            continue
        if overlap_px and i > 0:
            a = max(0, a - overlap_px)      # 向左扩，与上一段重叠
        seg = mask[:, a:b]
        if seg.any():
            out.append((seg, a))
    return out


def _sources(mask, ppm, max_width_mm=None, overlap_px=0):
    """mask → EDA source 列表：每个 4 连通块一个 [外环, 孔...]；y 翻转后外环自然为顺时针。

    max_width_mm：单个图元允许的最大横向跨度（mm）。超过的先把掩膜横向切段再矢量化
    （见 _split_wide 的注释：嘉立创EDA 对超宽 IMAGE 有缺陷）。
    overlap_px：段间重叠列数（整片铜用，避免接缝漏光）。
    """
    srcs, area = [], 0.0
    max_w_px = int(max_width_mm * ppm) if max_width_mm else 0
    for seg, xoff in _split_wide(mask, max_w_px, overlap_px=overlap_px):
        for c in vectorize.trace(seg):
            rings = [c["outer"]] + c["holes"]
            for r in rings:
                r[:, 0] += xoff            # 段内局部坐标 → 整图坐标
            mil = [_px2mil(r, ppm) for r in rings]
            srcs.append([_ring_path(r) for r in mil])
            area += c["area_px"]
    # 有重叠时面积会虚高，改用原始掩膜的真实像素数
    if overlap_px:
        area = int(mask.sum())
    return srcs, area / ppm / ppm


def _bbox_mil(sources):
    xs, ys = [], []
    for s in sources:
        for ring in s:
            nums = [v for v in ring if not isinstance(v, str)]
            xs += nums[0::2]
            ys += nums[1::2]
    if not xs:
        return None
    return [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]


def _outline_size_mm(path):
    nums = [v for v in path if not isinstance(v, str)]
    xs, ys = nums[0::2], nums[1::2]
    return [round((max(xs) - min(xs)) * MIL, 3), round((max(ys) - min(ys)) * MIL, 3)]


def _min_wall(hole, board, ppm, cap_mm=5.0):
    """孔边到板边的最小材料厚度（mm，栅格二分）。"""
    pad = int(math.ceil(cap_mm * ppm)) + 2
    hole, board = np.pad(hole, pad), np.pad(board, pad)
    lo, hi = 0.0, cap_mm
    if (imgops.dilate(hole, 0.5) & ~board).any():
        return 0.0
    for _ in range(12):
        mid = (lo + hi) / 2
        grown = imgops.dilate(hole, mid * ppm)
        if (grown & ~board).any():
            hi = mid
        else:
            lo = mid
    return round(lo, 3)


# ─────────────────────────── 主流程 ───────────────────────────
def build_board(tricolor: str | Path, outdir: str | Path, width_mm: float,
                height_mm: float | None = None, name: str = "pcbforge", **kw) -> dict:
    P = dict(DEFAULTS)
    unknown = set(kw) - set(P)
    if unknown:
        raise TypeError(f"未知参数：{sorted(unknown)}")
    P.update({k: v for k, v in kw.items() if v is not None})
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    ppm = float(P["ppm"])
    warnings: list[str] = []

    lab0 = load_labels(tricolor)
    h0, w0 = lab0.shape
    if height_mm is None:
        height_mm = round(width_mm * h0 / w0, 3)
    elif abs((width_mm / height_mm) / (w0 / h0) - 1) > 0.01:
        raise ValueError(f"宽高比与图不一致：图 {w0}x{h0}（{w0 / h0:.4f}），板 {width_mm}x{height_mm}"
                         f"（{width_mm / height_mm:.4f}）。只给 --width 让高度自动算，或先把图裁成目标比例。")
    Wa, Ha = int(round(width_mm * ppm)), int(round(height_mm * ppm))
    if ppm > w0 / width_mm * 1.01:
        warnings.append(f"源图只有 {w0 / width_mm:.1f} px/mm，工作栅格 {ppm} px/mm 是插值放大，"
                        "细节不会变多；最细特征以源图为准")
    art = imgops.resize_labels(lab0, (Wa, Ha), smooth=True)

    hole_cfg = P["hole"]
    r_hole = hole_cfg["d"] / 2 * ppm if hole_cfg else 0.0
    wall = P["ear_wall"] * ppm

    # ---- 板形（在带边距的画布上做，最后裁到板框 bbox） ----
    if P["shape"] == "rect":
        pad = 0
        canvas = art
        board = _raster_polygon(_rounded_rect_mm(width_mm, height_mm, P["corner_radius"]), Ha, Wa, ppm)
        outline_mm = _rounded_rect_mm(width_mm, height_mm, P["corner_radius"])
    elif P["shape"] == "silhouette":
        pad = int(math.ceil((P["outline_margin"] + (2 * (hole_cfg["d"] / 2 + P["ear_wall"]) if hole_cfg else 0)) * ppm)) + 2
        canvas = np.pad(art, pad, constant_values=IDX["black"])
        fg = canvas != IDX["black"]
        if not fg.any():
            raise ValueError("silhouette 模式需要非黑像素来确定外形")
        sil = imgops.closing(imgops.dilate(fg, P["outline_margin"] * ppm), 1.0 * ppm)
        sil = imgops.fill_holes(sil)
        lab, n = imgops.label(sil, 4)
        sz = imgops.component_sizes(lab, n)
        sz[0] = 0
        if n > 1:
            warnings.append(f"外形有 {n} 个分离部分，只保留最大的一块；其余艺术会被裁掉——"
                            "增大 --outline-margin 让它们连起来")
        board = lab == int(np.argmax(sz))
        outline_mm = None
    else:
        raise ValueError("shape 只能是 rect | silhouette")
    Hc, Wc = board.shape

    # ---- 挂孔 ----
    hole = np.zeros_like(board)
    hole_px = None
    if hole_cfg:
        if hole_cfg.get("pos", "xy") == "auto" or "x" not in hole_cfg:
            if P["shape"] == "rect":
                cx, cy = Wc / 2, (P["ear_wall"] + hole_cfg["d"] / 2 + 0.6) * ppm
            else:
                cols = np.nonzero(board.any(0))[0]
                mid = int(round((cols[0] + cols[-1]) / 2))
                window = board[:, max(0, mid - int(ppm)):mid + int(ppm) + 1]
                top = int(np.nonzero(window.any(1))[0][0])
                cx, cy = mid + 0.5, top - r_hole - 0.4 * wall
        else:
            cx, cy = hole_cfg["x"] * ppm + pad, hole_cfg["y"] * ppm + pad
        ear = _disk(Hc, Wc, cx, cy, r_hole + wall)
        if P["shape"] == "silhouette":
            if not (ear & board).any():
                warnings.append("挂耳与外形不相连，板子会分成两块；把孔位挪近外形")
            board = imgops.fill_holes(board | ear)
        hole = _disk(Hc, Wc, cx, cy, r_hole)
        hole_px = (cx, cy)

    # ---- 裁到板框 bbox：之后 fliplr 就是"绕板轴 x 镜像" ----
    rows = np.nonzero(board.any(1))[0]
    cols = np.nonzero(board.any(0))[0]
    y0, y1, x0, x1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    board, hole, canvas = board[y0:y1, x0:x1], hole[y0:y1, x0:x1], canvas[y0:y1, x0:x1]
    if hole_px:
        hole_px = (hole_px[0] - x0, hole_px[1] - y0)
    H, W = board.shape
    material = board & ~hole

    # ---- 铜 / 开窗 / 丝印（正面视角） ----
    copper = imgops.erode(board, P["copper_edge"] * ppm)
    if hole_cfg:
        copper &= ~imgops.dilate(hole, P["copper_hole"] * ppm)
    copper_core = imgops.erode(copper, P["opening_inset"] * ppm)
    silk_zone = imgops.erode(material, P["silk_edge"] * ppm)
    clr = max(P["silk_clearance"] * ppm, 0.0)
    min_silk = int(round(P["min_silk_island_mm2"] * ppm * ppm))
    min_gold = int(round(P["min_gold_island_mm2"] * ppm * ppm))

    def face(view_labels, view_copper_core, view_silk_zone):
        gold = view_labels == IDX["gold"]
        white = view_labels == IDX["white"]
        opening = gold & view_copper_core
        if P["min_feature"] > 0:
            opening = imgops.opening(opening, max(1.0, (P["min_feature"] * ppm - 1) / 2))
        opening = imgops.remove_small(opening, min_gold)
        silk = white & view_silk_zone & ~imgops.dilate(opening, clr)
        if P["min_feature"] > 0:
            silk = imgops.opening(silk, max(1.0, (P["min_feature"] * ppm - 1) / 2))
        silk = imgops.remove_small(silk, min_silk)
        lost = {"gold_px": int((gold & ~opening).sum()), "white_px": int((white & ~silk).sum())}
        return opening, silk, lost

    fo, fs, flost = face(canvas, copper_core, silk_zone)
    back_mode = P["back"]
    if back_mode == "auto":
        back_mode = "same" if P["shape"] == "rect" else "none"
    if back_mode == "none":
        bo, bs, blost = np.zeros_like(fo), np.zeros_like(fs), {}
        back_view = None
    elif back_mode == "through":
        bo, bs, blost = fo.copy(), fs.copy(), {}
        warnings.append("back=through：底层与正面同坐标，成品背面看是镜像（文字会反）")
        back_view = "mirror-image"
    else:
        if back_mode == "same":
            bview = canvas
        else:
            bl = load_labels(back_mode)
            if P["shape"] != "rect":
                raise ValueError("custom 背面目前只支持 rect 板")
            bview = imgops.resize_labels(bl, (Wa, Ha), smooth=True)[y0:y1, x0:x1]
        ov, sv, blost = face(bview, np.fliplr(copper_core), np.fliplr(silk_zone))
        bo, bs = np.fliplr(ov), np.fliplr(sv)         # 观看坐标 → 存储坐标（板轴 x 预镜像）
        back_view = "readable"
        if P["shape"] != "rect" and back_mode == "same":
            warnings.append("异形板 back=same：背面外形是正面的镜像，超出部分的艺术已裁掉（见 lost）")

    # ---- 矢量化 ----
    layers = {}
    areas = {}
    for key, m in (("copperFront", copper), ("front", fo), ("silkFront", fs),
                   ("copperBack", copper), ("back", bo), ("silkBack", bs)):
        # 整片铜也按宽度切段：铜层是接近整板的单一巨型多边形，在嘉立创EDA 里
        # 会被渲染成直角矩形（实测圆角丢失）。切开后每段都能正确呈现。
        # 段间重叠 1 列避免接缝漏光，面积用逐段求和后扣除重叠。
        layers[key], areas[key] = _sources(m, ppm, max_width_mm=P["max_image_width_mm"],
                                           overlap_px=1 if key.startswith("copper") else 0)
    if outline_mm is not None and P["shape"] == "rect":
        out_pts = np.array(outline_mm) * ppm - np.array([x0 - pad, y0 - pad])
    else:
        comps = vectorize.trace(board)
        ring = max(comps, key=lambda c: c["area_px"])["outer"]
        out_pts = vectorize.chaikin(vectorize.simplify_dp(ring, 0.6), 2)
    outline = _ring_path(_px2mil(out_pts, ppm))

    # ---- 检查 ----
    px_mm2 = 1 / ppm / ppm
    prof = PROFILES[P["profile"]]
    checks = []

    mat_area = material.sum() * px_mm2
    gold_f, gold_b = fo.sum() * px_mm2, bo.sum() * px_mm2
    ratio = (gold_f + gold_b) / (2 * mat_area) if mat_area else 0.0

    def chk(name, ok, detail, soft=False, value=None, kind="independent"):
        """kind=construction 表示这条在构造上就必然成立（用来捕获流水线被改坏），
        不是独立验证；kind=independent 才是真的从数据复算出来的判定。"""
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "soft": soft,
                       "value": value, "kind": kind})

    # 板框：从 outline 路径本身复算（以前这里写的是 True，等于没检查）
    onums = [v for v in outline if not isinstance(v, str)]
    opts = list(zip(onums[0::2], onums[1::2]))
    o_area = 0.0
    if len(opts) >= 3:
        for i in range(len(opts)):
            x1, y1 = opts[i]
            x2, y2 = opts[(i + 1) % len(opts)]
            o_area += x1 * y2 - x2 * y1
        o_area = abs(o_area) / 2 * MIL * MIL
    o_w = (max(p[0] for p in opts) - min(p[0] for p in opts)) * MIL if opts else 0.0
    o_h = (max(p[1] for p in opts) - min(p[1] for p in opts)) * MIL if opts else 0.0
    geo_size = _outline_size_mm(outline)
    chk("outline_single_ring",
        len(opts) >= 3 and o_area > 0 and abs(o_w - geo_size[0]) < 0.01 and abs(o_h - geo_size[1]) < 0.01,
        f"板框 {len(opts)} 个点，闭合环面积 {o_area:.3f} mm²，bbox {o_w:.3f}×{o_h:.3f} mm；"
        f"板面积 {mat_area:.2f} mm²（已扣孔）", value=round(o_area, 3))
    for tag, o, s, cu in (("front", fo, fs, copper), ("back", bo, bs, copper)):
        # 下面 5 条是"构造断言"：opening ⊂ copper_core ⊂ copper ⊂ material，
        # silk 又显式减掉了 dilate(opening, clr)，所以它们在数学上必然成立。
        # 保留是为了捕获流水线被改坏（例如有人去掉 & copper_core），不是独立验证。
        chk(f"construction:{tag}:opening_within_copper", not (o & ~cu).any(),
            f"{int((o & ~cu).sum())} px 开窗不在铜上（由 opening=gold∧copper_core 构造保证）",
            kind="construction")
        chk(f"construction:{tag}:opening_within_board", not (o & ~material).any(),
            "开窗出板/压孔面积为 0（由 copper_core⊂board 构造保证）", kind="construction")
        chk(f"construction:{tag}:silk_within_board", not (s & ~material).any(),
            "丝印出板/压孔面积为 0（由 silk_zone=erode(material) 构造保证）", kind="construction")
        chk(f"construction:{tag}:silk_not_on_gold", not (s & o).any(),
            "丝印压露铜面积为 0（silk 已减 dilate(opening)）", kind="construction")
        near = s & imgops.dilate(o, max(clr - 0.5, 0))
        chk(f"construction:{tag}:silk_gold_clearance", not near.any(),
            f"丝印-露铜净距 ≥ {P['silk_clearance']} mm（由上一步减去更小半径得到，属构造保证）",
            kind="construction")
        for lname, mm_, lim in (("silk", s, prof["silk_stroke"]), ("gold", o, prof["copper_stroke"])):
            frac, npx = imgops.thin_fraction(mm_, lim * ppm)
            chk(f"{tag}:{lname}_thin_features", frac <= 0.02,
                f"{'丝印' if lname == 'silk' else '露金'}细于 {lim} mm 的部分占 {frac:.1%}（{npx * px_mm2:.3f} mm²）；"
                ">2% 时板厂会简化/断线：重出更粗的参考图、做大板子，或用 min_feature 清理（会删细节）",
                soft=True, value=round(frac, 4))
        if o.any():
            gap = imgops.closing(o, prof["mask_bridge"] * ppm / 2) & ~o & material
            gmm = gap.sum() * px_mm2
            chk(f"{tag}:mask_bridge", gmm == 0,
                f"露金之间窄于 {prof['mask_bridge']} mm 的阻焊桥面积 {gmm:.4f} mm²（板厂可能连成一片金）",
                soft=True, value=round(gmm, 5))
    chk("gold_ratio", ratio <= P["gold_limit"],
        f"沉金比例（双面露铜 / 双面板材）{ratio:.2%}；核算阈值 {P['gold_limit']:.0%}。"
        "这是硬性门槛：超过就不该按免费沉金核算。阈值只是核算口径，不代表板厂当期优惠条件",
        value=round(ratio, 6))
    # 所有层必须落在**第四象限**（x ≥ 0，y ≤ 0）：背面镜像要绕板轴 x→板宽−x，
    # 一旦绕原点镜像就会跑到二/三象限、而且背面会与正面错位。
    quad = {}
    for key in ("copperFront", "front", "silkFront", "copperBack", "back", "silkBack"):
        xs, ys = [], []
        for src in layers.get(key) or []:
            for ring in ([src] if not isinstance(src[0], list) else src):
                nums_ = [v for v in ring if not isinstance(v, str)]
                xs += nums_[0::2]
                ys += nums_[1::2]
        quad[key] = ((round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3))
                     if xs else None)
    bad_q = [k for k, v in quad.items() if v and (v[0] < -1e-6 or v[3] > 1e-6)]
    chk("quadrant_fourth", not bad_q,
        f"所有层都在第四象限（x≥0, y≤0）：{'是' if not bad_q else '否 —— ' + str(bad_q)}。"
        "背面镜像必须绕板轴（x→板宽−x），绕原点会让底层跑到二/三象限并与正面错位",
        kind="independent", value={k: (list(v) if v else None) for k, v in quad.items()})

    # 每个 IMAGE 的横向跨度不得超过上限（超宽图元在 EDA 里会错位，见 max_image_width_mm 注释）
    over = []
    for key in ("front", "silkFront", "back", "silkBack"):
        for i, src in enumerate(layers.get(key) or []):
            b = _bbox_mil([src])
            if b and (b[2] - b[0]) > P["max_image_width_mm"] * 39.3701 + 1:
                over.append(f"{key}#{i + 1}={round((b[2] - b[0]) * 0.0254, 1)}mm")
    chk("image_width_limit", not over,
        f"单个 IMAGE 横向跨度 ≤ {P['max_image_width_mm']}mm：{'全部通过' if not over else '超宽 ' + str(over[:5])}。"
        "超宽图元在嘉立创EDA 里会翻到负 x 并盖住整板（实测底层 66.7mm 的块飞出到 -55mm）",
        kind="independent", value={"limit_mm": P["max_image_width_mm"], "over": len(over)})

    for face_key in ("front", "back"):
        nsrc = len(layers[face_key])
        chk(f"{face_key}:opening_count", nsrc <= 2 * P["silk_budget"],
            f"{nsrc} 个开窗 IMAGE。大量是 1~2px 碎点时，先 quantize --min-area-mm2 清理（会删设计碎点，需人工确认）",
            soft=True, value=nsrc)
    for face_key in ("silkFront", "silkBack"):
        nsrc = len(layers[face_key])
        chk(f"{face_key}:image_budget", nsrc <= P["silk_budget"],
            f"{nsrc} 个 IMAGE（自设预算 {P['silk_budget']}；V3.3 曾在约第 1000 个图元后 3D 缺失，"
            "属相关性观察，不是官方上限）", soft=True, value=nsrc)
    rt = {}
    for key, m in (("front", fo), ("silkFront", fs), ("back", bo), ("silkBack", bs), ("copperFront", copper)):
        d = abs(areas[key] - m.sum() * px_mm2)
        rt[key] = round(d, 9)
    chk("vector_roundtrip", max(rt.values()) < 1e-6, f"多边形面积与像素面积差（mm²）：{rt}")
    hole_info = None
    if hole_cfg:
        w_mm = _min_wall(hole, board, ppm)
        chk("hole_wall", w_mm >= P["min_hole_wall"], f"孔边到板边最小材料 {w_mm} mm（要求 ≥ {P['min_hole_wall']}）",
            value=w_mm)
        hole_info = {"d_mm": hole_cfg["d"], "x_mil": round(hole_px[0] / ppm / MIL, 4),
                     "y_mil": round(-hole_px[1] / ppm / MIL, 4), "type": "NPTH",
                     "min_wall_mm": w_mm}
    art_any = fo | fs
    if art_any.any():
        cc = np.nonzero(art_any.any(0))[0]
        off = ((cc[0] + cc[-1] + 1) / 2 - W / 2) / ppm
        chk("art_centered_x", abs(off) <= 0.05 or P["shape"] != "rect",
            f"艺术 bbox 中心偏离板中心 {off:+.3f} mm（矩形板要求 ±0.05）", soft=True, value=round(off, 4))
    hard_ok = all(c["ok"] for c in checks if not c["soft"])
    n_ind = sum(1 for c in checks if c["kind"] == "independent")
    n_con = sum(1 for c in checks if c["kind"] == "construction")

    counts = {k: len(v) for k, v in layers.items()}
    geo = {
        "version": 2, "generator": "pcbforge", "name": name,
        "units": "mil (1 mil = 0.0254 mm); y up; origin = board bbox top-left",
        "outline": outline,
        **layers,
        "hole": hole_info,
        "process": {"mask": P["mask_color"], "silk": P["silk_color"], "finish": P["finish"],
                    "layers": 2, "thickness_mm": P["thickness"]},
        "board": {"size_mm": _outline_size_mm(outline), "shape": P["shape"],
                  "area_mm2": round(mat_area, 4), "ppm": ppm},
        "mirroring": {"eda_bottom_horizonMirror": False, "bottom_copper_storage": "same_as_front",
                      "bottom_art_storage": "pre_mirrored_x_of_back_view" if back_view == "readable"
                      else ("same_as_front" if back_view else "empty"),
                      "back_view": back_view},
        "images": {k: {"bbox_mil": _bbox_mil(v), "count": len(v)} for k, v in layers.items()},
        "delivery": {"image_counts": counts, "image_primitive_count_total": sum(counts.values())},
    }
    rep = {
        "passed_geometry_checks": hard_ok, "checks": checks, "warnings": warnings,
        "checks_by_kind": {"independent": n_ind, "construction": n_con},
        "note_checks": ("construction 类由构造保证（用于捕获流水线被改坏），"
                        "independent 类才是从数据复算的判定；发现 soft 失败要逐条向用户解释"),
        "gold_surface_ratio": round(ratio, 6),
        "faces": {"front": {"gold_mm2": round(gold_f, 4), "silk_area_mm2": round(fs.sum() * px_mm2, 4),
                            "lost": flost},
                  "bottom_stored": {"gold_mm2": round(gold_b, 4), "silk_area_mm2": round(bs.sum() * px_mm2, 4),
                                    "lost": blost}},
        "board": {"size_mm": geo["board"]["size_mm"], "area_mm2": round(mat_area, 4),
                  "raster_bbox_mm": [round(W / ppm, 3), round(H / ppm, 3)]},
        "params": {k: v for k, v in P.items()},
        "validation_stage": {
            "1_local_geometry": "pass" if hard_ok else "fail",
            "2_script_structure": "pending（运行 pcbforge mock / node tools/mock_eda.mjs）",
            "3_live_eda": "not_run", "4_gerber": "not_run", "5_fab_dfm": "not_run"},
        "note": "所有判定在共享栅格上逐像素完成；笔画/阻焊桥是栅格估算，不是 Gerber 或板厂 DFM 实测",
    }
    (outdir / "geometry.json").write_text(json.dumps(geo, ensure_ascii=False, separators=(",", ":")),
                                          encoding="utf-8")
    (outdir / "checks.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    _previews(outdir, board, hole, fo, fs, bo, bs, P)
    return {"geometry": geo, "checks": rep, "outdir": str(outdir)}


def _previews(outdir, board, hole, fo, fs, bo, bs, P):
    """工艺色预览（同一制造栅格直接上色，不是 AI 画的效果图）。背面按"翻过来看"显示。"""
    from PIL import Image
    mask_rgb = {"black": (22, 22, 22), "white": (236, 236, 236), "purple": (92, 40, 130),
                "green": (20, 90, 40), "blue": (20, 50, 130), "red": (150, 20, 20),
                "yellow": (210, 180, 20)}.get(P["mask_color"], (22, 22, 22))
    silk_rgb = (250, 250, 250) if P["silk_color"] == "white" else (10, 10, 10)
    gold_rgb = (214, 170, 92)
    imgs = []
    for o, s, flip in ((fo, fs, False), (bo, bs, True)):
        b, h = (np.fliplr(board), np.fliplr(hole)) if flip else (board, hole)
        o, s = (np.fliplr(o), np.fliplr(s)) if flip else (o, s)
        img = np.zeros(board.shape + (4,), np.uint8)
        img[b] = mask_rgb + (255,)
        img[s] = silk_rgb + (255,)
        img[o] = gold_rgb + (255,)
        img[h] = (0, 0, 0, 0)
        imgs.append(img)
    Image.fromarray(imgs[0], "RGBA").save(Path(outdir) / "preview_front.png")
    Image.fromarray(imgs[1], "RGBA").save(Path(outdir) / "preview_back_as_viewed.png")
    gap = np.zeros((board.shape[0], 20, 4), np.uint8)
    Image.fromarray(np.concatenate([imgs[0], gap, imgs[1]], 1), "RGBA").save(Path(outdir) / "preview.png")
