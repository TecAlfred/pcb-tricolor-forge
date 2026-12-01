"""蒙版 → 多边形（外环 + 孔），纯 numpy + Python，结果与像素逐格一致。

方法：沿像素边界走"裂缝边"（crack edges），前景始终在行进方向右侧；
遇到对角鞍点优先右转 → 前景按 4 连通分块，每个 4 连通块恰好一个外环，
其余同块的环是孔。于是"一个连通块 = 一个 source = 一个 EDA IMAGE"，不需要点在多边形内判断。

坐标：像素顶点坐标 (x=列, y=行)，y 向下。外环有向面积 > 0，孔 < 0。
多边形面积（shoelace）与像素数精确相等 —— 这是后面 checks.json 的往返自检依据。
"""
from __future__ import annotations

import numpy as np

from . import imgops

# 方向：0=E 1=S 2=W 3=N（y 向下）
_DX = np.array([1, 0, -1, 0])
_DY = np.array([0, 1, 0, -1])


def trace(mask: np.ndarray) -> list[dict]:
    """返回 [{"label": k, "outer": Nx2 float, "holes": [Mx2 ...], "area_px": int}, ...]。"""
    mask = np.asarray(mask, bool)
    H, W = mask.shape
    if not mask.any():
        return []
    lab, n = imgops.label(mask, 4)
    p = np.pad(mask, 1)
    inner = p[1:-1, 1:-1]
    W1 = W + 1
    starts, dirs, pix = [], [], []
    # top 边：上方是背景 → (r,c)->(r,c+1) 向东
    for cond, sr, sc, d in (
        (inner & ~p[:-2, 1:-1], 0, 0, 0),   # top: start (r, c)       E
        (inner & ~p[1:-1, 2:], 0, 1, 1),    # right: start (r, c+1)   S
        (inner & ~p[2:, 1:-1], 1, 1, 2),    # bottom: start (r+1,c+1) W
        (inner & ~p[1:-1, :-2], 1, 0, 3),   # left: start (r+1, c)    N
    ):
        r, c = np.nonzero(cond)
        starts.append((r + sr).astype(np.int64) * W1 + (c + sc))
        dirs.append(np.full(len(r), d, np.int8))
        pix.append(lab[r, c])
    sv = np.concatenate(starts)
    dv = np.concatenate(dirs).astype(np.int64)
    pv = np.concatenate(pix)
    ev = sv + _DY[dv] * W1 + _DX[dv]
    key = sv * 4 + dv
    order = np.argsort(key, kind="stable")
    sv, dv, pv, ev, key = sv[order], dv[order], pv[order], ev[order], key[order]
    m = len(key)
    nxt = np.full(m, -1, np.int64)
    for turn in (1, 0, 3):                     # 右转 > 直行 > 左转
        want = ev * 4 + (dv + turn) % 4
        pos = np.searchsorted(key, want)
        pos = np.minimum(pos, m - 1)
        ok = (key[pos] == want) & (nxt < 0)
        nxt[ok] = pos[ok]
    if (nxt < 0).any():
        raise RuntimeError("轮廓追踪失败：存在未闭合的边（不应发生）")
    # 逐环走一遍，只保留转角顶点
    visited = np.zeros(m, bool)
    loops: dict[int, list] = {}
    nxt_l, dv_l, sv_l = nxt.tolist(), dv.tolist(), sv.tolist()
    vis = visited.tolist()
    for e0 in range(m):
        if vis[e0]:
            continue
        pts = []
        e = e0
        while not vis[e]:
            vis[e] = True
            ne = nxt_l[e]
            if dv_l[ne] != dv_l[e]:
                v = sv_l[ne]
                pts.append((v % W1, v // W1))
            e = ne
        arr = np.array(pts, np.float64)
        loops.setdefault(int(pv[e0]), []).append(arr)
    out = []
    for k in sorted(loops):
        rings = loops[k]
        areas = [signed_area(r) for r in rings]
        oi = int(np.argmax(areas))
        if areas[oi] <= 0:
            raise RuntimeError(f"连通块 {k} 没有正向外环（不应发生）")
        holes = [r for i, r in enumerate(rings) if i != oi]
        out.append({"label": k, "outer": rings[oi], "holes": holes,
                    "area_px": float(areas[oi] + sum(signed_area(h) for h in holes))})
    return out


def signed_area(pts: np.ndarray) -> float:
    x, y = pts[:, 0], pts[:, 1]
    return float(0.5 * (np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)))


def simplify_dp(pts: np.ndarray, tol: float) -> np.ndarray:
    """闭合环的 Douglas-Peucker。tol 单位像素；tol<=0 原样返回。
    注意：对细线 tol 过大可能自交，默认不启用。"""
    if tol <= 0 or len(pts) <= 4:
        return pts
    n = len(pts)
    # 以最远两点切成两段折线
    d0 = ((pts - pts[0]) ** 2).sum(1)
    j = int(np.argmax(d0))
    keep = np.zeros(n, bool)
    keep[0] = keep[j] = True
    for a, b in ((0, j), (j, n)):
        stack = [(a, b)]
        while stack:
            i0, i1 = stack.pop()
            if i1 - i0 < 2:
                continue
            P = pts[i0 + 1:i1]
            A = pts[i0]
            B = pts[i1 % n]
            AB = B - A
            L = np.hypot(*AB)
            if L == 0:
                dist = np.hypot(*(P - A).T)
            else:
                dist = np.abs(AB[0] * (P[:, 1] - A[1]) - AB[1] * (P[:, 0] - A[0])) / L
            k = int(np.argmax(dist))
            if dist[k] > tol:
                keep[i0 + 1 + k] = True
                stack += [(i0, i0 + 1 + k), (i0 + 1 + k, i1)]
    out = pts[keep]
    return out if len(out) >= 3 else pts


def chaikin(pts: np.ndarray, iterations: int = 2) -> np.ndarray:
    """闭合环倒角平滑，只用于板框外形（单一简单环），不用于艺术图层。"""
    for _ in range(iterations):
        q = np.roll(pts, -1, 0)
        pts = np.stack([0.75 * pts + 0.25 * q, 0.25 * pts + 0.75 * q], 1).reshape(-1, 2)
    return pts
