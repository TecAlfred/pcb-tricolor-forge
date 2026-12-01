"""纯 numpy 的栅格基础算子：连通块、圆盘膨胀/腐蚀、近似距离、填洞。

为什么不用 scipy/opencv：
  * 让核心只依赖 numpy + Pillow，Windows/macOS/Linux 都是 pip 一行装完；
  * 结果逐像素确定，CI 上可复现。
所有函数输入 bool/uint8 二维数组，坐标 (row, col) = (y 向下, x 向右)。
"""
from __future__ import annotations

import numpy as np


# ─────────────────────────── 连通块（行程 + 并查集） ───────────────────────────
def _runs(mask: np.ndarray):
    m = mask.astype(np.int8)
    d = np.diff(np.pad(m, ((0, 0), (1, 1))), axis=1)
    sr, sc = np.nonzero(d == 1)
    er, ec = np.nonzero(d == -1)
    return sr, sc, ec  # 行、起始列、结束列（不含）


def label(mask: np.ndarray, connectivity: int = 4) -> tuple[np.ndarray, int]:
    """连通块标记。返回 (labels int32, n)，背景 0，块编号 1..n。

    connectivity=4 与 vectorize 的"右转"轮廓规则一致（对角相邻的两块是两个 source）。
    """
    mask = np.asarray(mask, bool)
    H, W = mask.shape
    out = np.zeros((H, W), np.int32)
    if not mask.any():
        return out, 0
    row, s, e = _runs(mask)
    n = len(row)
    k = 1 if connectivity == 8 else 0
    S = W + 2
    endkey = row.astype(np.int64) * S + e
    startkey = row.astype(np.int64) * S + s
    # 对每个 run，找上一行与它重叠的 run 区间 [j0, j1)
    q0 = (row.astype(np.int64) - 1) * S + (s - k)
    q1 = (row.astype(np.int64) - 1) * S + (e + k)
    j0 = np.searchsorted(endkey, q0, side="right")
    j1 = np.searchsorted(startkey, q1, side="left")
    has = (row > 0) & (j1 > j0)
    cnt = np.where(has, j1 - j0, 0)
    a = np.repeat(np.arange(n), cnt)
    if len(a):
        off = np.arange(len(a)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        b = np.repeat(j0, cnt) + off
        keep = row[b] == row[a] - 1
        a, b = a[keep], b[keep]
    else:
        b = a
    lab = np.arange(n)
    if len(a):
        while True:
            m = np.minimum(lab[a], lab[b])
            new = lab.copy()
            np.minimum.at(new, a, m)
            np.minimum.at(new, b, m)
            # 指针跳跃
            while True:
                nn = new[new]
                if np.array_equal(nn, new):
                    break
                new = nn
            if np.array_equal(new, lab):
                break
            lab = new
    uniq, comp = np.unique(lab, return_inverse=True)
    comp = comp.astype(np.int32) + 1
    lengths = e - s
    flat_start = row.astype(np.int64) * W + s
    idx = np.repeat(flat_start, lengths) + (np.arange(lengths.sum()) - np.repeat(np.cumsum(lengths) - lengths, lengths))
    out.ravel()[idx] = np.repeat(comp, lengths)
    return out, int(len(uniq))


def component_sizes(labels: np.ndarray, n: int) -> np.ndarray:
    return np.bincount(labels.ravel(), minlength=n + 1)


def remove_small(mask: np.ndarray, min_px: int, connectivity: int = 4) -> np.ndarray:
    mask = np.asarray(mask, bool)
    if min_px <= 0 or not mask.any():
        return mask.copy()
    lab, n = label(mask, connectivity)
    sz = component_sizes(lab, n)
    keep = sz >= min_px
    keep[0] = False
    return keep[lab]


def fill_holes(mask: np.ndarray) -> np.ndarray:
    """填掉不与图像边界连通的背景（背景用 4 连通，与前景 8 连通互补足够近似）。"""
    mask = np.asarray(mask, bool)
    bg, n = label(~mask, 4)
    border = np.unique(np.concatenate([bg[0], bg[-1], bg[:, 0], bg[:, -1]]))
    is_outside = np.zeros(n + 1, bool)
    is_outside[border] = True
    is_outside[0] = False
    return mask | ~is_outside[bg] & (bg > 0)


# ─────────────────────────── 形态学（圆盘） ───────────────────────────
def _hdilate(mask: np.ndarray, w: int) -> np.ndarray:
    """水平方向半宽 w 的膨胀（滑窗求和 > 0）。"""
    if w <= 0:
        return mask.copy()
    m = mask.astype(np.int32)
    c = np.cumsum(np.pad(m, ((0, 0), (w + 1, w))), axis=1)
    return (c[:, 2 * w + 1:] - c[:, :-2 * w - 1]) > 0


def dilate(mask: np.ndarray, r: float) -> np.ndarray:
    """半径 r 像素的欧氏圆盘膨胀（行分解，精确到像素格）。"""
    mask = np.asarray(mask, bool)
    if r <= 0:
        return mask.copy()
    ri = int(np.floor(r))
    H, W = mask.shape
    out = np.zeros_like(mask)
    cache = {}
    for dy in range(-ri, ri + 1):
        w = int(np.floor(np.sqrt(max(r * r - dy * dy, 0.0)) + 1e-9))
        if w not in cache:
            cache[w] = _hdilate(mask, w)
        h = cache[w]
        if dy >= 0:
            out[dy:] |= h[:H - dy]
        else:
            out[:H + dy] |= h[-dy:]
    return out


def erode(mask: np.ndarray, r: float) -> np.ndarray:
    """圆盘腐蚀。图像外视为背景。"""
    mask = np.asarray(mask, bool)
    if r <= 0:
        return mask.copy()
    p = int(np.ceil(r)) + 1
    padded = np.pad(~mask, p, constant_values=True)
    return ~dilate(padded, r)[p:-p, p:-p]


def opening(mask, r):
    return dilate(erode(mask, r), r)


def closing(mask, r):
    p = int(np.ceil(r)) + 1
    m = np.pad(np.asarray(mask, bool), p)
    return erode(dilate(m, r), r)[p:-p, p:-p]


def chessboard_depth(mask: np.ndarray, max_iter: int = 400) -> np.ndarray:
    """逐层剥皮的深度：边界像素=1，向内每层 +1（8 邻域腐蚀，chessboard 距离）。"""
    mask = np.asarray(mask, bool)
    depth = np.zeros(mask.shape, np.int32)
    cur = mask.copy()
    k = 0
    while cur.any() and k < max_iter:
        k += 1
        depth[cur] = k
        p = np.pad(cur, 1)
        er = cur.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy or dx:
                    er &= p[1 + dy:1 + dy + cur.shape[0], 1 + dx:1 + dx + cur.shape[1]]
        cur = er
    return depth


def stroke_widths(mask: np.ndarray) -> np.ndarray:
    """脊线处的笔画宽度估计（像素）。宽度 ≈ 2*depth-1，取局部极大的脊线像素。

    栅格估算，不是 Gerber 实测；与本项目 R9"距离变换脊线采样"同一口径的近似。
    """
    d = chessboard_depth(mask)
    if not d.any():
        return np.zeros(0)
    p = np.pad(d, 1)
    mx = d.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                mx = np.maximum(mx, p[1 + dy:1 + dy + d.shape[0], 1 + dx:1 + dx + d.shape[1]])
    ridge = (d > 0) & (d >= mx)
    return (2 * d[ridge] - 1).astype(np.float64)


def resize_labels(labels: np.ndarray, size_wh: tuple[int, int], smooth: bool = True,
                  n_classes: int = 3) -> np.ndarray:
    """把 labels 缩放到 size。smooth=True 时对各类 one-hot 做双三次插值后取 argmax，
    边缘比最近邻放大更顺滑（不会凭空造出新细节，只是把锯齿台阶变细）。"""
    from PIL import Image
    W, H = size_wh
    if not smooth:
        return np.asarray(Image.fromarray(labels.astype(np.uint8)).resize((W, H), Image.NEAREST))
    planes = []
    for c in range(n_classes):
        im = Image.fromarray(((labels == c) * 255).astype(np.uint8))
        planes.append(np.asarray(im.resize((W, H), Image.BICUBIC), dtype=np.int16))
    return np.argmax(np.stack(planes, 0), axis=0).astype(np.uint8)


def thin_fraction(mask: np.ndarray, min_width_px: float) -> tuple[float, int]:
    """细于 min_width_px 的部分占该层面积的比例：mask 减去 opening(mask, w/2)。
    比"脊线宽度 p05"稳：边缘 1px 锯齿只占极小面积，真正的细线会占很大比例。"""
    mask = np.asarray(mask, bool)
    tot = int(mask.sum())
    if tot == 0 or min_width_px <= 1:
        return 0.0, 0
    thin = mask & ~opening(mask, (min_width_px - 1) / 2)
    n = int(thin.sum())
    return n / tot, n
